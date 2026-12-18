# modules/text_analysis/clinical_text_analyzer.py
import re
from typing import Dict, Any, List
from utils.logger import medical_log

class ClinicalTextAnalyzer:
    """
    临床病历 NLP 文本分析模块（传统规则与疾病匹配引擎）
    满足：支持自然语言主诉输入、关键信息自动提取、症状疾病匹配、提供初步建议
    """
    def __init__(self):
        # 1. 定义核心医学关键词字典（用于特征提取）
        self.symptom_keywords = {
            "fever": ["发热", "发烧", "高热", "体温高", "低烧"],
            "cough": ["咳嗽", "咳痰", "黄痰", "浓痰", "白痰"],
            "dyspnea": ["胸闷", "气促", "呼吸困难", "喘不上气", "呼吸急促"],
            "chest_pain": ["胸痛", "肋骨痛", "胸口痛"]
        }
        
        # 2. 定义症状疾病匹配权重矩阵（用于实现症状与疾病的科学匹配）
        # 权重范围 0.0 ~ 1.0，数值越高代表该症状指向该疾病的概率越大
        self.disease_matrix = {
            "细菌性肺炎 (Bacterial Pneumonia)": {
                "fever": 0.4,
                "cough": 0.3,
                "dyspnea": 0.9,
                "chest_pain": 0.8,
                "keywords_bonus": ["黄痰", "浓痰", "寒战", "高热"]
            },
            "病毒性肺炎 (Viral Pneumonia)": {
                "fever": 0.8,
                "cough": 0.8,
                "dyspnea": 0.5,
                "chest_pain": 0.2,
                "keywords_bonus": ["干咳", "白痰", "乏力", "肌肉酸痛"]
            },
            "普通感冒 (Common Cold)": {
                "fever": 0.5,
                "cough": 0.5,
                "dyspnea": 0.0,
                "chest_pain": 0.0,
                "keywords_bonus": ["流涕", "打喷嚏", "鼻塞", "咽痛"]
            }
        }

    def analyze_symptoms(self, text: str) -> Dict[str, Any]:
        """
        核心解析函数
        """
        medical_log("开始提取主诉中的规则证据", "info")
        
        if not text:
            return {"success": False, "error": "输入主诉文本为空"}

        # ---- 步骤 1：自动提取关键信息 (正则 + 关键词) ----
        extracted_features = []
        matched_categories = set()
        mentions = []
        negation = re.compile(r"(?:未见|未出现|未诉|否认|没有|无明显|不伴有|无|没|不)[^，。；、,.;!?！？]*$")

        def is_negated(start):
            clause = re.split(r"[，。；、,.;!?！？\n]|但是|但|伴有", text[:start])[-1]
            return bool(negation.search(clause))
        
        for category, keywords in self.symptom_keywords.items():
            for kw in keywords:
                for match in re.finditer(re.escape(kw), text):
                    status = "negated" if is_negated(match.start()) else "mentioned"
                    mentions.append({"term": kw, "status": status, "start": match.start(), "end": match.end()})
                    if status == "mentioned":
                        matched_categories.add(category)
                        if kw not in extracted_features:
                            extracted_features.append(kw)
        mentions.sort(key=lambda item: item["start"])

        # 提取体温数值 (支持 38.5度, 39℃, 37.8)
        temp_match = re.search(r'(?:体温\s*[:：]?\s*)?(\d{2}(?:\.\d+)?)(?:\s*[℃度])', text)
        temperature = float(temp_match.group(1)) if temp_match else None

        # 提取持续天数
        duration_match = re.search(r'(\d+\s*[天周月])', text)
        duration = duration_match.group(1) if duration_match else "未知"

        # ---- 步骤 2：实现症状与疾病的匹配评分 ----
        match_scores = {}
        for disease, rules in self.disease_matrix.items():
            score = 0.0
            # 基础症状分
            for category in matched_categories:
                score += rules.get(category, 0.0)
            
            # 核心特征词加分项（医学特异性表现）
            for bonus_kw in rules.get("keywords_bonus", []):
                if any(not is_negated(m.start()) for m in re.finditer(re.escape(bonus_kw), text)):
                    score += 0.3 
            
            match_scores[disease] = round(score, 2)

        # 找出匹配得分最高的疾病作为初步诊断建议
        suggested_disease = max(match_scores, key=match_scores.get)
        highest_score = match_scores[suggested_disease]

        # ---- 步骤 3：根据评分提供初步诊断建议 ----
        if highest_score == 0:
            suggested_disease = ""
            preliminary_advice = "未检测到明显的呼吸道系统疾病特征，建议结合临床检查。"
            risk_level = "LOW"
        elif "Pneumonia" in suggested_disease or "肺炎" in suggested_disease:
            preliminary_advice = f"文本特征高度匹配【{suggested_disease}】。患者伴有下呼吸道受累体征，建议立即启动胸部X光片影像学智能筛查。"
            risk_level = "HIGH" if (temperature and temperature >= 38.5) else "MEDIUM"
        else:
            preliminary_advice = f"基础特征提示【{suggested_disease}】可能性大。暂无明显肺部实质病变指征，注意观察体温变化。"
            risk_level = "LOW"

        return {
            "success": True,
            "extracted_vitals": {
                "detected_symptoms": extracted_features,
                "symptom_mentions": mentions,
                "body_temperature": f"{temperature}℃" if temperature else "未提及",
                "duration": duration
            },
            "disease_matching_scores": match_scores,
            "preliminary_assessment": {
                "suggested_disease": suggested_disease,
                "risk_level": risk_level,
                "advice": preliminary_advice
            }
        }
