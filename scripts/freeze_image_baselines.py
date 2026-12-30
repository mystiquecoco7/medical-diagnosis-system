"""Verify and freeze the existing B checkpoints without training or deploying them."""
import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.diagnosis_engine.regional_fusion import FrozenImageBaseline, LABELS
from scripts.train_regional_fusion import PREPROCESS_PROFILE, feature_dataset, read_pairs
from utils.project_paths import local_file


def checked_read(bundle, checksums, name):
    blob = bundle.read(name)
    if sha256(blob).hexdigest() != checksums[name]:
        raise ValueError(f"Archive checksum mismatch: {name}")
    return blob


def test_inputs(data, read):
    def rows(name):
        return list(csv.DictReader(StringIO(read(f"reports/{name}.csv").decode("utf-8-sig"))))

    manifest, audit = rows("split_manifest"), rows("data_audit")
    pairs = read_pairs(data)
    selected, labels = [], []
    with ZipFile(data / "image.zip") as images:
        for i, (row, target, pair) in enumerate(zip(manifest, audit, pairs, strict=True)):
            if (any(row[key] != target[key] for key in ("idx", "doc_id", "study_key", "split", "image_sha256"))
                    or row["idx"] != str(i) or (row["member"], row["split"]) != pair[:2]):
                raise ValueError(f"Split or image mismatch at row {i}")
            if row["split"] != "test":
                continue
            if sha256(images.read(row["member"])).hexdigest() != row["image_sha256"]:
                raise ValueError(f"Image checksum mismatch at row {i}")
            selected.append(pair)
            labels.append([float(target[key] or "nan") for key in LABELS])
    return selected, np.asarray(labels)


def evaluate(model, inputs, labels):
    grid, regions, boxes = inputs
    logits, _, _ = model(grid.float(), regions.float(), boxes)
    if not torch.isfinite(logits).all():
        raise ValueError("Non-finite baseline")
    scores = logits.sigmoid().numpy()
    per_class = {}
    for i, name in enumerate(LABELS):
        positive = scores[labels[:, i] == 1, i]
        negative = scores[labels[:, i] == 0, i]
        if min(len(positive), len(negative)) >= 5:
            diff = positive[:, None] - negative
            per_class[name] = float((diff > 0).mean() + .5 * (diff == 0).mean())
    if not per_class:
        raise ValueError("No evaluable classes")
    return {"macro_auroc": round(float(np.mean(list(per_class.values()))), 5),
            "evaluated": list(per_class), "cases": len(labels)}


def freeze(args):
    weights = local_file("models/pneumonia_resnet18.pth")
    dependencies = {"preprocessing": PREPROCESS_PROFILE,
                    "resnet18_sha256": sha256(weights.read_bytes()).hexdigest(),
                    "yolo_sha256": sha256(local_file("models/chestx10_v1.pt").read_bytes()).hexdigest()}
    with ZipFile(args.audit_zip) as bundle:
        checksums = {name: digest for digest, name in
                     (line.split("  ", 1) for line in bundle.read("SHA256SUMS.txt").decode("utf-8-sig").splitlines() if line)}

        def read(name):
            return checked_read(bundle, checksums, name)

        metrics = json.loads(read("reports/v22/metrics.json"))
        selected, labels = test_inputs(args.data, read)
        if len(selected) != metrics["cache"]["split"]["test"]:
            raise ValueError("Unexpected test size")
        tensors = feature_dataset(args.data, weights, selected).tensors[:3]
        exports = {}
        for seed in (42, 43, 44):
            reference = metrics["runs"]["B"][str(seed)]
            blob = read(f"models/v21/regional_fusion_v21_B_s{seed}.pt")
            ckpt = torch.load(BytesIO(blob), map_location="cpu", weights_only=True)
            if (sha256(blob).hexdigest() != reference["weight_sha256"]
                    or ckpt["model_id"] != "mmads-regional-fusion-v2.1-B"
                    or ckpt["config"]["seed"] != seed or ckpt["config"]["group"] != "B"
                    or ckpt["label_version"] != "v2_strict" or ckpt["labels"] != list(LABELS)
                    or any(ckpt["features"][key] != value for key, value in dependencies.items())):
                raise ValueError(f"Incompatible B checkpoint: {seed}")
            state = {k: v for k, v in ckpt["state_dict"].items()
                     if k.split(".")[0] in {"image_projection", "grid_position", "region_position", "image_head"}}
            model = FrozenImageBaseline(state)
            results = evaluate(model, tensors, labels)
            expected = reference["test"]["macro_auroc"]
            print(f"B_s{seed}", results, "reference", expected, flush=True)
            if abs(results["macro_auroc"] - expected) > .00002:
                raise ValueError("Baseline replay diverged. Check image selection and ROI features.")
            exports[seed] = {"model_id": "mmads-frozen-image-b-v1", "seed": seed, "features": dependencies,
                             "source_sha256": reference["weight_sha256"], "labels": list(LABELS),
                             "label_version": "v2_strict", "replay": results, "state_dict": model.state_dict()}

    args.out.mkdir(parents=True, exist_ok=False)
    manifest = {}
    for seed, checkpoint in exports.items():
        path = args.out / f"frozen_B_s{seed}.pt"
        torch.save(checkpoint, path)
        loaded = torch.load(path, weights_only=True, map_location="cpu")
        if evaluate(FrozenImageBaseline(loaded["state_dict"]), tensors, labels) != checkpoint["replay"]:
            raise ValueError(f"Reload failed for {path.name}")
        manifest[path.name] = {"sha256": sha256(path.read_bytes()).hexdigest(),
                               **{k: v for k, v in checkpoint.items() if k != "state_dict"}}
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--audit-zip", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    torch.set_num_threads(4)
    freeze(parser.parse_args())
