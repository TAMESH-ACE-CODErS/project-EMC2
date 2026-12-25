"""yt-dlp URL/stream ingest + local file registration and ffprobe metadata."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from ..config import TMP_WORK
from ..db import get_conn, now_iso
from ..media.render import probe

DOWNLOAD_DIR = TMP_WORK / "downloads"
ARCHIVE_FILE = TMP_WORK / "ytdlp_archive.txt"


def probe_source(source_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row:
        raise ValueError(f"Source {source_id} not found")
    path = row["file_path"]
    if not path or not Path(path).is_file():
        raise ValueError("Source media file not found locally")
    info = probe(path)
    fmt = info.get("format", {})
    duration = float(fmt.get("duration") or 0)
    vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    fps_raw = str(vs.get("r_frame_rate") or "0/1")
    try:
        a, b = fps_raw.split("/")
        fps = float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    with get_conn() as conn:
        conn.execute(
            "UPDATE sources SET duration_sec=?, width=?, height=?, fps=? WHERE id=?",
            (duration, int(vs.get("width") or 0), int(vs.get("height") or 0), fps, source_id),
        )
    return {"duration_sec": duration, "width": int(vs.get("width") or 0),
            "height": int(vs.get("height") or 0), "fps": round(fps, 2),
            "codec": vs.get("codec_name"), "format": fmt.get("format_name")}


def register_local_file(project_id: int, file_path: str | Path, original_name: str | None = None) -> dict:
    src = Path(file_path)
    if not src.is_file():
        raise ValueError(f"File not found: {src}")
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in (original_name or src.name))
    dest = DOWNLOAD_DIR / f"{src.stem}_{src.suffix.lstrip('.')}_{safe}" if src.parent != DOWNLOAD_DIR else src
    if dest != src:
        shutil.copy2(src, dest)
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO sources(project_id,kind,source_name,source_id,url,file_path,created_at)
               VALUES (?,'local',?,?,?,?,?)""",
            (project_id, original_name or src.name, None, None, str(dest), now_iso()),
        )
        sid = cur.lastrowid
    meta = probe_source(sid)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
    return {**dict(row), "probe": meta}


def download_url(project_id: int, url: str, cookies_from_browser: str | None = None) -> dict:
    import yt_dlp

    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    opts = {
        "outtmpl": str(DOWNLOAD_DIR / "%(id)s.%(ext)s"),
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/best",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "download_archive": str(ARCHIVE_FILE),
        "overwrites": False,
        "socket_timeout": 20,
        "retries": 2,
        "noupdate": True,
    }
    browser = cookies_from_browser or os.getenv("EMC2_COOKIES_FROM_BROWSER", "").strip()
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if info is None:
            raise RuntimeError("yt-dlp could not extract this URL")
        if info.get("_type") == "playlist":
            entries = [e for e in info.get("entries", []) if e]
            if not entries:
                raise RuntimeError("Playlist had no entries")
            info = entries[0]
        filepath = ydl.prepare_filename(info)
        if not Path(filepath).is_file():
            candidates = sorted(DOWNLOAD_DIR.glob(f"{info.get('id','*')}.*"),
                                key=lambda p: p.stat().st_mtime, reverse=True)
            if not candidates:
                raise RuntimeError("Download finished but media file was not found")
            filepath = str(candidates[0])
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO sources(project_id,kind,source_name,source_id,url,file_path,created_at)
               VALUES (?,'url',?,?,?,?,?)""",
            (project_id, info.get("title") or url[:120], str(info.get("id") or ""),
             url, str(filepath), now_iso()),
        )
        sid = cur.lastrowid
    meta = probe_source(sid)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
    return {**dict(row), "probe": meta, "uploader": info.get("uploader"), "channel": info.get("channel")}
