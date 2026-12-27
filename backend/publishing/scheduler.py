"""Publishing scheduler with mandatory guardrails, approvals, retries & export-bundle fallback."""

from __future__ import annotations

import json
import shutil
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ..analytics.workbook import sync_workbook
from ..config import EXPORTS
from ..db import get_conn, jdump, jload, now_iso
from . import youtube
from .oauth import get_credentials


def _guardrails(project_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM automation_settings WHERE project_id=?", (project_id,)
        ).fetchone()
    if not row:
        with get_conn() as c:
            c.execute("INSERT OR IGNORE INTO automation_settings(project_id) VALUES (?)", (project_id,))
            row = c.execute("SELECT * FROM automation_settings WHERE project_id=?",
                            (project_id,)).fetchone()
    return dict(row)


def _in_window(windows: list[str]) -> bool:
    if not windows:
        return True
    now = datetime.now(timezone.utc).strftime("%H:%M")
    for w in windows:
        try:
            start, end = w.split("-")
            if start <= now <= end or (start > end and (now >= start or now <= end)):
                return True
        except ValueError:
            continue
    return False


def queue_clip(project_id: int, clip_id: int, platform: str = "youtube",
               scheduled_at: str | None = None, approved: bool = False,
               description: str | None = None) -> dict:
    with get_conn() as conn:
        clip = conn.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    if not clip:
        raise ValueError("Clip not found")
    g = _guardrails(project_id)
    reasons = []
    if not g["rights_confirmed"]:
        reasons.append("rights_confirmed must be checked in Auto guardrails")
    if g["duplicate_check_enabled"] and (clip["duplicate_score"] or 0) >= 75:
        reasons.append("duplicate_content_check flagged this clip (>=75%)")
    if approved and (clip["genre_confidence"] or 0) < g["approval_threshold_pct"]:
        reasons.append(f"approval_threshold {g['approval_threshold_pct']}% not met")
    if reasons:
        return {"queued": False, "blocked": True, "reasons": reasons}
    desc = (description or (clip["reuse_note"] if "reuse_note" in clip.keys() else "") or "").strip() or None
    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO publish_queue(project_id,clip_id,platform,scheduled_at,status,
                                      approval_required,approved_by_user,description,created_at)
            VALUES (?,?,?,?,'queued',?,?,?,?)
        """, (project_id, clip_id, platform, scheduled_at or now_iso(),
              1 if g["approval_threshold_pct"] > 0 else 0,
              1 if approved else 0, desc, now_iso()))
        qid = cur.lastrowid
    sync_workbook()
    with get_conn() as conn:
        return {"queued": True, "item": dict(conn.execute(
            "SELECT * FROM publish_queue WHERE id=?", (qid,)).fetchone())}


def export_bundle(queue_id: int) -> dict:
    """Safe fallback for platforms without supported API access (or quota exhaustion)."""
    with get_conn() as conn:
        q = conn.execute("SELECT * FROM publish_queue WHERE id=?", (queue_id,)).fetchone()
        clip = conn.execute("SELECT * FROM clips WHERE id=?", (q["clip_id"],)).fetchone() if q else None
        sugg = conn.execute("SELECT * FROM ai_suggestions WHERE clip_id=? ORDER BY id DESC LIMIT 1",
                            (q["clip_id"],)).fetchone() if q else None
    if not q or not clip:
        raise ValueError("Queue item or clip not found")
    bundle_dir = EXPORTS / "bundles" / f"bundle_{queue_id}_{uuid.uuid4().hex[:6]}"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    media = Path(clip["output_path"])
    if media.is_file():
        shutil.copy2(media, bundle_dir / media.name)
    metadata = {
        "queue_id": queue_id,
        "platform": q["platform"],
        "scheduled_at": q["scheduled_at"],
        "clip_seed": clip["seed"],
        "filename": clip["filename"],
        "genre": clip["confirmed_genre"] or clip["predicted_genre"],
        "genre_confidence": clip["genre_confidence"],
        "quality_overall": clip["quality_overall"],
        "title": title_for_clip(clip, sugg),
        "description": (q["description"] if "description" in q.keys() and q["description"] else
                        ((jload(sugg["caption_versions_json"], [""]) or [""])[0] if sugg else "")),
        "hashtags": jload(sugg["hashtags_json"], []) if sugg else [],
        "note": "Export bundle — manual upload fallback for unverified/unsupported platforms.",
    }
    (bundle_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    zip_path = EXPORTS / "bundles" / f"{bundle_dir.name}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in bundle_dir.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(bundle_dir))
    return {"bundle": str(zip_path), "metadata": metadata}


def title_for_clip(clip: dict, sugg=None) -> str:
    if sugg and sugg["title"]:
        return str(sugg["title"]).lstrip("[CREATIVE] ").strip()[:100]
    genre = clip["confirmed_genre"] or clip["predicted_genre"] or "clip"
    return f"{genre.title()} moment — {clip['filename']}"[:100]


def publish_due(project_id: int | None = None) -> dict:
    """Process eligible queue items under strict guardrails."""
    from ..db import is_kill_switch_active

    if is_kill_switch_active():
        return {"ran": False, "blocked": "Global kill switch is active", "published": 0}
    with get_conn() as conn:
        sql = "SELECT * FROM publish_queue WHERE status IN ('queued','approved') ORDER BY scheduled_at"
        params: tuple = ()
        if project_id is not None:
            sql = ("SELECT * FROM publish_queue WHERE project_id=? "
                   "AND status IN ('queued','approved') ORDER BY scheduled_at")
            params = (project_id,)
        items = conn.execute(sql, params).fetchall()
    results: list[dict] = []
    counts = {"published": 0, "fallback": 0, "blocked": 0}
    for q in items:
        g = _guardrails(q["project_id"])
        if g["paused"] or not g["rights_confirmed"]:
            results.append({"queue_id": q["id"], "status": "blocked",
                            "reason": "Project automation paused or rights_confirmed false"})
            counts["blocked"] += 1
            continue
        if not _in_window(jload(g["publish_windows_json"], [])):
            results.append({"queue_id": q["id"], "status": "blocked", "reason": "Outside publishing time window"})
            counts["blocked"] += 1
            continue
        with get_conn() as conn:
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            day_count = conn.execute(
                "SELECT COUNT(*) n FROM publish_queue WHERE project_id=? AND status='published' AND scheduled_at LIKE ?",
                (q["project_id"], today + "%"),
            ).fetchone()["n"]
        if day_count >= g["max_clips_per_day"]:
            results.append({"queue_id": q["id"], "status": "blocked", "reason": "max_clips_per_day reached"})
            counts["blocked"] += 1
            continue
        with get_conn() as conn:
            clip = conn.execute("SELECT * FROM clips WHERE id=?", (q["clip_id"],)).fetchone()
            sugg = conn.execute("SELECT * FROM ai_suggestions WHERE clip_id=? ORDER BY id DESC LIMIT 1",
                                (q["clip_id"],)).fetchone()
        if not clip or not Path(clip["output_path"]).is_file():
            results.append({"queue_id": q["id"], "status": "failed", "reason": "Clip file missing (TTL expired?)"})
            with get_conn() as conn:
                conn.execute("UPDATE publish_queue SET status='failed',error=? WHERE id=?",
                             ("Clip file missing", q["id"]))
            continue
        if q["approval_required"] and not q["approved_by_user"]:
            results.append({"queue_id": q["id"], "status": "blocked", "reason": "Awaiting user approval"})
            counts["blocked"] += 1
            continue
        try:
            if not get_credentials():
                raise RuntimeError("YouTube OAuth not connected")
            desc = (q["description"] if "description" in q.keys() and q["description"] else
                    ((jload(sugg["caption_versions_json"], [""]) or [""])[0] if sugg else ""))
            up = youtube.upload_video(
                clip["output_path"], title_for_clip(clip, sugg),
                description=desc,
                tags=jload(sugg["hashtags_json"], []),
            )
            with get_conn() as conn:
                conn.execute("UPDATE publish_queue SET status='published',remote_url=?,error=NULL WHERE id=?",
                             (up["url"], q["id"]))
                conn.execute("UPDATE clips SET status='published' WHERE id=?", (clip["id"],))
                conn.execute("""
                    INSERT INTO performance(publish_id,clip_id,platform,retrieved_at,
                                            views,likes,comments,shares,watch_time_sec,
                                            avg_view_duration_sec,retention_pct,subscriber_delta)
                    VALUES (?,?,?,'N/A','N/A','N/A','N/A','N/A','N/A','N/A','N/A','N/A')
                """, (q["id"], clip["id"], q["platform"]))
            results.append({"queue_id": q["id"], "status": "published", "url": up["url"]})
            counts["published"] += 1
        except Exception as exc:
            bundle = export_bundle(q["id"])
            retries = q["retries"] + 1
            status = "failed" if retries >= g["max_failed_retries"] else "queued"
            with get_conn() as conn:
                conn.execute("UPDATE publish_queue SET status=?,retries=?,error=? WHERE id=?",
                             (status, retries, str(exc)[:500], q["id"]))
            results.append({"queue_id": q["id"], "status": status, "error": str(exc)[:300],
                            "export_bundle": bundle["bundle"]})
            counts["fallback"] += 1
    sync_workbook()
    return {"ran": True, **counts, "results": results}
