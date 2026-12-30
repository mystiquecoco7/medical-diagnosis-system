"""Compare saved V1 and candidate V2 predictions without changing screening."""

import argparse
import csv
import json
import math
from pathlib import Path
import sys


def load_predictions(path):
    with path.open(encoding="utf-8") as stream:
        rows = json.load(stream)
    if not isinstance(rows, dict) or not rows:
        raise ValueError("Expected a JSON object keyed by sample ID")
    return rows


def validated_scores(prediction, *, candidate=False):
    if prediction["status"] in ("unavailable", "skipped"):
        return {}
    if prediction["status"] != "completed":
        raise ValueError("Unknown fusion status")
    if candidate and (
        not prediction["model_id"].endswith("-v2")
        or not isinstance(prediction["text_used"], bool)
        or not prediction.get("calibration_version")
        or any(not isinstance(prediction[key], list) for key in ("used_fields", "ignored_fields", "quality_flags"))
    ):
        raise ValueError("Candidate must declare V2 inputs and calibration")
    scores = {}
    for entry in prediction["scores"]:
        key = entry["class"]
        score, baseline, delta = (entry[field] for field in ("score", "image_score", "complaint_delta"))
        if (key in scores or not all(math.isfinite(value) for value in (score, baseline, delta)) or
            not 0 <= score <= 1 or not 0 <= baseline <= 1 or abs(score - baseline - delta) > 0.0001):
            raise ValueError(f"Inconsistent score fields for {key}")
        if candidate and not prediction["text_used"] and abs(delta) > 0.0001:
            raise ValueError(f"Text is marked unused but changed the score for {key}")
        scores[key] = score
    if len(scores) != 9:
        raise ValueError("Expected nine distinct class scores")
    return scores


def compare(reference, candidate):
    if reference.keys() != candidate.keys():
        raise ValueError("Reference and candidate must contain the same sample IDs")
    for sample_id, reference_row in reference.items():
        candidate_row = candidate[sample_id]
        first = validated_scores(reference_row)
        second = validated_scores(candidate_row, candidate=True)
        if first and second and list(first) != list(second):
            raise ValueError(f"Class order differs for sample {sample_id}")
        for label in (first or second or {"": None}):
            yield [sample_id, label, reference_row["status"], candidate_row["status"], first.get(label), second.get(label)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    rows = list(compare(load_predictions(args.reference), load_predictions(args.candidate)))
    writer = csv.writer(sys.stdout)
    writer.writerow(["sample_id", "class", "v1_status", "v2_status", "v1_score", "v2_score"])
    writer.writerows(rows)
