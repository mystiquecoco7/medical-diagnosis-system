import json
from pathlib import Path
import tempfile
import unittest

import torch

from modules.diagnosis_engine import regional_fusion as fusion
from modules.diagnosis_engine.complaint_correction import DETECTOR_SHA256, load_effusion_experiment
from utils.project_paths import local_file


class CoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.weights = local_file("models/regional_fusion_v1.pt")
        cls.table = fusion.ROOT / "config/fusion_coverage_v1.json"
        cls.model = fusion.RegionalFusionNet().eval()
        cls.model.coverage = json.loads(cls.table.read_text(encoding="utf-8"))["mentioned"]
        cls.grid = torch.randn(1, 512, 7, 7, generator=torch.Generator().manual_seed(5))

    def score(self, text, boxes=None, model=None):
        return fusion.predict_scores(model or self.model, self.grid, boxes or [], 224, 224, text)

    def test_experiment_has_its_own_frozen_baseline_and_does_not_change_v1(self):
        versions = dict(preprocessing="clahe_gray_v1", yolo_sha256=DETECTOR_SHA256,
                        resnet18_sha256="f2817a1cf5352e95257073590fbbbfe09e8ca23d27a88e393855331431fd646f")
        self.assertIsNone(load_effusion_experiment(dict(versions, preprocessing="other"), "cpu"))
        experiment = load_effusion_experiment(versions, "cpu")
        self.assertIsNotNone(experiment)
        self.assertFalse(any(p.requires_grad for p in experiment.parameters()))
        for confidence, cap in ((.2, .03), (.9, .08)):
            boxes = [dict(x1=20, x2=100, y1=10, y2=100, confidence=confidence, class_name="Effusion")]
            baseline = None
            for complaint, terms in [("", []), ("否认胸痛、气短", []), ("咳嗽", []),
                                     ("胸痛，气短", ["chest_pain", "dyspnea"])]:
                result = fusion.predict_scores(self.model, self.grid, boxes, 224, 224, complaint,
                                               experiment=experiment)
                exp = result.pop("effusion_experiment")
                original = self.score(complaint, boxes)
                original.pop("effusion_experiment")
                self.assertEqual(result, original)
                self.assertEqual(exp["cues"], terms)
                self.assertEqual(exp["limit"], cap)
                self.assertLessEqual(abs(exp["delta"]), cap)
                if baseline is None:
                    baseline = exp["image_score"]
                self.assertEqual(exp["image_score"], baseline)
                if not terms:
                    self.assertEqual(exp["score"], baseline)
                else:
                    self.assertNotEqual(exp["score"], baseline)

    def test_experiment_failure_does_not_discard_screening(self):
        def broken(*args):
            raise RuntimeError("test")
        with self.assertLogs(level="ERROR"):
            result = fusion.predict_scores(self.model, self.grid, [], 224, 224, "胸痛", experiment=broken)
        self.assertEqual(result, self.score("胸痛"))
        self.assertEqual(result["effusion_experiment"]["status"], "unavailable")

    def test_frozen_baseline_is_image_only_and_stays_in_eval(self):
        source = fusion.RegionalFusionNet("roi").eval()
        state = {k: v for k, v in source.state_dict().items()
                 if k.startswith(("image_projection.", "grid_position", "region_position.", "image_head."))}
        frozen = fusion.FrozenImageBaseline(state)
        frozen.train()
        self.assertFalse(any(module.training for module in frozen.modules()))
        self.assertFalse(any(p.requires_grad for p in frozen.parameters()))
        self.assertEqual(set(frozen.state_dict()), set(state))
        for boxes in [[], [(20, 20, 100, 100, .9)]]:
            regions = fusion.normalized_regions(boxes, 224, 224).unsqueeze(0)
            features = fusion.region_features(self.grid, regions)
            logits, tokens, valid = frozen(self.grid, features, regions)
            self.assertEqual(valid.sum().item(), 49 + len(boxes))
            self.assertFalse(tokens.requires_grad)
            torch.testing.assert_close(logits, source(self.grid, features, regions, None))

    def test_review_only_words_do_not_change_position_attention_or_scores(self):
        boxes = [dict(x1=20, x2=100, y1=10, y2=100, confidence=.83, class_name="Effusion")]
        expected = self.score("胸痛，气短", boxes)
        self.assertTrue(expected["text_used"])
        for text in ["咳嗽，胸痛，气短", "胸痛，血氧95%，气短", "胸痛，气短，盗汗，体温38.5℃"]:
            actual = self.score(text, boxes)
            self.assertTrue(actual["coverage"]["review_only"])
            for field in ("attention", "scores", "ablation", "fusion_gain"):
                self.assertEqual(actual[field], expected[field])

    def test_gate_and_ablation_use_final_scores(self):
        combined = self.score("胸痛，气短")
        pain = self.score("胸痛")
        self.assertEqual(combined["scores"][4], pain["scores"][4])
        self.assertEqual(combined["scores"][3]["complaint_delta"], 0)
        self.assertEqual(combined["scores"][8]["complaint_delta"], 0)
        self.assertEqual(combined["fusion_gain"]["full_fusion"], [r["score"] for r in combined["scores"]])
        for row in combined["scores"]:
            self.assertLessEqual(abs(row["complaint_delta"]), .03)
        removed = next(r for r in combined["ablation"]["rows"] if r["category"] == "dyspnea")
        for delta, before, after in zip(removed["deltas"], combined["scores"], pain["scores"]):
            self.assertAlmostEqual(delta, before["score"] - after["score"], delta=.000011)

    def test_no_eligible_tokens_and_invalid_boxes(self):
        invalid = [dict(x1=230, x2=300, y1=0, y2=100, confidence=.8, class_name="Effusion")]
        for text in ["", "咳嗽，盗汗，体重下降", "否认胸痛、气短", "既往胸痛", "血氧95%"]:
            result = self.score(text, invalid)
            self.assertFalse(result["text_used"])
            self.assertFalse(result["localized_classes"])
            self.assertFalse(result["roi_count"])
            self.assertTrue(all(r["score"] == r["image_score"] for r in result["scores"]))

    def test_mismatched_weights_fall_back_to_image(self):
        with tempfile.TemporaryDirectory() as folder:
            other = Path(folder) / "other.pt"
            other.write_bytes(b"wrong checkpoint")
            model = fusion.RegionalFusionNet().eval()
            model.coverage = fusion.load_coverage(other, self.table)
            self.assertIsNone(model.coverage)
            result = self.score("胸痛", model=model)
            self.assertFalse(result["text_used"])
            self.assertFalse(result["coverage"]["verified"])
        if self.weights.is_file():
            self.assertIsNotNone(fusion.load_coverage(self.weights, self.table))
