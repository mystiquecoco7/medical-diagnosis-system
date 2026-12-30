import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import torch
from modules.diagnosis_engine.complaint_correction import COLUMN, ComplaintCorrection, cue_mask
from modules.diagnosis_engine.regional_fusion import complaint_tokens
from scripts.check_correction_coverage import LABELS, check
from scripts.train_frozen_correction import evaluate, metrics


class CorrectionGateTests(unittest.TestCase):
    def test_only_supported_mentions_change_one_class(self):
        cues = cue_mask(torch.stack([complaint_tokens(t) for t in
            ["胸痛", "胸痛，血氧95%", "气短", "否认胸痛", "咳嗽", ""]]))
        self.assertTrue(torch.equal(cues[0], cues[1]))
        active = cues.any(-1)
        inputs = (torch.zeros(6, 9), torch.zeros(6, 57, 64), torch.ones(6, 57, dtype=torch.bool),
                  cues, torch.tensor([True, True, False, True, True, True]))
        for linear in (True, False):
            head = ComplaintCorrection([True, True], linear)
            self.assertTrue(torch.equal(head(*inputs), inputs[0].sigmoid()))
            with torch.no_grad():
                head.out.bias.fill_(2.)
            scores = head(*inputs)
            self.assertTrue(torch.equal(scores[0], scores[1]))
            self.assertTrue(.53 < scores[0, COLUMN] <= .58)
            self.assertTrue(.5 < scores[2, COLUMN] <= .53)
            self.assertTrue(torch.equal(scores[3:], inputs[0][3:].sigmoid()))
            scores[:, COLUMN].sum().backward()
            self.assertTrue(torch.isfinite(head.out.weight.grad).all())
            report = evaluate(head, inputs, active, torch.zeros(6, dtype=torch.bool),
                              torch.tensor([1., 0., 0., 1., 0., 1.]), 42)
            self.assertEqual(len(report["all"]["swapped"]), 50)
            self.assertEqual(report["eligible"]["paired"]["n"], 3)

    def test_ties_in_ranking(self):
        result = metrics(torch.tensor([0., 1., 1., 0.]), torch.ones(4))
        self.assertEqual(result["auroc"], .5)
        self.assertEqual(result["ap"], .5)

    def test_held_out_iu_group_blocks_even_when_counts_pass(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            with (data / "meta.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["doc_id", "indication"])
                writer.writerows((i, "chest pain") for i in range(51))
            for collision in (False, True):
                with (data / "img_index.csv").open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["idx", "doc_id", "study_key", "split", *LABELS])
                    for i in range(51):
                        group = 0 if collision and i == 50 else i
                        split = "train" if i < 40 else "val" if i < 50 else "test"
                        writer.writerow([i, i, f"CXR{i}_IM-{group:04d}-001", split,
                                         *(i % 2 for _ in LABELS)])
                with ZipFile(data / "audit.zip", "w") as archive:
                    archive.write(data / "img_index.csv", "reports/data_audit_v3.csv")
                result = check(data, data / "audit.zip")
                self.assertEqual(result["counts"]["PleuralEffusion"]["val"]["positive"], 5)
                if collision:
                    self.assertEqual(result["eligible"], [])
                    self.assertEqual(result["conflicting_groups"], {"IM-0000": ["test", "train"]})
                else:
                    self.assertIn("PleuralEffusion", result["eligible"])
