"""Optional watermark presets, logo uploads (PNG/SVG), and live video-frame preview."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..config import PRESETS
from ..db import get_conn, now_iso
from ..media.watermark import compose_preview_frame
from ..models import WatermarkPresetIn, WatermarkPreviewIn

router = APIRouter(prefix="/api/watermarks", tags=["watermarks"])
LOGO_DIR = PRESETS / "logos"


@router.get("")
def list_presets():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM watermark_presets ORDER BY id").fetchall()]


@router.post("", status_code=201)
def create_preset(body: WatermarkPresetIn):
    with get_conn() as conn:
        try:
            cur = conn.execute("""
                INSERT INTO watermark_presets(name,logo_path,text,font,color,font_size,
                    opacity_pct,position,margin_px,start_sec,end_sec,animation,show_sec,every_sec,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (body.name, body.logo_path, body.text, body.font, body.color, body.font_size,
                  body.opacity_pct, body.position, body.margin_px, body.start_sec, body.end_sec,
                  body.animation, body.show_sec, body.every_sec, now_iso()))
        except Exception as exc:
            raise HTTPException(400, f"Preset name already exists or invalid: {exc}")
        row = conn.execute("SELECT * FROM watermark_presets WHERE id=?", (cur.lastrowid,)).fetchone()
    return dict(row)


@router.delete("/{preset_id}")
def delete_preset(preset_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM watermark_presets WHERE id=?", (preset_id,))
    return {"deleted": preset_id}


@router.post("/upload")
async def upload_logo(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".png", ".svg", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "Upload a PNG, SVG, JPG, or WebP logo")
    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in (file.filename or "logo"))
    dest = LOGO_DIR / safe
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    return {"logo_path": str(dest), "filename": file.filename, "ext": ext}


@router.post("/preview")
def preview_watermark(body: WatermarkPreviewIn):
    src_path = None
    if body.source_id:
        with get_conn() as conn:
            row = conn.execute("SELECT file_path FROM sources WHERE id=?", (body.source_id,)).fetchone()
        if row:
            src_path = row["file_path"]
    try:
        out = compose_preview_frame(src_path, body.time_sec, body.preset.model_dump(),
                                    body.aspect_ratio)
    except Exception as exc:
        raise HTTPException(400, str(exc))
    return FileResponse(out, media_type="image/png")
