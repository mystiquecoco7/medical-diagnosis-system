"""Train an experimental chest X-ray complaint correction with group-held-out validation."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import monotonic

import torch
from torch.nn import functional as F

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.diagnosis_engine.complaint_correction import COLUMN, TARGET, TERMS, ComplaintCorrection, cue_mask
from modules.diagnosis_engine.regional_fusion import FrozenImageBaseline, MIN_CUE_SAMPLES, RegionalFusionNet
from scripts.check_correction_coverage import check
from scripts.train_frozen_correction import examples, metrics
from scripts.train_regional_fusion import PREPROCESS_PROFILE, feature_dataset

IMAGE_EPOCHS = 12
CORRECTION_EPOCHS = 12
SEED = 42
FOLDS = 5
SHUFFLES = 50
IMAGE_KEYS = {"image_projection", "grid_position", "region_position", "image_head"}


def group_folds(pairs, cues, labels):
    groups = defaultdict(list)
    for index, row in enumerate(pairs):
        group = re.search(r"IM-\d+", Path(row[0]).parent.name)
        if not group:
            raise ValueError("Missing IU proxy group in selected image member")
        groups[group.group()].append(index)
    strata = 2 * labels.long() + cues.any(-1).long()
    counts = {key: torch.bincount(strata[indices], minlength=4).tolist() for key, indices in groups.items()}
    targets = torch.bincount(strata, minlength=4).clamp_min(1).tolist()
    loads = [[0] * 4 for _ in range(FOLDS)]
    folds = [[] for _ in range(FOLDS)]
    for key in sorted(groups, key=lambda key: (*(-counts[key][i] for i in (3, 2, 1, 0)), key)):
        additions = counts[key]
        fold_id = min(range(FOLDS), key=lambda j: sum(
            add * (2 * current + add) / total ** 2
            for add, current, total in zip(additions, loads[j], targets)
        ))
        folds[fold_id].extend(groups[key])
        loads[fold_id] = [a + b for a, b in zip(loads[fold_id], additions)]
    result = [torch.tensor(sorted(indices), dtype=torch.long) for indices in folds]
    if sorted(torch.cat(result).tolist()) != list(range(len(pairs))):
        raise RuntimeError("Fold assignment does not cover each study exactly once")
    return result, groups


def train_image(features, labels, train, seed, deadline):
    torch.manual_seed(seed)
    model = RegionalFusionNet("roi")
    parameters = [param for name, param in model.named_parameters() if name.split(".")[0] in IMAGE_KEYS]
    optimizer = torch.optim.AdamW(parameters, lr=.001, weight_decay=.015)
    positives = (labels[train] == 1).sum()
    ratio = ((len(train) - positives) / positives).clamp(1, 16)
    for _ in range(IMAGE_EPOCHS):
        if monotonic() >= deadline:
            raise TimeoutError("Training time budget reached")
        for idx in train[torch.randperm(len(train))].split(48):
            grid, roi, boxes = features
            logits = model(grid[idx].float(), roi[idx].float(), boxes[idx], None)[:, COLUMN]
            loss = F.binary_cross_entropy_with_logits(logits, labels[idx], pos_weight=ratio)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
    state = {k: v for k, v in model.state_dict().items() if k.split(".")[0] in IMAGE_KEYS}
    return FrozenImageBaseline(state)


@torch.no_grad()
def image_inputs(baseline, features, cues, localized):
    grid, roi, boxes = features
    rows = [baseline(g.float(), r.float(), b) for g, r, b in zip(grid.split(128), roi.split(128), boxes.split(128))]
    return (*[torch.cat(parts) for parts in zip(*rows)], cues, localized)


def fit_correction(inputs, labels, train, allowed, linear, seed, deadline):
    torch.manual_seed(seed)
    model = ComplaintCorrection(allowed, linear)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.0003)
    active = (inputs[3] & allowed).any(-1)
    train = train[active[train]]
    if labels[train].unique().numel() != 2:
        raise ValueError("No supervised positives and negatives for the permitted terms")
    for _ in range(CORRECTION_EPOCHS):
        if monotonic() >= deadline:
            raise TimeoutError("Training time budget reached")
        for idx in train[torch.randperm(len(train))].split(32):
            probability = model(*(tensor[idx] for tensor in inputs))[:, COLUMN]
            loss = F.binary_cross_entropy(probability.clamp(1e-6, 1 - 1e-6), labels[idx])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
    return model.eval()


@torch.no_grad()
def score_fold(models, inputs, held, active, seed):
    logits, tokens, valid, cues, localized = (tensor[held] for tensor in inputs)
    base = logits.sigmoid()
    idx = active[held].nonzero().flatten()
    generator = torch.Generator().manual_seed(seed)
    result = {"image": base[:, COLUMN]}
    for name, model in models.items():
        scores = model(logits, tokens, valid, cues, localized)
        empty = model(logits, tokens, valid, torch.zeros_like(cues), localized)
        other = torch.arange(base.shape[1]) != COLUMN
        cap = torch.where(localized, .08, .03)
        if (not torch.equal(base, empty) or not torch.equal(base[:, other], scores[:, other])
                or not torch.equal(base[~active[held]], scores[~active[held]])
                or ((scores[:, COLUMN] - base[:, COLUMN]).abs() > cap + 1e-6).any()):
            raise RuntimeError("Correction violated image-score invariants")
        result[name] = scores[:, COLUMN]
    controls = []
    for _ in range(SHUFFLES):
        swapped = cues.clone()
        swapped[idx] = cues[idx[torch.randperm(len(idx), generator=generator)]]
        controls.append(models["cross"](logits, tokens, valid, swapped, localized)[:, COLUMN])
    result["shuffled_cross"] = torch.stack(controls).T
    return result


def limits(labels, cues, train):
    counts = torch.stack([cues[train][labels[train] == sign].sum(0) for sign in (0, 1)])
    allowed = counts.amin(0) >= MIN_CUE_SAMPLES
    return allowed, (cues & allowed).any(-1)


def summarize(labels, scores):
    result = {name: metrics(labels, scores[name]) for name in ("image", "linear", "cross")}
    shuffled = [metrics(labels, row) for row in scores["shuffled_cross"].T]
    result["shuffled_cross_mean"] = {
        key: sum(row[key] for row in shuffled) / len(shuffled) for key in ("ap", "auroc")
    }
    return result


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def main(args):
    started = monotonic()
    deadline = started + 55 * 60
    torch.set_num_threads(4)
    gate = check(args.data, args.audit_zip)
    if gate.get("blocked_by"):
        raise ValueError(gate["blocked_by"])
    pairs, localized = examples(args.data, args.audit_zip, splits=("train",))
    y = torch.tensor([row[-1] for row in pairs])
    cues = cue_mask(torch.stack([row[2] for row in pairs]))
    folds, groups = group_folds(pairs, cues, y)
    all_indices = torch.arange(len(pairs))
    jobs = []
    for fold_id, held in enumerate(folds, 1):
        mask = torch.ones(len(pairs), dtype=torch.bool)
        mask[held] = False
        train = all_indices[mask]
        allowed, active = limits(y, cues, train)
        relevant = held[active[held]]
        if y[relevant].unique().numel() != 2:
            raise ValueError("Group-held-out fold lacks positive or negative cue-supported studies")
        print(f"Fold {fold_id}: {len(held)} held out, {int(y[relevant].sum())} cue-matched positives", flush=True)
        jobs.append((fold_id, train, held, allowed, active))

    args.out.mkdir(parents=True, exist_ok=False)
    features = feature_dataset(args.data, args.weights, pairs, image_archive=args.image_archive).tensors[:3]
    scores = {key: torch.full((len(y),), torch.nan) for key in ("image", "linear", "cross")}
    scores["shuffled_cross"] = torch.full((len(y), SHUFFLES), torch.nan)
    active_oof = torch.zeros(len(y), dtype=torch.bool)
    rows = []
    for i, train, held, allowed, active in jobs:
        stamp = monotonic()
        baseline = train_image(features, y, train, SEED + i, deadline)
        inputs = image_inputs(baseline, features, cues, localized)
        models = {name: fit_correction(inputs, y, train, allowed, linear, SEED + i, deadline)
                  for name, linear in (("linear", True), ("cross", False))}
        result = score_fold(models, inputs, held, active, SEED + i)
        for key, value in result.items():
            scores[key][held] = value
        active_oof[held] = active[held]
        mask = active[held]
        stats = summarize(y[held][mask], {k: v[mask] for k, v in result.items()})
        rows.append({"fold": i, "allowed": allowed.tolist(), "cue_supported": stats,
                     "held_out_n": len(held), "seconds": round(monotonic() - stamp, 1)})
        print(f"Fold {i}: {stats}, {rows[-1]['seconds']}s", flush=True)

    report = {
        "protocol": "five_fold_iu_proxy_group_cv_train_split_only",
        "target": TARGET, "fixed_seed": SEED, "proxy_groups": len(groups),
        "image_epochs": IMAGE_EPOCHS, "correction_epochs": CORRECTION_EPOCHS,
        "folds": rows, "all": summarize(y, scores),
        "cue_supported": summarize(y[active_oof], {k: v[active_oof] for k, v in scores.items()}),
        "fold_mean_ap": {name: sum(row["cue_supported"][name]["ap"] for row in rows) / len(rows)
                         for name in ("image", "linear", "cross", "shuffled_cross_mean")},
        "independent_validation_gate": gate["eligible"],
    }
    (args.out / "cv_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    baseline = train_image(features, y, all_indices, SEED, deadline)
    inputs = image_inputs(baseline, features, cues, localized)
    allowed, _ = limits(y, cues, all_indices)
    candidate = fit_correction(inputs, y, all_indices, allowed, False, SEED, deadline)
    metadata = {"target": TARGET, "target_index": COLUMN, "terms": TERMS, "allowed": allowed.tolist(),
                "fit_train_n": len(y), "preprocessing": PREPROCESS_PROFILE, "research_only": True,
                "image_archive": args.image_archive.name, "resnet18_sha256": fingerprint(args.weights),
                "audit_sha256": fingerprint(args.audit_zip),
                "index_sha256": fingerprint(args.data / "img_index.csv"),
                "box_cache_sha256": fingerprint(args.data / "yolo_boxes.json")}
    path = args.out / "chest_effusion_correction_cv.pt"
    torch.save({**metadata, "image_state": baseline.state_dict(), "correction_state": candidate.state_dict()}, path)
    loaded = torch.load(path, weights_only=True, map_location="cpu")
    reloaded_image = FrozenImageBaseline(loaded["image_state"])
    reloaded = ComplaintCorrection(loaded["allowed"]).eval()
    reloaded.load_state_dict(loaded["correction_state"])
    with torch.no_grad():
        sample = tuple(tensor[:32] for tensor in inputs)
        grid, roi, boxes = features
        roundtrip = (*reloaded_image(grid[:32].float(), roi[:32].float(), boxes[:32]), *sample[3:])
        torch.testing.assert_close(reloaded(*roundtrip), candidate(*sample), atol=1e-6, rtol=0)
    report.update(candidate={**metadata, "filename": path.name, "sha256": fingerprint(path)},
                  elapsed_seconds=round(monotonic() - started, 1))
    (args.out / "cv_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Final report:", report["fold_mean_ap"], "seconds", report["elapsed_seconds"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "audit-zip", "weights", "image-archive", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    main(parser.parse_args())
