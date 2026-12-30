"""Stage 6 research only. The old image baseline and historical test split stay fixed."""
import argparse
from copy import deepcopy
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.diagnosis_engine.complaint_correction import COLUMN, TARGET, TERMS, ComplaintCorrection, cue_mask
from modules.diagnosis_engine.regional_fusion import (
    FrozenImageBaseline, LABELS, MIN_CUE_SAMPLES, PARSER_VERSION, VOCAB_SHA256,
    _valid_regions, class_key, complaint_tokens, normalized_regions,
)
from scripts.check_correction_coverage import audit_rows, check
from scripts.train_regional_fusion import feature_dataset, PREPROCESS_PROFILE


def examples(data, audit_zip, *, splits=("train", "val")):
    with (data / "meta.csv").open(encoding="utf-8-sig", newline="") as src:
        text = {r["doc_id"]: r["indication"] for r in csv.DictReader(src)}
    labels = {r["idx"]: r[TARGET] for r in audit_rows(audit_zip)}
    cache = json.loads((data / "yolo_boxes.json").read_bytes())
    cases = {c["idx"]: c for c in cache["cases"]}
    pairs, localized = [], []
    with (data / "img_index.csv").open(encoding="utf-8-sig", newline="") as src:
        for row in csv.DictReader(src):
            if row["split"] not in splits or labels[row["idx"]] == "":
                continue
            member = row["members"].split("|")[0]
            case = cases[int(row["idx"])]
            if case["study_key"] != row["study_key"] or case["split"] != row["split"]:
                raise ValueError("Mismatched detection cache at " + row["idx"])
            image = next(item for item in case["images"] if item["member"] == member)
            coords = [(a, b, c, d, conf) for a, b, c, d, _, conf in image["boxes"]]
            selected = _valid_regions(coords, image["w"], image["h"])
            localized.append(any(class_key(cache["names"][str(int(image["boxes"][i][4]))]) == TARGET
                                 for i, _ in selected))
            pairs.append((member, row["split"], complaint_tokens(text[row["doc_id"]]),
                          normalized_regions(coords, image["w"], image["h"]), float(labels[row["idx"]])))
    return pairs, torch.tensor(localized)


def masks(pairs, minimum):
    y = torch.tensor([item[-1] for item in pairs])
    train = torch.tensor([item[1] == "train" for item in pairs])
    cues = cue_mask(torch.stack([item[2] for item in pairs]))
    allowed = torch.stack([cues[train & (y == sign)].sum(0) for sign in (0, 1)]).amin(0) >= MIN_CUE_SAMPLES
    active = (cues & allowed).any(-1)
    for key, split in (("train", train), ("val", ~train)):
        if min(int((active & split & (y == sign)).sum()) for sign in (0, 1)) < minimum[key]:
            raise ValueError("Insufficient coverage after filtering unsupported terms: " + key)
    return allowed, active, train, cues, y


def metrics(y, scores):
    """Average precision and ROC area, grouping all ties at the same threshold."""
    if not torch.isfinite(scores).all():
        raise ValueError("Non-finite scores")
    order = scores.argsort(descending=True)
    ends = scores[order].unique_consecutive(return_counts=True)[1].cumsum(0)
    tp = y[order].cumsum(0)[ends - 1]
    recall = tp / y.sum()
    zero = y.new_zeros(1)
    fpr = (ends - tp) / (len(y) - y.sum())
    return {"n": len(y), "positive": int(y.sum()),
            "ap": float((recall.diff(prepend=zero) * tp / ends).sum()),
            "auroc": float(torch.trapezoid(torch.cat((zero, recall)), torch.cat((zero, fpr))))}


def fit(seed, linear, inputs, allowed, active, train, y):
    torch.manual_seed(seed)
    model = ComplaintCorrection(allowed, linear)
    opt = torch.optim.AdamW(model.parameters(), lr=.0003)
    indices = (train & active).nonzero().flatten()
    val = ~train & active
    best, epoch_best = -1., 0
    for epoch in range(1, 21):
        model.train()
        for idx in indices[torch.randperm(len(indices))].split(32):
            prob = model(*(x[idx] for x in inputs))[:, COLUMN]
            loss = torch.nn.functional.binary_cross_entropy(prob.clamp(1e-6, 1-1e-6), y[idx])
            opt.zero_grad()
            loss.backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            ap = metrics(y[val], model(*(x[val] for x in inputs))[:, COLUMN])["ap"]
        if ap > best:
            best, epoch_best, state = ap, epoch, deepcopy(model.state_dict())
        elif epoch - epoch_best >= 4:
            break
    model.load_state_dict(state)
    return model.eval(), epoch_best


@torch.no_grad()
def evaluate(model, inputs, active, train, y, seed):
    logits, tokens, valid, cues, localized = [x[~train] for x in inputs]
    truth, subset = y[~train], active[~train]
    baseline = logits.sigmoid()

    def predict(words):
        return model(logits, tokens, valid, words, localized)

    if not torch.equal(predict(torch.zeros_like(cues)), baseline):
        raise ValueError("Empty complaint changed image scores")
    final = predict(cues)
    other = torch.arange(len(LABELS)) != COLUMN
    if not torch.equal(final[:, other], baseline[:, other]) or not torch.equal(final[~subset], baseline[~subset]):
        raise ValueError("Unrelated score changed")
    generator = torch.Generator().manual_seed(seed)
    swaps = [predict(cues[torch.randperm(len(cues), generator=generator)])[:, COLUMN] for _ in range(50)]
    output = {}
    for key, mask in (("all", torch.ones_like(subset)), ("eligible", subset)):
        output[key] = {"image_and_empty": metrics(truth[mask], baseline[mask, COLUMN]),
                       "paired": metrics(truth[mask], final[mask, COLUMN]),
                       "swapped": [metrics(truth[mask], row[mask]) for row in swaps]}
    return output


def main(args):
    gate = check(args.data, args.audit_zip)
    if TARGET not in gate["eligible"]:
        raise SystemExit("Training blocked: " + gate.get("blocked_by", str(gate["counts"][TARGET])))
    pairs, localized = examples(args.data, args.audit_zip)
    allowed, active, train, cues, labels = masks(pairs, gate["minimum_per_sign"])
    manifest = json.loads((args.baselines / "manifest.json").read_bytes())
    deps = {"preprocessing": PREPROCESS_PROFILE, "resnet18_sha256": sha256(args.weights.read_bytes()).hexdigest(),
            "yolo_sha256": sha256(args.detector.read_bytes()).hexdigest()}
    baselines = {}
    for seed in (42, 43, 44):
        path = args.baselines / f"frozen_B_s{seed}.pt"
        digest = sha256(path.read_bytes()).hexdigest()
        if digest != manifest[path.name]["sha256"]:
            raise ValueError("Unexpected baseline weights")
        ckpt = torch.load(path, map_location="cpu", weights_only=True)
        if ckpt["labels"] != list(LABELS) or ckpt["seed"] != seed or ckpt["features"] != deps:
            raise ValueError("Baseline dependency mismatch")
        baselines[seed] = (FrozenImageBaseline(ckpt["state_dict"]), digest)
    args.out.mkdir(parents=True, exist_ok=False)
    grid, roi, boxes = feature_dataset(args.data, args.weights, pairs).tensors[:3]
    for seed, (baseline, digest) in baselines.items():
        inputs = (*baseline(grid.float(), roi.float(), boxes), cues, localized)
        for linear in (True, False):
            name = ("linear" if linear else "cross") + f"_s{seed}"
            model, epoch = fit(seed, linear, inputs, allowed, active, train, labels)
            report = evaluate(model, inputs, active, train, labels, seed)
            metadata = {"target": TARGET, "terms": TERMS, "allowed": allowed.tolist(), "linear": linear,
                        "seed": seed, "epoch": epoch, "baseline_sha256": digest, "features": deps,
                        "parser": PARSER_VERSION, "vocab_sha256": VOCAB_SHA256}
            torch.save({**metadata, "state_dict": model.state_dict()}, args.out / (name + ".pt"))
            (args.out / (name + ".json")).write_text(json.dumps({**metadata, "validation": report}, indent=2))
            print(name, report["eligible"]["paired"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("data", "audit-zip", "weights", "detector", "baselines", "out"):
        parser.add_argument("--" + option, required=True, type=Path)
    torch.set_num_threads(4)
    main(parser.parse_args())
