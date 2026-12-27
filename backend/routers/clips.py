"""Candidate detection, clip export, review & file serving."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from ..analytics.workbook import sync_workbook
from ..db import get_conn, jdump, now_iso
from ..intelligence.genre import available_genres, train_from_confirmed
from ..jobs import detect_candidates, export_clip
from ..models import (
    BatchDeleteCreate,
    BatchDownloadCreate,
    CandidateBatchCreate,
    CandidateBulkAction,
    CandidateExportBatch,
    CandidatesRequest,
    ClipExportRequest,
    ClipUpdate,
)

router = APIRouter(prefix="/api/clips", tags=["clips"])


@router.get("/genres")
def genres():
    return {"genres": available_genres()}


@router.get("/candidates")
def list_candidates(source_id: int | None = None, gate_status: str | None = None):
    with get_conn() as conn:
        sql = "SELECT * FROM candidates WHERE 1=1"
        params: list = []
        if source_id:
            sql += " AND source_id=?"
            params.append(source_id)
        if gate_status:
            sql += " AND gate_status=?"
            params.append(gate_status)
        sql += " ORDER BY id DESC LIMIT 300"
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


@router.post("/candidates")
def run_candidates(body: CandidatesRequest):
    try:
        return detect_candidates(body)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.post("/candidates/batch", status_code=201)
def batch_create_candidates(body: CandidateBatchCreate):
    """User-selected transcript ranges become candidates in one call."""
    for r in body.ranges:
        if r.end_sec <= r.start_sec + 0.5:
            raise HTTPException(
                400, f"Invalid range {r.start_sec}-{r.end_sec}: end must come after start")
    with get_conn() as conn:
        if not conn.execute("SELECT id FROM sources WHERE id=?", (body.source_id,)).fetchone():
            raise HTTPException(404, "Source not found")
        created = []
        for r in body.ranges:
            cur = conn.execute(
                "INSERT INTO candidates(source_id,start_sec,end_sec,predicted_genre,"
                "gate_status,created_at) VALUES (?,?,?,?,?,?)",
                (body.source_id, r.start_sec, r.end_sec, r.predicted_genre,
                 "pending_user", now_iso()),
            )
            cid = cur.lastrowid
            created.append(cid)
            # mark overlaps with existing candidates for the same source
            rows = conn.execute(
                "SELECT id, start_sec, end_sec FROM candidates WHERE source_id=? AND id<>?",
                (body.source_id, cid),
            ).fetchall()
            hits = {str(row["id"]): f"Candidate #{row['id']}: {row['start_sec']:.2f}-{row['end_sec']:.2f}s"
                    for row in rows
                    if max(0.0, min(r.end_sec, row["end_sec"]) - max(r.start_sec, row["start_sec"])) > 0}
            if hits:
                note = ("Reused segment overlaps " + "; ".join(hits.values())
                        + ". Previous asset reused — tweak caption/angle before posting to another channel.")
                conn.execute("UPDATE candidates SET overlap_info=?, reuse_note=? WHERE id=?",
                             (jdump(hits), note, cid))
    return {"created": len(created), "ids": created}


@router.post("/candidates/bulk")
def bulk_candidates(body: CandidateBulkAction):
    status = "accepted" if body.action == "accept" else "rejected_user"
    placeholders = ",".join("?" * len(body.ids))
    with get_conn() as conn:
        conn.execute(f"UPDATE candidates SET gate_status=? WHERE id IN ({placeholders})",
                     [status, *body.ids])
        updated = conn.execute(
            f"SELECT COUNT(*) AS n FROM candidates WHERE id IN ({placeholders})",
            body.ids).fetchone()["n"]
    return {"updated": updated, "action": body.action, "status": status}


@router.post("/candidates/export")
def export_candidates(body: CandidateExportBatch):
    """Export several candidates sequentially; per-candidate failures don't stop the batch."""
    placeholders = ",".join("?" * len(body.ids))
    with get_conn() as conn:
        rows = conn.execute(f"SELECT * FROM candidates WHERE id IN ({placeholders})",
                            body.ids).fetchall()
    if not rows:
        raise HTTPException(404, "No candidates found")
    exported, failures = [], []
    for row in rows:
        try:
            clip = export_clip(ClipExportRequest(
                project_id=body.project_id, source_id=row["source_id"],
                start_sec=row["start_sec"], end_sec=row["end_sec"],
                aspect_ratio=body.aspect_ratio, crop_mode=body.crop_mode,
                captions_enabled=body.captions_enabled,
                normalize_audio=body.normalize_audio,
                use_smart_boundaries=body.use_smart_boundaries,
                end_pad_sec=body.end_pad_sec,
                confirmed_genre=row["predicted_genre"] or None,
                genre_confidence=row["genre_confidence"],
            ))
            exported.append({"candidate_id": row["id"], "clip_id": clip["id"],
                             "filename": clip["filename"]})
        except Exception as exc:
            failures.append({"candidate_id": row["id"], "error": str(exc)})
    sync_workbook()
    return {"exported": exported, "failures": failures}


@router.get("")
def list_clips(project_id: int | None = None):
    with get_conn() as conn:
        if project_id:
            rows = conn.execute("SELECT * FROM clips WHERE project_id=? ORDER BY id DESC",
                                (project_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM clips ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


@router.post("", status_code=201)
def create_clip(body: ClipExportRequest):
    try:
        return export_clip(body)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.post("/train-genre")
def train_genre():
    return train_from_confirmed()


@router.post("/batch-download")
def batch_download(body: BatchDownloadCreate):
    """Zip selected rendered clips (mp4 + optional .ass/thumbnail) and stream it."""
    placeholders = ",".join("?" * len(body.clip_ids))
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT id, filename, output_path, thumb_path, ass_path FROM clips WHERE id IN ({placeholders})",
            body.clip_ids,
        ).fetchall()
    if not rows:
        raise HTTPException(404, "No clips found")
    buf = io.BytesIO()
    added = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for row in rows:
            for key, fallback_suffix in (("output_path", ".mp4"), ("ass_path", ".ass"), ("thumb_path", ".jpg")):
                p = row[key]
                if not p:
                    continue
                fp = Path(p)
                if not fp.is_file():
                    continue
                # keep names unique across clips
                arcname = fp.name if key == "output_path" else f"{Path(row['filename']).stem}{fallback_suffix}"
                zf.write(fp, arcname=arcname)
                if key == "output_path":
                    added += 1
    if added == 0:
        raise HTTPException(404, "No clip media files found on disk")
    buf.seek(0)
    headers = {"Content-Disposition": 'attachment; filename="emc2_clips.zip"'}
    return StreamingResponse(buf, media_type="application/zip", headers=headers)


@router.post("/batch-delete")
def batch_delete(body: BatchDeleteCreate):
    """Delete selected clips (DB rows + media files) and report freed space."""
    placeholders = ",".join("?" * len(body.clip_ids))
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT id, output_path, thumb_path, ass_path FROM clips WHERE id IN ({placeholders})",
            body.clip_ids,
        ).fetchall()
        if not rows:
            raise HTTPException(404, "No clips found")
        if body.dry_run:
            freed = 0
            for row in rows:
                for key in ("output_path", "thumb_path", "ass_path"):
                    p = row[key]
                    if p and Path(p).is_file():
                        try:
                            freed += Path(p).stat().st_size
                        except OSError:
                            pass
            return {"deleted_count": len(rows), "freed_mb": round(freed / (1024 * 1024), 2), "dry_run": True}
        conn.execute(f"DELETE FROM clips WHERE id IN ({placeholders})", body.clip_ids)
    freed = 0
    for row in rows:
        for key in ("output_path", "thumb_path", "ass_path"):
            p = row[key]
            if not p:
                continue
            fp = Path(p)
            if fp.is_file():
                try:
                    freed += fp.stat().st_size
                    fp.unlink()
                except OSError:
                    pass
    sync_workbook()
    return {"deleted_count": len(rows), "freed_mb": round(freed / (1024 * 1024), 2)}


@router.get("/{clip_id}")
def get_clip(clip_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Clip not found")
    return dict(row)


@router.patch("/{clip_id}")
def patch_clip(clip_id: int, body: ClipUpdate):
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if not fields:
        raise HTTPException(400, "No fields to update")
    with get_conn() as conn:
        conn.execute(f"UPDATE clips SET {','.join(f'{k}=?' for k in fields)} WHERE id=?",
                     [*fields.values(), clip_id])
        row = conn.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Clip not found")
    sync_workbook()
    return dict(row)


@router.delete("/{clip_id}")
def delete_clip(clip_id: int, delete_file: bool = False):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Clip not found")
        conn.execute("DELETE FROM clips WHERE id=?", (clip_id,))
    if delete_file:
        for key in ("output_path", "thumb_path", "ass_path"):
            p = row[key]
            if p and Path(p).is_file():
                try:
                    Path(p).unlink()
                except OSError:
                    pass
    sync_workbook()
    return {"deleted": clip_id, "file_deleted": delete_file}


@router.get("/{clip_id}/file")
def clip_file(clip_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT output_path, filename FROM clips WHERE id=?", (clip_id,)).fetchone()
    if not row or not Path(row["output_path"]).is_file():
        raise HTTPException(404, "Clip media not found")
    return FileResponse(row["output_path"], media_type="video/mp4", filename=row["filename"])


@router.get("/{clip_id}/thumbnail")
def clip_thumb(clip_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT thumb_path FROM clips WHERE id=?", (clip_id,)).fetchone()
    if not row or not row["thumb_path"] or not Path(row["thumb_path"]).is_file():
        raise HTTPException(404, "Thumbnail not found")
    return FileResponse(row["thumb_path"], media_type="image/jpeg")
