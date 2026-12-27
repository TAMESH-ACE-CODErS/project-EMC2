"""Source ingest (URL / local upload), probing, and word-level transcription."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from ..db import get_conn
from ..ingest.downloader import (
    classify_ingest_exception, download_url, probe_source, register_local_file,
)
from ..intelligence.transcribe import model_info, transcribe_source
from ..models import RightsUpdate
from ..config import TMP_WORK

log = logging.getLogger("emc2.ingest")
router = APIRouter(prefix="/api/sources", tags=["sources"])


@router.get("")
def list_sources(project_id: int | None = None):
    with get_conn() as conn:
        if project_id:
            rows = conn.execute("SELECT * FROM sources WHERE project_id=? ORDER BY id DESC",
                                (project_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM sources ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


@router.post("/url", status_code=201)
def add_url(project_id: int = Form(...), url: str = Form(...),
            cookies_from_browser: str | None = Form(None)):
    try:
        return download_url(project_id, url.strip(), cookies_from_browser)
    except Exception as exc:
        err = classify_ingest_exception(exc)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log.warning(
            "[%s] [EMC2 INGEST REJECTED] code=%s status=%s project_id=%s url=%r reason=%s",
            ts, err.code, err.status_code, project_id, (url or "")[:200], err.message,
            exc_info=True,
        )
        return JSONResponse(
            status_code=err.status_code,
            content={
                "detail": err.message,
                "code": err.code,
                "reason": err.message,
                "url": (url or "").strip()[:300],
            },
        )


@router.post("/upload", status_code=201)
async def upload_local(
    project_id: int = Form(...),
    file: UploadFile = File(...),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".mp3", ".wav"):
        raise HTTPException(400, f"Unsupported media extension: {ext}")
    dest = TMP_WORK / "downloads" / f"upload_{file.filename or 'media'}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    try:
        return register_local_file(project_id, dest, file.filename)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.get("/{source_id}")
def get_source(source_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Source not found")
    return dict(row)


@router.patch("/{source_id}/rights")
def set_rights(source_id: int, body: RightsUpdate):
    with get_conn() as conn:
        conn.execute("UPDATE sources SET rights_confirmed=? WHERE id=?",
                     (int(body.rights_confirmed), source_id))
        row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Source not found")
    return dict(row)


@router.get("/{source_id}/media")
def source_media(source_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT file_path FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row or not Path(row["file_path"]).is_file():
        raise HTTPException(404, "Source media not found")
    return FileResponse(row["file_path"])


@router.delete("/{source_id}/raw")
def delete_raw(source_id: int, dry_run: bool = False):
    """Delete only the raw source file; DB rows and exported clips are kept."""
    with get_conn() as conn:
        row = conn.execute("SELECT id, file_path, source_name FROM sources WHERE id=?", (source_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Source not found")
        active = conn.execute(
            "SELECT COUNT(*) AS n FROM candidates WHERE source_id=? AND gate_status IN ('pending_user','accepted')",
            (source_id,),
        ).fetchone()["n"]
    if active:
        raise HTTPException(409, f"Source still has {active} unexported/active candidate(s). Export or reject them before deleting the raw file.")
    p = row["file_path"]
    if not p or not Path(p).is_file():
        raise HTTPException(404, "Source file not found")
    fp = Path(p)
    size_mb = round(fp.stat().st_size / (1024 * 1024), 2)
    if dry_run:
        return {"deleted": False, "dry_run": True, "source_name": row["source_name"], "freed_mb": size_mb, "file": fp.name}
    try:
        fp.unlink()
    except OSError as exc:
        raise HTTPException(500, str(exc))
    return {"deleted": True, "source_name": row["source_name"], "freed_mb": size_mb, "file": fp.name}


@router.get("/{source_id}/probe")
def probe(source_id: int):
    try:
        return probe_source(source_id)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.post("/{source_id}/transcribe")
def transcribe(source_id: int, force: bool = False):
    try:
        return transcribe_source(source_id, force=force)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.get("/{source_id}/transcript")
def get_transcript(source_id: int):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM transcripts WHERE source_id=? ORDER BY id DESC LIMIT 1",
            (source_id,),
        ).fetchone()
    if not row:
        return {"source_id": source_id, "words": [], "segments": [], "model": model_info()}
    import json

    return {"id": row["id"], "source_id": source_id, "language": row["language"],
            "words": json.loads(row["words_json"]),
            "segments": json.loads(row["segments_json"]),
            "model_version": row["model_version"], "model": model_info()}
