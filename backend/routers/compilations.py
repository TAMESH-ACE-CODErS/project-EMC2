"""Compilations & countdown slideshow builder."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..analytics.workbook import sync_workbook
from ..config import EXPORTS, TMP_WORK
from ..db import get_conn, jdump, now_iso
from ..media.montage import build_montage
from ..models import CompilationCreate

router = APIRouter(prefix="/api/compilations", tags=["compilations"])


@router.get("")
def list_compilations(project_id: int | None = None):
    with get_conn() as conn:
        if project_id:
            rows = conn.execute("SELECT * FROM compilations WHERE project_id=? ORDER BY id DESC",
                                (project_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM compilations ORDER BY id DESC").fetchall()
        out = []
        for r in rows:
            items = conn.execute("SELECT * FROM compilation_items WHERE compilation_id=? ORDER BY order_index",
                                 (r["id"],)).fetchall()
            out.append({**dict(r), "items": [dict(i) for i in items]})
    return out


@router.post("", status_code=201)
def create_compilation(body: CompilationCreate):
    with get_conn() as conn:
        if body.clip_ids:
            placeholders = ",".join("?" for _ in body.clip_ids)
            sql = f"SELECT * FROM clips WHERE id IN ({placeholders})"
            params: list = list(body.clip_ids)
            if body.genre:
                sql += " AND (confirmed_genre=? OR predicted_genre=?)"
                params += [body.genre, body.genre]
            clips = conn.execute(sql, params).fetchall()
            by_id = {c["id"]: c for c in clips}
            ordered = [by_id[i] for i in body.clip_ids if i in by_id]
        elif body.top_n > 0:
            sql = "SELECT * FROM clips WHERE 1=1"
            params = []
            if body.genre:
                sql += " AND (confirmed_genre=? OR predicted_genre=?)"
                params += [body.genre, body.genre]
            sql += " ORDER BY COALESCE(quality_overall,0) DESC, COALESCE(genre_confidence,0) DESC LIMIT ?"
            params.append(body.top_n)
            ordered = conn.execute(sql, params).fetchall()
        else:
            raise HTTPException(400, "Provide clip_ids or top_n")
    if not ordered:
        raise HTTPException(400, "No clips matched the selection")
    paths = [c["output_path"] for c in ordered if Path(c["output_path"]).is_file()]
    if not paths:
        raise HTTPException(400, "Selected clip files are missing (TTL expired?)")

    work = TMP_WORK / "renders" / f"montage_{uuid.uuid4().hex[:10]}"
    safe_title = "".join(c if c.isalnum() or c in "_-" else "_" for c in body.title)[:60]
    out = EXPORTS / "compilations" / f"{safe_title}_{uuid.uuid4().hex[:6]}.mp4"
    try:
        build_montage(
            work, paths, out, aspect=body.aspect, slide_sec=body.slide_sec,
            countdown=body.countdown, intro_text=body.intro_text,
            outro_text=body.outro_text, voiceover_enabled=body.voiceover_enabled,
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))

    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO compilations(project_id,title,aspect,slide_sec,voiceover_enabled,
                                     output_path,status,created_at)
            VALUES (?,?,?,?,?,?,'created',?)
        """, (body.project_id, body.title, body.aspect, body.slide_sec,
              int(body.voiceover_enabled), str(out), now_iso()))
        cid = cur.lastrowid
        order = 0
        if body.countdown:
            for n in range(len(ordered), 0, -1):
                conn.execute("""
                    INSERT INTO compilation_items(compilation_id,item_type,label,order_index)
                    VALUES (?,'slide',?,?)
                """, (cid, f"#{n}", order))
                order += 1
        for c in ordered:
            conn.execute("""
                INSERT INTO compilation_items(compilation_id,item_type,clip_id,order_index)
                VALUES (?,'clip',?,?)
            """, (cid, c["id"], order))
            order += 1
    sync_workbook()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM compilations WHERE id=?", (cid,)).fetchone()
    return dict(row)


@router.get("/{compilation_id}/file")
def compilation_file(compilation_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT output_path,title FROM compilations WHERE id=?",
                           (compilation_id,)).fetchone()
    if not row or not Path(row["output_path"]).is_file():
        raise HTTPException(404, "Compilation file not found")
    return FileResponse(row["output_path"], media_type="video/mp4",
                        filename=Path(row["output_path"]).name)
