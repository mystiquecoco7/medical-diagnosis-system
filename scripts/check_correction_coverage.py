"""Check whether paired train/validation cases support a frozen-baseline correction experiment."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.diagnosis_engine.regional_fusion import (
    LABELS, PARSER_VERSION, VOCAB_SHA256, class_text_mask, complaint_tokens,
)


def split_conflicts(rows):
    """Preserve the IU IM-group split used by prepare.py, including held-out studies."""
    groups = {}
    for row in rows:
        match = re.search(r"IM-\d+", row["study_key"])
        if match:
            groups.setdefault(match.group(), set()).add(row["split"])
    return {key: sorted(splits) for key, splits in sorted(groups.items()) if len(splits) > 1}


def audit_rows(audit_zip):
    with ZipFile(audit_zip) as archive:
        candidates = [name for name in archive.namelist()
                      if name in ("reports/data_audit.csv", "reports/data_audit_v3.csv")]
        if len(candidates) != 1:
            raise ValueError("Expected exactly one audit table under reports/")
        source = archive.read(candidates[0]).decode("utf-8-sig")
    return list(csv.DictReader(StringIO(source)))


def check(data, audit_zip, *, review_out=None, target="PleuralEffusion"):
    with (data / "meta.csv").open(encoding="utf-8-sig", newline="") as stream:
        text = {}
        for row in csv.DictReader(stream):
            if row["doc_id"] in text:
                raise ValueError("Duplicate metadata document")
            text[row["doc_id"]] = row["indication"]
    rows = audit_rows(audit_zip)
    with (data / "img_index.csv").open(encoding="utf-8-sig", newline="") as stream:
        indexed = list(csv.DictReader(stream))
        index = {r["idx"]: r for r in indexed}
    if len(index) != len(indexed) or target not in LABELS:
        raise ValueError("Duplicate index or unknown target")
    if not rows or len(rows) != len(index) or len({r["idx"] for r in rows}) != len(rows):
        raise ValueError("Missing or duplicate audit index")
    rule = {"train": 20, "val": 5}
    counts = {name: {split: {"positive": 0, "negative": 0, "unknown": 0} for split in rule}
              for name in LABELS}
    seen = set()
    review = []
    for row in rows:
        linked = index[row["idx"]]
        if (any(linked[key] != row[key] for key in ("doc_id", "study_key", "split"))
                or row["doc_id"] in seen or row["split"] not in ("train", "val", "test")):
            raise ValueError(f"Duplicate or mismatched pair at {row['idx']}")
        seen.add(row["doc_id"])
        if row["split"] == "test":
            continue
        mask, _ = class_text_mask(complaint_tokens(text[row["doc_id"]]))
        for name, hit in zip(LABELS, mask, strict=True):
            if hit:
                status = {"1": "positive", "0": "negative", "": "unknown"}[row[name]]
                counts[name][row["split"]][status] += 1
                if name == target and row["split"] == "val" and status == "unknown":
                    review.append([row["idx"], "val", target, row.get(name + "_status", "unknown"), "", ""])
    eligible = [name for name, splits in counts.items()
                if all(min(splits[s]["positive"], splits[s]["negative"]) >= n for s, n in rule.items())]
    if review_out is not None:
        with review_out.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["idx", "split", "target", "original_status", "reviewed_label", "source_reference"])
            writer.writerows(review)
    result = {"parser_version": PARSER_VERSION, "vocab_sha256": VOCAB_SHA256,
              "minimum_per_sign": rule, "counts": counts, "eligible": eligible}
    conflicts = split_conflicts(indexed)
    if conflicts:
        # Keep the supplied counts for audit. Never silently move or discard rows.
        result.update(eligible=[], blocked_by="cross_split_iu_groups", conflicting_groups=conflicts)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--audit-zip", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--review-out", type=Path, help="New CSV for manual review of unknown validation labels")
    parser.add_argument("--target", choices=list(LABELS), default="PleuralEffusion")
    args = parser.parse_args()
    if args.review_out and args.review_out.resolve() == args.out.resolve():
        parser.error("Choose separate paths for the counts and review CSV")
    result = check(args.data, args.audit_zip, review_out=args.review_out, target=args.target)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if result.get("blocked_by"):
        print("Review IU groups spanning splits:", len(result["conflicting_groups"]))
    print("Eligible classes:", result["eligible"] or "none - stop before training")
