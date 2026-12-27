"""Nine-label ROI and complaint fusion, shared by training and screening."""
import logging
import os
from pathlib import Path

import torch
from torch import nn
from torchvision.ops import roi_align

from modules.text_analysis.clinical_text_analyzer import (
    STATUS_LABELS, SYMPTOMS, extract_measurements, extract_mentions,
)

MEASUREMENT_LABELS = {
    "temperature": "体温", "oxygen": "血氧", "respiration": "呼吸频率",
    "pulse": "脉搏", "duration": "持续时间",
}
STATUS_SHORT = {
    "mentioned": "提及", "negated": "否认", "uncertain": "待确认", "historical": "既往",
}


LABELS = {
    "Cardiomegaly": "心影增大", "PleuralEffusion": "胸腔积液", "Consolidation": "肺实变",
    "Atelectasis": "肺不张", "Pneumothorax": "气胸", "PulmonaryEdema": "肺水肿",
    "Fracture": "骨折", "NoduleMass": "结节或肿块", "Emphysema": "肺气肿",
}
MAX_REGIONS = 8
MAX_TERMS = 24
VOCAB = {
    (category, status): 2 + index * len(STATUS_LABELS) + offset
    for index, category in enumerate((*SYMPTOMS, "temperature", "oxygen", "respiration", "pulse", "duration"))
    for offset, status in enumerate(STATUS_LABELS)
}
ID_TO_CATEGORY_STATUS = {token_id: key for key, token_id in VOCAB.items()}

# 每类异常允许哪些「主诉中提到(mentioned)」的线索对其施加文本增量。
# 推理期硬约束：无对应线索的类别 class_text_mask=0，0 × 任意值 = 0，
# 避免「主诉无外伤却给骨折 +0.125」这类整句门控硬伤。不重训、不改权重。
CLASS_TEXT_CUES = {
    # 只保留强指征：咳嗽/气短这类非特异症状不再打开心影增大、结节、气胸、骨折、
    # 肺水肿的门控，避免「主诉只写咳嗽，九类却有八类被判有线索」的伪区分度。
    "Cardiomegaly": set(),
    "PleuralEffusion": {"dyspnea", "chest_pain"},
    "Consolidation": {"fever", "chills", "sputum", "cough"},
    "Atelectasis": {"dyspnea"},
    "Pneumothorax": {"chest_pain", "trauma"},
    "PulmonaryEdema": {"wheeze"},
    "Fracture": {"trauma"},
    "NoduleMass": {"hemoptysis", "weight_loss", "night_sweats"},
    "Emphysema": {"smoking", "dyspnea"},
}
DELTA_CLAMP = 0.08
# 影像侧没有≥0.30 正式框的类别，文本增量上限单独收紧到 0.03：
# 纯文本不应把某一类推到 0.9 以上（原「肺不张 0.931 却无对应定位」）。
DELTA_CLAMP_UNLOCALIZED = 0.03
# YOLO 与融合头对同一类别使用不同写法（Pleural Effusion / Effusion / 胸腔积液），
# 判断「该类是否有正式框」前先归一化，否则带空格的名字永远匹配不上，
# 会退化成所有类别都按无框 0.03 处理。
CLASS_ALIASES = {
    "Cardiomegaly": ("cardiomegaly", "enlargedcardiomediastinum", "心影增大", "心脏增大"),
    "PleuralEffusion": ("pleuraleffusion", "effusion", "胸腔积液"),
    "Consolidation": ("consolidation", "肺实变", "实变"),
    "Atelectasis": ("atelectasis", "肺不张", "不张"),
    "Pneumothorax": ("pneumothorax", "气胸"),
    "PulmonaryEdema": ("pulmonaryedema", "edema", "肺水肿"),
    "Fracture": ("fracture", "骨折"),
    "NoduleMass": ("nodulemass", "noduleormass", "nodule", "mass", "结节或肿块", "结节", "肿块"),
    "Emphysema": ("emphysema", "肺气肿", "气肿"),
}
CLASS_LOOKUP = {alias: key for key, aliases in CLASS_ALIASES.items() for alias in aliases}
MODEL_ID = "mmads-roi-cross-attention-v1"
ROOT = Path(__file__).resolve().parents[2]


def complaint_tokens(text):
    mentions = [item for item in extract_mentions(text) if item["type"] != "finding"]
    measurements = [{**item, "category": item["key"]} for item in extract_measurements(text)]
    cues = sorted(mentions + measurements, key=lambda item: item["start"])
    ids = list(dict.fromkeys(VOCAB[(item["category"], item["status"])] for item in cues))[:MAX_TERMS]
    return torch.tensor([1, *ids, *([0] * (MAX_TERMS - len(ids)))], dtype=torch.long)


def class_text_mask(tokens):
    """Return a 9-dim per-class mask and the matched mentioned cues.

    Only cues explicitly mentioned (not negated/uncertain/historical) in the
    complaint can open the text gate for their clinically related classes.
    """
    mentioned = set()
    for token_id in tokens.tolist()[1:]:
        if token_id <= 0:
            continue
        key = ID_TO_CATEGORY_STATUS.get(token_id)
        if key and key[1] == "mentioned":
            mentioned.add(key[0])
    mask = [1.0 if mentioned & cues else 0.0 for cues in CLASS_TEXT_CUES.values()]
    return mask, sorted(mentioned)


def normalized_regions(boxes, width, height):
    """Select the strongest valid boxes and keep training/inference geometry identical."""
    regions = []
    for x1, y1, x2, y2, score in sorted(boxes, key=lambda row: -row[4]):
        coords = [max(0., min(1., coord / size)) for coord, size in zip((x1, y1, x2, y2), (width, height, width, height))]
        if score >= 0.30 and coords[0] < coords[2] and coords[1] < coords[3]:
            regions.append(coords)
            if len(regions) == MAX_REGIONS:
                break
    regions.extend([[0., 0., 0., 0.]] * (MAX_REGIONS - len(regions)))
    return torch.tensor(regions, dtype=torch.float32)


def region_features(grid, boxes):
    valid = (boxes[..., 2] > boxes[..., 0]) & (boxes[..., 3] > boxes[..., 1])
    regions = grid.new_zeros((grid.shape[0], MAX_REGIONS, grid.shape[1]))
    rows, cols = valid.nonzero(as_tuple=True)
    if rows.numel():
        size = grid.new_tensor([grid.size(3), grid.size(2), grid.size(3), grid.size(2)])
        rois = torch.cat((rows.to(grid.dtype).unsqueeze(1), boxes[rows, cols] * size), dim=1)
        regions[rows, cols] = roi_align(grid, rois, output_size=(2, 2), sampling_ratio=2, aligned=True).mean((2, 3))
    return regions


def resnet_grid(model, x):
    x = model.maxpool(model.relu(model.bn1(model.conv1(x))))
    return model.layer4(model.layer3(model.layer2(model.layer1(x))))


class RegionalFusionNet(nn.Module):
    def __init__(self, mode="fusion"):
        super().__init__()
        self.mode = mode
        dim = 64
        self.image_projection = nn.Linear(512, dim)
        self.grid_position = nn.Parameter(torch.zeros(1, 49, dim))
        self.region_position = nn.Sequential(nn.Linear(4, dim), nn.GELU(), nn.Linear(dim, dim))
        self.text_projection = nn.Embedding(len(VOCAB) + 2, dim, padding_idx=0)
        self.text_position = nn.Parameter(torch.zeros(1, MAX_TERMS + 1, dim))
        self.image_to_text = nn.MultiheadAttention(dim, 4, dropout=.1, batch_first=True)
        self.text_to_image = nn.MultiheadAttention(dim, 4, dropout=.1, batch_first=True)
        self.image_norm = nn.LayerNorm(dim)
        self.text_norm = nn.LayerNorm(dim)
        self.image_head = nn.Sequential(nn.LayerNorm(dim), nn.Dropout(.15), nn.Linear(dim, len(LABELS)))
        self.fusion_head = nn.Sequential(nn.Linear(dim * 2, dim), nn.GELU(), nn.Dropout(.15), nn.Linear(dim, len(LABELS)))

    @staticmethod
    def pool(tokens, valid):
        return (tokens * valid.unsqueeze(-1)).sum(1) / valid.sum(1, keepdim=True).clamp(min=1)

    def forward(self, grid, regions, boxes, text, *, return_baseline=False, return_attention=False,
                ablate_cross_attention=False):
        full_image = self.image_projection(grid.flatten(2).transpose(1, 2)) + self.grid_position
        image_mask = torch.ones_like(full_image[..., 0], dtype=torch.bool)
        image = full_image
        if self.mode != "image":
            roi_mask = (boxes[..., 2] > boxes[..., 0]) & (boxes[..., 3] > boxes[..., 1])
            roi = self.image_projection(regions) + self.region_position(boxes)
            image = torch.cat((full_image, roi), dim=1)
            image_mask = torch.cat((image_mask, roi_mask), dim=1)
        logits = self.image_head(self.pool(image, image_mask))
        if self.mode != "fusion":
            return logits

        text_mask = text != 0
        tokens = self.text_projection(text) + self.text_position
        # 第7框消融对照（推理期只读，不改权重、默认关闭）：关闭双向交叉注意力，
        # 令 matched_image / matched_text 归零，其余结构与完整融合完全一致，
        # 用于量化「去掉该模块」的净增益（清单 #6 核心创新证据）。
        if ablate_cross_attention:
            matched_image = torch.zeros_like(image)
            matched_text = torch.zeros_like(tokens)
            image_to_text_weights = None
            text_to_image_weights = None
        else:
            i2t = self.image_to_text(image, tokens, tokens, key_padding_mask=~text_mask,
                                     need_weights=return_attention)
            t2i = self.text_to_image(tokens, image, image, key_padding_mask=~image_mask,
                                     need_weights=return_attention)
            matched_image, image_to_text_weights = i2t[0], i2t[1]
            matched_text, text_to_image_weights = t2i[0], t2i[1]
        image_summary = self.pool(self.image_norm(image + matched_image), image_mask)
        text_summary = self.pool(self.text_norm(tokens + matched_text), text_mask)
        text_present = text_mask[:, 1:].any(dim=1, keepdim=True)
        fused = logits + self.fusion_head(torch.cat((image_summary, text_summary), dim=1)) * text_present
        if return_attention:
            attention = (text_to_image_weights, image_to_text_weights)
            return ((fused, logits), attention) if return_baseline else (fused, attention)
        return (fused, logits) if return_baseline else fused


def load_fusion(model_versions, device):
    path = Path(os.getenv("MMADS_FUSION_MODEL_PATH") or ROOT / "models" / "regional_fusion_v1.pt")
    if not path.is_file():
        return None
    try:
        checkpoint = torch.load(path, weights_only=True, map_location="cpu")
        keys = ("preprocessing", "resnet18_sha256", "yolo_sha256")
        if (checkpoint["model_id"] != MODEL_ID or checkpoint["labels"] != list(LABELS)
                or any(not model_versions.get(key) or model_versions[key] != checkpoint["features"][key] for key in keys)):
            raise ValueError("Mismatch in detector, image encoder, or preprocessing")
        model = RegionalFusionNet()
        model.load_state_dict(checkpoint["state_dict"], strict=True)
        return model.eval().to(device)
    except (KeyError, OSError, RuntimeError, ValueError):
        logging.exception("区域融合权重无法加载")
        return None


@torch.inference_mode()
def class_key(name):
    """归一化框的类名到九类之一；认不出返回 None（不参与定位判定）。"""
    raw = "".join(char for char in str(name).casefold() if char.isalnum())
    return CLASS_LOOKUP.get(raw)


def _token_word(token_id):
    """把 VOCAB token id 还原成可读的主诉词（含状态）。"""
    if token_id <= 1:
        return None
    key = ID_TO_CATEGORY_STATUS.get(int(token_id))
    if not key:
        return None
    category, status = key
    term = SYMPTOMS[category][0] if category in SYMPTOMS else MEASUREMENT_LABELS.get(category, category)
    short = STATUS_SHORT.get(status, status)
    return {"text": term, "category": category, "status": status, "label": f"{term}（{short}）"}


def _region_meta(boxes, width, height):
    """复现 normalized_regions 的排序与筛选，得到与 ROI 索引一一对应的框元信息。"""
    ordered = sorted(boxes, key=lambda row: -float(row.get("confidence") or 0))
    meta = []
    for box in ordered:
        conf = float(box.get("confidence") or 0)
        if conf < 0.30:
            continue
        coords = [float(box[k]) / size for k, size in
                  zip(("x1", "y1", "x2", "y2"), (width, height, width, height))]
        if not (coords[0] < coords[2] and coords[1] < coords[3]):
            continue
        key = class_key(box.get("class_name") or box.get("class_label"))
        label = box.get("class_label") or LABELS.get(key) or box.get("class_name") or "未分类"
        meta.append({"index": len(meta) + 1, "class": key, "label": label,
                     "confidence": round(conf, 4), "box": {k: box[k] for k in ("x1", "y1", "x2", "y2")}})
        if len(meta) == MAX_REGIONS:
            break
    return meta


def _build_attention(attn_pair, tokens, region_meta, width, height):
    """从双向交叉注意力权重提取词↔区域对齐（多头平均，推理期只读，不改权重）。"""
    text_to_image, image_to_text = attn_pair
    if text_to_image is None or image_to_text is None:
        return None
    roi_start = 49  # full_image 的 7×7 网格在前，ROI 追加在后
    roi_end = roi_start + MAX_REGIONS
    # 多头平均后：t2i (1, 25, 57) 取 ROI 列 → (25, 8)；i2t (1, 57, 25) 取 ROI 行 → (8, 25)
    t2i = text_to_image.mean(1)[0] if text_to_image.dim() == 4 else text_to_image[0]
    i2t = image_to_text.mean(1)[0] if image_to_text.dim() == 4 else image_to_text[0]
    word_to_region = t2i[:, roi_start:roi_end]  # (25, 8)
    region_to_word = i2t[roi_start:roi_end, :]  # (8, 25)
    words = []
    word_positions = []
    for pos, token_id in enumerate(tokens[0].tolist()):
        word = _token_word(token_id)
        if word:
            words.append(word)
            word_positions.append(pos)
    if not words or not region_meta:
        return None
    wp = torch.tensor(word_positions, dtype=torch.long)
    rp = torch.arange(len(region_meta), dtype=torch.long)
    w2r = word_to_region[wp][:, rp].tolist()
    r2w = region_to_word[rp][:, wp].tolist()
    # 生命体征/持续时间类 token 无病灶定位意义，不参与 peak 结论（清单 P0#5）；
    # 否认/待确认/既往表述同样不作正向结论句（清单 P1#7），避免「咯血（否认）」抢走 peak。
    non_clinical = {"持续时间", "体温", "血氧", "病程", "呼吸频率", "脉搏"}
    region_top_words = []
    peak = None
    for r_idx, region in enumerate(region_meta):
        ranked_all = sorted(range(len(words)), key=lambda j: -r2w[r_idx][j])
        ranked = ranked_all[:3]
        region_top_words.append({
            "region": region["index"], "label": region["label"],
            "top_words": [{"word": words[j]["label"], "weight": round(r2w[r_idx][j], 4)} for j in ranked],
        })
        for j in ranked_all:
            if words[j]["text"] in non_clinical or words[j]["status"] != "mentioned":
                continue
            weight = r2w[r_idx][j]
            if peak is None or weight > peak["weight"]:
                peak = {"word": words[j]["text"], "word_label": words[j]["label"],
                        "region": region["index"], "region_label": region["label"],
                        "confidence": region["confidence"], "weight": round(weight, 4)}
            break
    return {
        "words": words,
        "regions": region_meta,
        "word_to_region": [[round(v, 4) for v in row] for row in w2r],
        "region_top_words": region_top_words,
        "peak": peak,
        "note": "双向交叉注意力的多头平均权重，仅表示模型内部词—区域对齐偏向，不等于因果贡献或病灶定位依据。",
    }


def _build_ablation(model, grid, region_feats, regions, tokens, base_raw):
    """N3 词消融：删掉单个主诉临床词重跑前向，得「词 × 类别」连续因果 Δ。

    用纯网络前向原始分差（Δ = 完整 − 删词，均为 sigmoid 原始融合分，不经门控/限幅），
    得到连续、可解释的因果影响，避免与门控离散四档（0/±0.03/±0.08）混淆。
    注意力热格表示「词—区域对齐」，本表表示「删词对融合输出的因果影响」，二者本就不等价。
    仅作推理期对照，不改权重、不影响最终 scores；额外前向最多 4 次。
    """
    non_clinical = {"持续时间", "体温", "血氧", "病程", "呼吸频率", "脉搏"}
    candidates = []
    for pos, token_id in enumerate(tokens[0].tolist()):
        if pos == 0 or token_id <= 0:
            continue
        word = _token_word(token_id)
        if word and word["status"] == "mentioned" and word["text"] not in non_clinical:
            candidates.append((pos, word))
    rows = []
    for pos, word in candidates[:4]:
        ablated = tokens.clone()
        ablated[0, pos] = 0
        fused = model(grid, region_feats, regions, ablated)
        raw = torch.sigmoid(fused)[0].tolist()
        deltas = [round(b - a, 4) for b, a in zip(base_raw, raw)]
        affected = sorted(range(len(deltas)), key=lambda i: -abs(deltas[i]))[:3]
        rows.append({
            "word": word["text"], "label": word["label"], "category": word["category"],
            "deltas": deltas,
            "top_effects": [{"class": LABELS[list(LABELS)[i]], "delta": deltas[i]}
                            for i in affected if abs(deltas[i]) > 1e-4],
        })
    return {
        "rows": rows,
        "classes": [name for _, name in LABELS.items()],
        "note": "删除单个主诉词后九类融合分的变化（Δ = 完整 − 删词，纯网络前向原始分差，正数表示该词抬高该类别分数）。"
                "注意力热格表示词—区域对齐，本表表示删词对融合输出的因果影响，二者本就不等价；"
                "为推理期因果对照，不代表临床因果或病灶定位依据。",
    }


def _build_fusion_gain(model, grid, region_feats, regions, tokens, raw_scores, image_scores, mask, caps):
    """第7框（双向交叉注意力）增益对照：同一前向，纯推理期消融，不改权重。

    三组真实前向对比：
      1. 仅影像（image_head，无主诉、无交叉注意力）= image_scores
      2. 无交叉注意力融合（保留融合头，仅关闭双向交叉注意力）
      3. 完整融合（双向交叉注意力开启）
    「模块净增益」= 完整 − 无交叉注意力，量化第7框的真实贡献，证明不是伪融合。
    """
    fused_no_attn = model(grid, region_feats, regions, tokens, ablate_cross_attention=True)
    raw_no_attn = torch.sigmoid(fused_no_attn)[0].tolist()

    def gated(raw):
        return [img + max(-cap, min(cap, r - img)) * m
                for r, img, m, cap in zip(raw, image_scores, mask, caps)]

    scores_no_attn = gated(raw_no_attn)
    scores_full = gated(raw_scores)
    # 纯网络前向原始净增益（不经门控/限幅），直接反映交叉注意力对表示的改变
    raw_gain = [round(f - n, 4) for f, n in zip(raw_scores, raw_no_attn)]
    # 展示口径净增益（经门控/限幅后）
    gated_gain = [round(f - n, 4) for f, n in zip(scores_full, scores_no_attn)]
    ranked = sorted(range(len(LABELS)), key=lambda i: -abs(raw_gain[i]))
    names = [name for _, name in LABELS.items()]
    return {
        "classes": names,
        "image_only": [round(v, 5) for v in image_scores],
        "no_cross_attention": [round(v, 5) for v in scores_no_attn],
        "full_fusion": [round(v, 5) for v in scores_full],
        "raw_module_gain": raw_gain,
        "gated_module_gain": gated_gain,
        "max_raw_gain": round(max(abs(v) for v in raw_gain), 4),
        "top_effects": [{"class": names[i], "raw_gain": raw_gain[i], "gated_gain": gated_gain[i]}
                        for i in ranked[:3]],
        "note": "同一胸片与同一主诉下，仅关闭双向交叉注意力模块重跑前向的对照（不改任何权重）。"
                "raw_module_gain 为原始融合分差，gated_module_gain 为按类门控+限幅后的展示分差；"
                "非零增益说明该模块真实参与图文融合，但仅为推理期可解释对照，不代表临床疗效或诊断性能。",
    }


def predict_scores(model, grid, boxes, width, height, complaint, *, progress=None):
    coordinates = [(box["x1"], box["y1"], box["x2"], box["y2"], box["confidence"]) for box in boxes]
    regions = normalized_regions(coordinates, width, height).unsqueeze(0).to(grid.device)
    tokens = complaint_tokens(complaint).unsqueeze(0).to(grid.device)
    region_feats = region_features(grid, regions)
    (fused, baseline), attn_pair = model(
        grid, region_feats, regions, tokens,
        return_baseline=True, return_attention=True,
    )
    if progress:
        progress("score")
    if not torch.isfinite(fused).all() or not torch.isfinite(baseline).all():
        raise ValueError("Fusion model returned non-finite scores")
    raw_scores = torch.sigmoid(fused)[0].tolist()
    image_scores = torch.sigmoid(baseline)[0].tolist()
    mask, mentioned_cues = class_text_mask(tokens[0])
    localized = {
        key for key in (
            class_key(box.get("class_name") or box.get("class_label"))
            for box in boxes if float(box.get("confidence") or 0) >= 0.30
        ) if key
    }
    # 推理期硬约束：按类门控 + delta 限幅。无对应主诉线索 → delta=0；
    # 影像无正式框的类别上限收紧到 0.03，避免纯文本把分数顶到高分区。
    caps = [DELTA_CLAMP if key in localized else DELTA_CLAMP_UNLOCALIZED for key in LABELS]
    scores = [image_score + max(-cap, min(cap, raw_score - image_score)) * m
              for raw_score, image_score, m, cap in zip(raw_scores, image_scores, mask, caps)]
    attention = _build_attention(attn_pair, tokens, _region_meta(boxes, width, height), width, height)
    ablation = _build_ablation(model, grid, region_feats, regions, tokens, raw_scores)
    fusion_gain = _build_fusion_gain(model, grid, region_feats, regions, tokens, raw_scores, image_scores, mask, caps)
    return {
        "status": "completed",
        "model_id": MODEL_ID,
        "roi_count": int((regions[..., 2] > regions[..., 0]).sum().item()),
        "complaint_tokens": int((tokens[:, 1:] > 0).sum().item()),
        "mentioned_cues": mentioned_cues,
        "class_text_mask": {key: m for key, m in zip(LABELS, mask)},
        "localized_classes": sorted(key for key in localized if key),
        "attention": attention,
        "ablation": ablation,
        "fusion_gain": fusion_gain,
        "scores": [{"class": key, "label": name, "score": round(score, 5),
                    "image_score": round(image_score, 5), "complaint_delta": round(score - image_score, 5)}
                   for (key, name), score, image_score in zip(LABELS.items(), scores, image_scores)],
    }
