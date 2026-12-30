"""Locally curated, clinician-facing guideline reference cards.

按已确认诊断匹配适用指南核对卡（推理/展示层只读，不替代医师判断）。
每条指南注明来源、适用年龄与官方章节页；不确定/排除性结论不附指南卡。
"""

import re


CAP_NAMES = {"成人社区获得性肺炎", "社区获得性肺炎", "community-acquired pneumonia"}
UNCERTAIN = re.compile(r"待排|待查|待定|待确认|待明确|疑似|可疑|可能|考虑|排除|除外|否认|未见|不支持|\bsuspected\b|\bpossible\b|\bunlikely\b|\bno\b", re.I)
# 即使该病种允许「疑似」匹配，排除/否认类表述仍不得附指南卡。
EXCLUSION = re.compile(r"排除|除外|否认|未见|不支持|\bunlikely\b|\bno\b", re.I)

CAP_REFERENCES = (
    {
        "id": "nice-ng250-cap-place",
        "title": "评估严重程度与诊疗场所",
        "section": "1.2.1、1.2.7",
        "url": "https://www.nice.org.uk/guidance/qs110/chapter/Quality-statement-1-Mortality-risk-assessment",
        "draft": "结合临床评估及适用于当前诊疗场所的严重程度评估结果，确定后续诊疗场所和监测计划。",
    },
    {
        "id": "nice-ng250-cap-options",
        "title": "核对治疗方案的适用条件",
        "section": "1.6.1",
        "url": "https://www.nice.org.uk/guidance/NG250/chapter/recommendations#antibiotic-treatment-for-community-acquired-pneumonia",
        "draft": "由医师结合病情严重程度、并发症风险、过敏史及本地抗菌药物管理规范，确定适合本次就诊的治疗方案。",
    },
    {
        "id": "nice-ng250-cap-followup",
        "title": "说明复评安排与再次求医时机",
        "section": "1.10.1–1.10.4",
        "url": "https://www.nice.org.uk/guidance/qs110/chapter/Quality-statement-4-Information-about-community-acquired-pneumonia",
        "draft": "按医师约定复评，了解预计恢复过程。如症状明显加重或恢复情况与医师说明不符，请及时联系医疗机构。",
    },
)

COPD_REFERENCES = (
    {
        "id": "nice-ng115-copd-assessment",
        "title": "核对症状、急性加重风险与肺功能评估",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng115/chapter/Recommendations",
        "draft": "由医师结合症状评分、急性加重史及肺功能结果评估病情，确定随访与治疗计划。",
    },
    {
        "id": "nice-ng115-copd-inhaled",
        "title": "核对吸入治疗与吸入装置使用",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng115/chapter/Recommendations",
        "draft": "按症状与急性加重风险选择吸入治疗，并核对患者吸入装置使用技术。",
    },
    {
        "id": "nice-ng115-copd-nondrug",
        "title": "戒烟、疫苗接种与肺康复",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng115/chapter/Recommendations",
        "draft": "建议戒烟、按规范接种疫苗，符合条件者转介肺康复评估。",
    },
)

TB_REFERENCES = (
    {
        "id": "nice-ng33-tb-diagnosis",
        "title": "核对病原学检查与感染控制",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng33/chapter/Recommendations",
        "draft": "疑似或确诊肺结核时，按本地结核病防治流程核对病原学检查、隔离与转诊安排。",
    },
    {
        "id": "nice-ng33-tb-treatment",
        "title": "抗结核治疗方案与依从性随访",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng33/chapter/Recommendations",
        "draft": "由专科医师依据药敏结果与规范方案确定抗结核治疗，并安排依从性与不良反应随访。",
    },
    {
        "id": "nice-ng33-tb-contact",
        "title": "传染病报告与密切接触者筛查",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng33/chapter/Recommendations",
        "draft": "按当地法规完成传染病报告，并对密切接触者安排筛查。",
    },
)

SUSPECTED_LUNG_CANCER_REFERENCES = (
    {
        "id": "nice-ng12-lung-referral",
        "title": "影像可疑肺癌的转诊评估",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng12/chapter/Recommendations",
        "draft": "胸片提示肺部肿块等可疑肺癌征象时，按疑似肿瘤转诊路径尽快安排专科评估及进一步检查。",
    },
    {
        "id": "nice-ng12-lung-risk",
        "title": "核对危险因素与后续检查",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng12/chapter/Recommendations",
        "draft": "结合吸烟史等危险因素及后续影像或病理检查，明确诊断与分期评估路径。",
    },
    {
        "id": "nice-ng12-lung-followup",
        "title": "沟通检查计划与结果闭环",
        "section": "Recommendations",
        "url": "https://www.nice.org.uk/guidance/ng12/chapter/Recommendations",
        "draft": "向患者说明检查目的、时间安排及随访要求，确保检查结果回报与后续处理闭环。",
    },
)

# 已收录病种：terms 为结论首段小写精确匹配；age_rule 为 True 时必须核对年龄区间，
# uncertain_ok 为 True 时允许「疑似/可疑」表述（用于疑似肿瘤转诊路径）。
CONDITIONS = (
    {
        "label": "成人社区获得性肺炎",
        "terms": CAP_NAMES,
        "min_age": 18,
        "max_age": 150,
        "age_rule": True,
        "uncertain_ok": False,
        "source": "NICE NG250",
        "version": "2025",
        "references": CAP_REFERENCES,
        "note": "",
    },
    {
        "label": "慢性阻塞性肺疾病（肺气肿）",
        "terms": {"慢性阻塞性肺疾病", "慢阻肺", "copd", "chronic obstructive pulmonary disease",
                  "肺气肿", "emphysema"},
        "min_age": 16,
        "max_age": 150,
        "age_rule": True,
        "uncertain_ok": False,
        "source": "NICE NG115",
        "version": "现行版",
        "references": COPD_REFERENCES,
        "note": "影像提示肺气肿不等同于慢阻肺诊断，请结合症状、肺功能与暴露史核对。",
    },
    {
        "label": "肺结核",
        "terms": {"肺结核", "pulmonary tuberculosis", "tuberculosis"},
        "age_rule": False,
        "uncertain_ok": False,
        "source": "NICE NG33",
        "version": "现行版",
        "references": TB_REFERENCES,
        "note": "",
    },
    {
        "label": "疑似肺癌或肺部结节/肿块",
        "terms": {"疑似肺癌", "可疑肺癌", "肺结节", "肺部结节", "肺部肿块",
                  "lung nodule", "lung mass", "pulmonary nodule"},
        "age_rule": False,
        "uncertain_ok": True,
        "source": "NICE NG12",
        "version": "现行版",
        "references": SUSPECTED_LUNG_CANCER_REFERENCES,
        "note": "仅作疑似肺癌转诊路径参考，确诊须依据病理与专科评估。",
    },
)


def guideline_options(conclusion, patient_age, status=None, standard_condition=""):
    clauses = [clause.strip().lower() for clause in re.split(r"[，,；;。.（()）\n]", conclusion) if clause.strip()]
    diagnosis = standard_condition.strip().lower() or (clauses[0] if clauses else "")
    condition = next((item for item in CONDITIONS if diagnosis in item["terms"] or diagnosis == item["label"].lower()), None)
    if not condition:
        return {"sources": [], "message": "未匹配到适用指南。当前已收录已确认的成人社区获得性肺炎、"
                                           "慢性阻塞性肺疾病（肺气肿）、肺结核，以及疑似肺癌/肺部结节肿块的转诊核对卡，"
                                           "可继续手动填写医师建议。"}
    condition_terms = condition["terms"] | {condition["label"].lower()}
    relevant = [
        clause for clause in clauses
        if any(term in clause for term in condition_terms)
        or re.fullmatch(r"(?:尚未确诊|未确诊|待排|疑似|原因待明确|待明确|待确认|尚待明确|已排除)[。]?", clause)
    ]
    uncertain = any(UNCERTAIN.search(clause) or "未确诊" in clause for clause in relevant)
    excluded = any(EXCLUSION.search(clause) for clause in relevant)
    if status == "no_abnormality" or excluded or (uncertain and not condition["uncertain_ok"]):
        return {"sources": [], "message": "诊断文字与可用指南的适用条件可能不符，请核对诊断状态及所选病种。"}
    if status in ("pending", "awaiting_checks") and not condition["uncertain_ok"]:
        return {"sources": [], "message": "本次诊断待明确，确认后可查看相应诊疗指南。"}
    if condition["age_rule"]:
        raw_age = str(patient_age or "").strip()
        if not raw_age or raw_age in ("未提供", "待填写", "未知"):
            return {"sources": [], "message": f"未填写患者年龄，无法确认是否适用{condition['label']}指南"
                                               f"（{condition['min_age']} 岁及以上）。请先补充患者年龄后重新保存评估，"
                                               "或继续手动填写建议。"}
        age = re.fullmatch(r"([0-9]{1,3})(?:\s*(?:周)?岁)?", raw_age)
        if not age or not condition["min_age"] <= int(age[1]) <= condition["max_age"]:
            return {"sources": [], "message": f"本条指南参考仅适用于{condition['min_age']}–{condition['max_age']} 岁的"
                                               f"{condition['label']}病例，当前记录年龄「{raw_age}」不符合，"
                                               "可继续手动填写建议。"}
    message = f"适用于{condition['label']}。采纳前请结合本院规范与患者资料核对。"
    if condition["note"]:
        message = f"适用于{condition['label']}。{condition['note']}采纳前请结合本院规范与患者资料核对。"
    return {
        "message": message,
        "sources": [{**card, "source": condition["source"], "version": condition["version"]}
                    for card in condition["references"]],
    }
