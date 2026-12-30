"""Clinician-owned, append-only diagnostic rounds for screening reports."""

import json
from time import time
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field

DIAGNOSTIC_STATUS = {
    "pending": "诊断待明确",
    "awaiting_checks": "待补充检查",
    "confirmed": "诊断已明确",
    "no_abnormality": "未见明确异常",
}


class Direction(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    basis: str = Field(default="", max_length=500)
    verification: str = Field(default="", max_length=500)
    decision: Literal["undecided", "retained", "deferred"] = "undecided"
    note: str = Field(default="", max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=30)


class FollowupCheck(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    purpose: str = Field(default="", max_length=500)
    planned_at: str = Field(default="", max_length=40)
    status: Literal["planned", "completed", "cancelled"] = "planned"
    result: str = Field(default="", max_length=1000)
    observed_at: str = Field(default="", max_length=40)
    source: str = Field(default="", max_length=120)


class DiagnosticProgress(BaseModel):
    revision: int = Field(default=0, ge=0)
    status: Literal["pending", "awaiting_checks", "confirmed", "no_abnormality"] = "pending"
    standard_condition: str = Field(default="", max_length=120)
    directions: list[Direction] = Field(default_factory=list, max_length=12)
    checks: list[FollowupCheck] = Field(default_factory=list, max_length=12)
    check_plan: str = Field(default="", max_length=2000)
    intent: Literal["plan", "reassess", "report"] = "plan"


def review_progress(progress, rounds, clean):
    """Pass the selected directions and prior clinician observations, never internal IDs."""
    def fields(item, keys):
        return {key: clean(item.get(key) or "") for key in keys}

    current = progress.model_dump()
    history = []
    for record in reversed(rounds[:8]):
        previous = fields(record, ("status", "conclusion", "check_plan", "followup"))
        previous["directions"] = [
            fields(item, ("title", "decision", "note")) for item in record.get("directions", [])
        ]
        previous["completed_checks"] = [
            fields(item, ("title", "observed_at", "result"))
            for item in record.get("checks", []) if item.get("status") == "completed" and item.get("result")
        ]
        history.append(previous)
    return {
        "status": progress.status, "intent": progress.intent,
        "directions": [
            {"ref": f"D{i}", **fields(item, ("title", "basis", "verification", "decision", "note"))}
            for i, item in enumerate(current["directions"], 1)
        ],
        "checks": [
            fields(item, ("title", "purpose", "planned_at", "status", "result", "observed_at", "source"))
            for item in current["checks"]
        ],
        "check_plan": clean(progress.check_plan),
        "earlier_rounds_omitted": max(0, len(rounds) - 8),
        "previous_rounds": history,
    }


def list_rounds(conn, report_id):
    return [
        {**json.loads(row["details"]), "revision": row["revision"],
         "report_version": row["report_version"], "created_at": row["created_at"]}
        for row in conn.execute(
            """SELECT * FROM diagnosis_care_rounds WHERE report_id=?
               ORDER BY revision DESC""", (report_id,)
        )
    ]


def check_round_revision(conn, report_id, revision):
    latest = conn.execute(
        "SELECT COALESCE(MAX(revision), 0) FROM diagnosis_care_rounds WHERE report_id=?",
        (report_id,),
    ).fetchone()[0]
    if latest != revision:
        raise HTTPException(409, "诊断记录已有更新，请重新打开报告后核对")


def append_round(conn, report_id, version, progress, *, conclusion, followup,
                 patient_text, draft=None, source="manual", actor_id=""):
    check_round_revision(conn, report_id, progress.revision)
    entry = {
        **progress.model_dump(exclude={"revision"}), "conclusion": conclusion.strip(),
        "followup": followup.strip(), "patient_text": patient_text,
        "draft": draft, "source": source, "actor_id": actor_id,
    }
    revision = progress.revision + 1
    created_at = int(time())
    conn.execute(
        "INSERT INTO diagnosis_care_rounds VALUES (?, ?, ?, ?, ?)",
        (report_id, revision, version, created_at, json.dumps(entry, ensure_ascii=False)),
    )
    if source != "publication":
        conn.execute(
            """DELETE FROM diagnosis_care_drafts WHERE report_id=? AND report_version=?
               AND (conclusion<>? OR COALESCE(diagnostic_status,'')<>? OR COALESCE(standard_condition,'')<>?)""",
            (report_id, version, entry["conclusion"], progress.status, progress.standard_condition),
        )
    return {**entry, "revision": revision, "report_version": version, "created_at": created_at}


def prepare_ai_round(conn, report_id, version, progress, *, conclusion, followup, patient_text, actor_id):
    rounds = list_rounds(conn, report_id)
    latest = rounds[0] if rounds else None
    inputs = {**progress.model_dump(exclude={"revision"}), "conclusion": conclusion.strip(),
              "followup": followup.strip(), "patient_text": patient_text}
    if not (latest and latest["report_version"] == version and latest["source"] != "publication"
            and all(latest.get(key) == value for key, value in inputs.items())):
        latest = append_round(conn, report_id, version, progress, conclusion=conclusion, followup=followup,
                              patient_text=patient_text, actor_id=actor_id)
    attempt = uuid4().hex
    persist_ai_round(conn, report_id, {**latest, "ai_attempt": attempt})
    return latest, attempt


def persist_ai_round(conn, report_id, record):
    details = {key: value for key, value in record.items() if key not in {"revision", "report_version", "created_at"}}
    conn.execute("UPDATE diagnosis_care_rounds SET details=? WHERE report_id=? AND revision=?",
                 (json.dumps(details, ensure_ascii=False), report_id, record["revision"]))
