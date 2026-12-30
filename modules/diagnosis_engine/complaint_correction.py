"""Experimental single-label correction over frozen B outputs. No deployment side effects."""
import hashlib
import io
import logging

import torch
from torch import nn
from utils.project_paths import local_file

from modules.diagnosis_engine.regional_fusion import (
    CLASS_TEXT_CUES, DELTA_CLAMP, DELTA_CLAMP_UNLOCALIZED, LABELS, VOCAB,
    FrozenImageBaseline, complaint_tokens,
)

TARGET = "PleuralEffusion"
COLUMN = list(LABELS).index(TARGET)
TERMS = sorted(CLASS_TEXT_CUES[TARGET])


def cue_mask(tokens):
    return torch.stack([(tokens == VOCAB[(term, "mentioned")]).any(-1) for term in TERMS], -1)


class ComplaintCorrection(nn.Module):
    """Use only explicitly allowed mentions. Inputs are frozen image logits/tokens and a cue mask."""

    def __init__(self, allowed, linear=False):
        super().__init__()
        self.register_buffer("allowed", torch.as_tensor(allowed, dtype=torch.bool))
        self.linear = linear
        if linear:
            self.out = nn.Linear(len(TERMS), 1)
        else:
            self.words = nn.Embedding(len(TERMS), 32)
            self.image = nn.Linear(64, 32)
            self.read_text = nn.MultiheadAttention(32, 4, batch_first=True)
            self.read_image = nn.MultiheadAttention(32, 4, batch_first=True)
            self.out = nn.Linear(64, 1)
        nn.init.zeros_(self.out.weight)
        nn.init.zeros_(self.out.bias)

    def forward(self, logits, tokens, valid, cues, localized):
        scores = logits.sigmoid()
        mask = cues & self.allowed
        active = mask.any(-1)
        if not active.any():
            return scores
        mask = mask[active]
        if self.linear:
            features = mask.float()
        else:
            image = self.image(tokens[active])
            text = self.words.weight.expand(len(image), -1, -1)
            image_mask = valid[active]
            by_image = self.read_text(image, text, text, key_padding_mask=~mask, need_weights=False)[0]
            by_word = self.read_image(text, image, image, key_padding_mask=~image_mask, need_weights=False)[0]
            image_mean = (by_image * image_mask[..., None]).sum(1) / image_mask.sum(1, keepdim=True)
            word_mean = (by_word * mask[..., None]).sum(1) / mask.sum(1, keepdim=True)
            features = torch.cat((image_mean, word_mean), -1)
        cap = torch.where(localized[active], DELTA_CLAMP, DELTA_CLAMP_UNLOCALIZED)
        change = cap * self.out(features).squeeze(-1).tanh()
        final = scores.clone()
        final[active, COLUMN] = (scores[active, COLUMN] + change).clamp(0., 1.)
        return final


WEIGHT_SHA256 = "7b6ec32dbad3935bdba0464cef8b27f2da72f46ccf19c432b81c0bb3aab5310c"
DETECTOR_SHA256 = "718031ef8609e4671dc1481616ee756debb9b791c8cc820a1aa660e0fb32d58e"


class EffusionExperiment(nn.Module):
    """Separate research pair. Only column 1 was trained in this image head."""

    def __init__(self, checkpoint):
        super().__init__()
        self.baseline = FrozenImageBaseline(checkpoint["image_state"])
        self.correction = ComplaintCorrection(checkpoint["allowed"])
        self.correction.load_state_dict(checkpoint["correction_state"], strict=True)
        self.requires_grad_(False)
        self.eval()

    @torch.inference_mode()
    def forward(self, grid, features, regions, complaint, localized):
        cues = cue_mask(complaint_tokens(complaint).unsqueeze(0)).to(grid.device)
        hit = TARGET in localized
        logits, tokens, valid = self.baseline(grid, features, regions)
        scores = self.correction(logits, tokens, valid, cues, torch.tensor([hit], device=grid.device))
        before = logits[0, COLUMN].sigmoid().item()
        after = scores[0, COLUMN].item()
        cap = DELTA_CLAMP if hit else DELTA_CLAMP_UNLOCALIZED
        if not (0 <= before <= 1 and 0 <= after <= 1 and abs(after - before) <= cap + 1e-6):
            raise ValueError("Invalid experimental score")
        return {
            "status": "completed", "research_only": True, "class": TARGET,
            "model_id": "effusion-cv-" + WEIGHT_SHA256[:12],
            "localized": hit, "limit": cap,
            "cues": [term for term, used in zip(TERMS, cues[0].tolist()) if used],
            "image_score": round(before, 5), "score": round(after, 5),
            "delta": round(round(after, 5) - round(before, 5), 5),
        }


def load_effusion_experiment(versions, device):
    path = local_file("models/chest_effusion_correction_cv.pt")
    try:
        data = path.read_bytes()
        if (hashlib.sha256(data).hexdigest() != WEIGHT_SHA256
                or versions.get("yolo_sha256") != DETECTOR_SHA256):
            raise ValueError("Unexpected experiment or detector weights")
        ckpt = torch.load(io.BytesIO(data), weights_only=True, map_location="cpu")
        if (ckpt["target"] != TARGET or ckpt["target_index"] != COLUMN
                or ckpt["terms"] != TERMS or ckpt["allowed"] != [True, True]
                or ckpt["research_only"] is not True
                or any(ckpt[key] != versions.get(key) for key in ("preprocessing", "resnet18_sha256"))):
            raise ValueError("Incompatible experimental model")
        return EffusionExperiment(ckpt).to(device)
    except (OSError, KeyError, RuntimeError, ValueError) as exc:
        logging.warning("胸腔积液实验分支未加载，保留九类评分 (%s)", type(exc).__name__)
        return None
