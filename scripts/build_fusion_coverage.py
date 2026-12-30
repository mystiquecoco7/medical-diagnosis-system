"""Reconstruct V1 text coverage from the training split and the reviewed label table."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.diagnosis_engine import regional_fusion as fusion
from modules.text_analysis.clinical_text_analyzer import PARSER_VERSION


def build(data, audit_zip, weights):
    with ZipFile(audit_zip) as archive:
        source = archive.read("reports/data_audit.csv")
    audit = {row["idx"]: row for row in csv.DictReader(io.StringIO(source.decode("utf-8-sig")))}
    with (data / "meta.csv").open(encoding="utf-8-sig", newline="") as stream:
        texts = {row["doc_id"]: row["indication"] for row in csv.DictReader(stream)}
    with (data / "img_index.csv").open(encoding="utf-8-sig", newline="") as stream:
        train = [row for row in csv.DictReader(stream) if row["split"] == "train"]
    if not train or len({r["doc_id"] for r in train}) != len(train):
        raise ValueError("Missing or duplicate training studies")
    counts = {term: {"studies": 0, "classes": {
        name: {"positive": 0, "negative": 0} for name, cues in fusion.CLASS_TEXT_CUES.items() if term in cues
    }} for term in fusion.V1_CATEGORIES}
    for row in train:
        target = audit[row["idx"]]
        if any(row[k] != target[k] for k in ("doc_id", "study_key", "split")):
            raise ValueError(f"Audit and training index differ at {row['idx']}")
        tokens = fusion.complaint_tokens(texts[row["doc_id"]])
        _, mentioned = fusion.class_text_mask(tokens)
        for term in mentioned:
            counts[term]["studies"] += 1
            for name, values in counts[term]["classes"].items():
                if target[name] in ("0", "1"):
                    values["positive" if target[name] == "1" else "negative"] += 1
    return {
        "model_id": fusion.MODEL_ID,
        "weights_sha256": hashlib.sha256(weights.read_bytes()).hexdigest(),
        "vocab_sha256": fusion.VOCAB_SHA256,
        "parser_version": PARSER_VERSION,
        "audit_sha256": hashlib.sha256(source).hexdigest(),
        "training_studies": len(train),
        "mentioned": counts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--audit-zip", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.data, args.audit_zip, args.weights)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Checked {report['training_studies']} training studies")


if __name__ == "__main__":
    main()
