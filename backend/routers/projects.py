"""Project CRUD, interchangeable modes, guardrails and retention policies."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..analytics.retention import set_policy, ttl_preview, ttl_run
from ..db import get_conn, jdump, now_iso
from ..models import GuardrailsUpdate, ProjectCreate, ProjectUpdate, RetentionUpdate

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("")
def list_projects():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY id").fetchall()
    return [dict(r) for r in rows]


@router.post("", status_code=201)
def create_project(body: ProjectCreate):
    # Default the auto-transcribe preference to ON for Auto-mode projects.
    auto_tr = body.auto_transcribe if body.auto_transcribe is not None else (body.mode == "auto")
    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO projects(name,description,mode,field_ownership_json,
                                 allowed_genres_json,min_confidence_pct,auto_transcribe,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?)
        """, (body.name, body.description, body.mode, jdump(body.field_ownership),
              jdump(body.allowed_genres), body.min_confidence_pct, int(auto_tr),
              now_iso(), now_iso()))
        pid = cur.lastrowid
        conn.execute("INSERT OR IGNORE INTO automation_settings(project_id) VALUES (?)", (pid,))
        conn.execute("INSERT OR IGNORE INTO retention_policies(project_id) VALUES (?)", (pid,))
        row = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    return dict(row)


@router.get("/{project_id}")
def get_project(project_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Project not found")
        g = conn.execute("SELECT * FROM automation_settings WHERE project_id=?", (project_id,)).fetchone()
        r = conn.execute("SELECT * FROM retention_policies WHERE project_id=?", (project_id,)).fetchone()
    return {**dict(row), "guardrails": dict(g) if g else None,
            "retention": dict(r) if r else None}


@router.patch("/{project_id}")
def update_project(project_id: int, body: ProjectUpdate):
    fields = {
        "name": body.name, "description": body.description, "mode": body.mode,
        "min_confidence_pct": body.min_confidence_pct,
        "auto_transcribe": (int(body.auto_transcribe)
                            if body.auto_transcribe is not None else None),
    }
    if body.field_ownership is not None:
        fields["field_ownership_json"] = jdump(body.field_ownership)
    if body.allowed_genres is not None:
        fields["allowed_genres_json"] = jdump(body.allowed_genres)
    sets = [f"{k}=?" for k, v in fields.items() if v is not None]
    if not sets:
        raise HTTPException(400, "No fields to update")
    with get_conn() as conn:
        conn.execute(f"UPDATE projects SET {','.join(sets)},updated_at=? WHERE id=?",
                     [v for v in fields.values() if v is not None] + [now_iso(), project_id])
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return dict(row)


@router.patch("/{project_id}/guardrails")
def update_guardrails(project_id: int, body: GuardrailsUpdate):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO automation_settings(project_id) VALUES (?)", (project_id,))
        fields = {
            "daily_target": body.daily_target, "weekly_target": body.weekly_target,
            "monthly_target": body.monthly_target, "max_clips_per_day": body.max_clips_per_day,
            "api_spend_cap_usd": body.api_spend_cap_usd,
            "approval_threshold_pct": body.approval_threshold_pct,
            "max_failed_retries": body.max_failed_retries,
            "publish_windows_json": (jdump(body.publish_windows)
                                     if body.publish_windows is not None else None),
            "platforms_json": (jdump(body.platforms) if body.platforms is not None else None),
            "category_limits_json": (jdump(body.category_limits)
                                     if body.category_limits is not None else None),
            "duplicate_check_enabled": (int(body.duplicate_check_enabled)
                                        if body.duplicate_check_enabled is not None else None),
            "rights_confirmed": (int(body.rights_confirmed)
                                 if body.rights_confirmed is not None else None),
            "paused": int(body.paused) if body.paused is not None else None,
        }
        sets = [f"{k}=?" for k, v in fields.items() if v is not None]
        if sets:
            conn.execute(f"UPDATE automation_settings SET {','.join(sets)} WHERE project_id=?",
                         [v for v in fields.values() if v is not None] + [project_id])
        row = conn.execute("SELECT * FROM automation_settings WHERE project_id=?",
                           (project_id,)).fetchone()
    return dict(row)


@router.put("/{project_id}/retention")
def update_retention(project_id: int, body: RetentionUpdate):
    return set_policy(project_id, body.model_dump())


@router.get("/{project_id}/retention/preview")
def retention_preview(project_id: int):
    return ttl_preview(project_id)


@router.post("/{project_id}/retention/run")
def retention_run(project_id: int):
    return ttl_run(project_id)
