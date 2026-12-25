"""Custom TTL auto-delete with dry-run preview; preserves SQLite & Excel records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import EXPORTS, TMP_WORK
from ..db import get_conn, now_iso

TTL_UNITS = {"years": 365 * 86400, "months": 30 * 86400, "days": 86400,
             "hours": 3600, "minutes": 60, "seconds": 1}


def total_ttl_seconds(parts: dict) -> int:
    return int(sum(int(parts.get(k) or 0) * secs for k, secs in TTL_UNITS.items()))


def set_policy(project_id: int, parts: dict) -> dict:
    total = total_ttl_seconds(parts)
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO retention_policies
                (project_id,years,months,days,hours,minutes,seconds,total_seconds)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(project_id) DO UPDATE SET
                years=excluded.years, months=excluded.months, days=excluded.days,
                hours=excluded.hours, minutes=excluded.minutes, seconds=excluded.seconds,
                total_seconds=excluded.total_seconds
        """, (project_id, parts.get("years", 0), parts.get("months", 0),
              parts.get("days", 0), parts.get("hours", 0), parts.get("minutes", 0),
              parts.get("seconds", 0), total))
    return {"project_id": project_id, "total_seconds": total}


def _eligible_files(project_id: int, total_seconds: int) -> list[Path]:
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=total_seconds)
    candidates: list[Path] = []
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT output_path, thumb_path, ass_path, created_at FROM clips WHERE project_id=?",
            (project_id,),
        ).fetchall()
    for r in rows:
        try:
            created = datetime.fromisoformat(r["created_at"])
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if created > cutoff:
            continue
        for key in ("output_path", "thumb_path", "ass_path"):
            p = r[key]
            if p and Path(p).is_file():
                candidates.append(Path(p))
    return candidates


def ttl_preview(project_id: int) -> dict:
    with get_conn() as conn:
        policy = conn.execute(
            "SELECT * FROM retention_policies WHERE project_id=?", (project_id,)
        ).fetchone()
    if not policy or policy["total_seconds"] <= 0:
        return {"configured": False, "files": [], "total_mb": 0.0,
                "message": "No retention TTL configured for this project."}
    files = _eligible_files(project_id, policy["total_seconds"])
    return {
        "configured": True,
        "project_id": project_id,
        "total_seconds": policy["total_seconds"],
        "files": [str(p) for p in files],
        "count": len(files),
        "total_mb": round(sum(p.stat().st_size for p in files) / (1024 * 1024), 2),
        "preserves": ["data/emc2.db", "analytics/emc2_tracker.xlsx"],
    }


def ttl_run(project_id: int) -> dict:
    preview = ttl_preview(project_id)
    if not preview["configured"]:
        return preview
    deleted, freed = 0, 0
    for file_str in preview["files"]:
        p = Path(file_str)
        try:
            size = p.stat().st_size
            p.unlink()
            deleted += 1
            freed += size
        except OSError:
            continue
    with get_conn() as conn:
        conn.execute("UPDATE retention_policies SET last_run_at=? WHERE project_id=?",
                     (now_iso(), project_id))
        conn.execute("UPDATE clips SET status='expired' WHERE project_id=? AND status!='expired'",
                     (project_id,))
    return {"configured": True, "project_id": project_id, "deleted": deleted,
            "freed_mb": round(freed / (1024 * 1024), 2),
            "preserves": preview["preserves"]}


def clean_temp(dry_run: bool = True, max_age_hours: float = 0.0) -> dict:
    files = [p for p in TMP_WORK.rglob("*") if p.is_file()
             and not str(p).lower().endswith((".db", ".xlsx"))]
    if max_age_hours > 0:
        cutoff = datetime.now(timezone.utc).timestamp() - max_age_hours * 3600
        files = [p for p in files if p.stat().st_mtime < cutoff]
    size = sum(p.stat().st_size for p in files)
    if not dry_run:
        for p in files:
            try:
                p.unlink()
            except OSError:
                pass
    return {"dry_run": dry_run, "files": [str(p) for p in files],
            "count": len(files), "total_mb": round(size / (1024 * 1024), 2)}


def tmp_usage() -> dict:
    files = [p for p in TMP_WORK.rglob("*") if p.is_file()]
    return {"mb": round(sum(p.stat().st_size for p in files) / (1024 * 1024), 2),
            "files": len(files)}
