"""yt-dlp URL/stream ingest + local file registration and ffprobe metadata."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from ..config import TMP_WORK, ffmpeg_bin
from ..db import get_conn, now_iso
from ..media.render import probe

log = logging.getLogger("emc2.ingest")

DOWNLOAD_DIR = TMP_WORK / "downloads"
ARCHIVE_FILE = TMP_WORK / "ytdlp_archive.txt"

ALLOWED_COOKIE_BROWSERS = {
    "chrome", "firefox", "edge", "brave", "chromium", "opera", "vivaldi", "safari",
}
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

_INFLIGHT_URLS: set[str] = set()


def _is_downloading(url: str) -> bool:
    return url in _INFLIGHT_URLS


def _claim_url(url: str) -> bool:
    if url in _INFLIGHT_URLS:
        return False
    _INFLIGHT_URLS.add(url)
    return True


def _release_url(url: str) -> None:
    _INFLIGHT_URLS.discard(url)


def _cleanup_dir(path: Path) -> None:
    try:
        shutil.rmtree(path, ignore_errors=False)
    except FileNotFoundError:
        return
    except (PermissionError, OSError):
        # Best-effort: leave no crash on Windows file-lock races.
        try:
            shutil.rmtree(path, ignore_errors=True)
        except Exception:
            return


def _move_with_retry(src: Path, dst: Path, attempts: int = 10, delay: float = 0.5) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    last_exc: Exception | None = None
    for i in range(max(1, attempts)):
        try:
            os.replace(str(src), str(dst))
            return dst
        except (PermissionError, OSError) as exc:
            last_exc = exc
            if i < attempts - 1:
                time.sleep(delay * (i + 1))
    if last_exc:
        raise last_exc
    return dst


class IngestError(Exception):
    """Structured ingest rejection: a stable code, human reason, and HTTP status."""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


_YT_KEEP_PARAMS = {"v", "t", "start", "list", "index"}


def normalize_media_url(url: str) -> str:
    """Normalize common YouTube share URLs to a canonical watch URL.

    Leaves non-YouTube URLs unchanged. Drops tracking params like `si`.
    """
    clean = (url or "").strip()
    try:
        parsed = urlparse(clean)
    except ValueError:
        return clean
    host = (parsed.hostname or "").lower()
    if host not in {"youtu.be", "www.youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        return clean

    qs = parse_qs(parsed.query, keep_blank_values=False)
    keep = {k: v[-1] for k, v in qs.items() if k in _YT_KEEP_PARAMS and v}

    video_id = ""
    path = parsed.path or ""
    if host in {"youtu.be", "www.youtu.be"}:
        video_id = path.lstrip("/").split("/")[0]
    elif path == "/watch":
        video_id = (qs.get("v") or [""])[-1]
    elif path.startswith("/shorts/") or path.startswith("/live/") or path.startswith("/embed/"):
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2:
            video_id = parts[1]

    if not video_id:
        # Unknown YouTube shape: keep URL but strip tracking noise.
        if keep != {k: v[-1] for k, v in qs.items() if v}:
            return urlunparse(parsed._replace(query=urlencode(keep)))
        return clean

    keep["v"] = video_id
    query = urlencode({k: keep[k] for k in ("v", "list", "index", "t", "start") if k in keep})
    return urlunparse(("https", "www.youtube.com", "/watch", "", query, ""))


def validate_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        raise IngestError("invalid_url", "URL is empty — paste a full https:// link.")
    if len(clean) > 4096:
        raise IngestError("invalid_url", "URL is too long (max 4096 characters).")
    if any(ch.isspace() for ch in clean):
        raise IngestError("invalid_url", "URL contains whitespace — remove spaces and try again.")
    try:
        parsed = urlparse(clean)
    except ValueError as exc:
        raise IngestError("invalid_url", f"URL could not be parsed: {exc}") from exc
    if parsed.scheme.lower() not in ("http", "https"):
        raise IngestError("invalid_url", "URL must start with http:// or https://.")
    host = (parsed.hostname or "").lower()
    if not host or ("." not in host and host != "localhost"):
        raise IngestError("invalid_url", "URL is missing a valid host name (example: https://youtube.com/watch?v=...).")
    return clean


def _clean_exc_text(exc: Exception | str, limit: int = 800) -> str:
    raw = exc if isinstance(exc, str) else str(exc)
    text = _ANSI_RE.sub("", raw).strip()
    text = re.sub(r"^ERROR:\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    return text[:limit]


class _YdlLogCollector:
    """Collect yt-dlp messages so failures can surface the real cause.

    Warnings/errors are mirrored to the emc2.ingest logger so the backend
    terminal sees the real yt-dlp lines, not just the final HTTP error.
    """

    def __init__(self) -> None:
        self.important: list[str] = []  # warnings + errors
        self.recent: list[str] = []     # every debug line, small ring

    @staticmethod
    def _clean(msg: str) -> str:
        return _ANSI_RE.sub("", str(msg)).strip()

    def _add(self, target: list[str], msg: str, limit: int = 30) -> None:
        clean = self._clean(msg)
        if clean:
            target.append(clean[-500:])
            del target[:-limit]

    def debug(self, msg: str) -> None:
        self._add(self.recent, msg, limit=20)

    def warning(self, msg: str) -> None:
        clean = self._clean(msg)
        if clean:
            self.important.append(f"WARNING: {clean}"[-500:])
            log.warning("[yt-dlp] %s", clean)

    def error(self, msg: str) -> None:
        clean = self._clean(msg)
        if clean:
            self.important.append(f"ERROR: {clean}"[-500:])
            log.error("[yt-dlp] %s", clean)

    def text(self) -> str:
        msgs = self.important[-6:] or self.recent[-6:]
        return " | ".join(msgs)[-1200:]


def _is_ffmpeg_merge_error(exc: Exception) -> bool:
    """True when the exception text says merging was requested but ffmpeg is missing."""
    text = _clean_exc_text(exc).lower()
    return any(k in text for k in (
        "merging of multiple formats but ffmpeg is not installed",
        "ffmpeg is not installed",
        "ffmpeg not found",
    ))


def _resolve_ffmpeg_location() -> str | None:
    """Resolve the ffmpeg binary path for yt-dlp post-processing.

    yt-dlp accepts the path to the binary or to its containing directory.
    Returns None when ffmpeg cannot be found.
    """
    exe = ffmpeg_bin()
    if not exe or not Path(exe).is_file():
        return None
    return str(exe)


def classify_ytdlp_error(exc: Exception) -> IngestError:
    """Map yt-dlp exceptions to a clear, user-facing reason code."""
    raw = _clean_exc_text(exc)
    low = raw.lower()
    if _is_ffmpeg_merge_error(exc):
        return IngestError(
            "ffmpeg_missing",
            f"FFmpeg is required to merge this video. Install FFmpeg "
            f"(start_emc2.ps1 bootstraps it into tools/ffmpeg) or use a single-file URL. ({raw})",
        )
    if any(k in low for k in (
        "unsupported url", "no suitable extractor", "is not a valid url",
        "no extractor", "unable to extract", "unsupported site",
    )):
        return IngestError(
            "missing_extractor",
            f"No yt-dlp extractor supports this URL. Check the link or paste a direct video/stream URL. ({raw})",
        )
    if any(k in low for k in (
        "requested format is not available", "no video formats found", "no formats found",
        "unsupported format", "format is not available", "no downloadable",
    )):
        return IngestError(
            "unsupported_stream",
            f"Unsupported stream — yt-dlp found no downloadable video/audio format for this URL. ({raw})",
        )
    if any(k in low for k in (
        "sign in to confirm", "login required", "private video", "members-only", "members only",
        "cookies", "age-restricted", "age restricted", "confirm you're not a bot", "confirm you’re not a bot",
    )):
        return IngestError(
            "auth_required",
            f"Source requires sign-in or cookies. Set EMC2_COOKIES_FROM_BROWSER or use a public URL. ({raw})",
        )
    if isinstance(exc, ValueError):
        return IngestError("bad_payload", f"Invalid ingest payload: {raw}")
    return IngestError("download_failed", f"yt-dlp download failed: {raw}")


def classify_ingest_exception(exc: Exception) -> IngestError:
    if isinstance(exc, IngestError):
        return exc
    return classify_ytdlp_error(exc)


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

    clean_url = normalize_media_url(validate_url(url))
    browser = (cookies_from_browser or os.getenv("EMC2_COOKIES_FROM_BROWSER", "") or "").strip().lower() or None
    if browser and browser not in ALLOWED_COOKIE_BROWSERS:
        raise IngestError(
            "bad_payload",
            f"Unsupported cookies_from_browser '{browser}'. Use one of: {', '.join(sorted(ALLOWED_COOKIE_BROWSERS))}.",
        )

    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    temp_dir = DOWNLOAD_DIR / f"download_{uuid.uuid4().hex[:12]}"
    if not _claim_url(clean_url):
        raise IngestError("already_downloading", "This URL is already downloading. Wait for it to finish.", status_code=409)
    temp_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_location = _resolve_ffmpeg_location()
    ydl_log = _YdlLogCollector()
    opts = {
        "outtmpl": str(temp_dir / "%(id)s.%(ext)s"),
        # Fast, clip-friendly format: prefer <=1080p mp4 + m4a, then fall back.
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        # Raise real DownloadError/ExtractorError instead of returning None.
        "ignoreerrors": False,
        "extract_flat": False,
        "quiet": True,
        "no_warnings": False,
        "download_archive": str(ARCHIVE_FILE),
        "overwrites": True,
        "nopart": False,
        "concurrent_fragment_downloads": 1,
        "socket_timeout": 30,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_retries": 3,
        "file_access_retries": 10,
        "noupdate": True,
        "logger": ydl_log,
    }
    if ffmpeg_location:
        # yt-dlp post-processors (FFmpegMergerPP) need the explicit binary path,
        # otherwise they look for ffmpeg on PATH and fail on machines where the
        # bundled FFmpeg build is only installed under tools/ffmpeg.
        opts["ffmpeg_location"] = ffmpeg_location
    node_exe = shutil.which("node")
    if node_exe:
        # Node runtime helps YouTube JS challenge / signature extraction (yt-dlp EJS).
        opts["js_runtimes"] = {"node": {"path": node_exe}}
    if browser:
        opts["cookiesfrombrowser"] = (browser,)

    def _extract_with(ex_opts: dict) -> tuple[dict, str]:
        with yt_dlp.YoutubeDL(ex_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            if info is None:
                tail = ydl_log.text()
                detail = f"yt-dlp could not extract media info for {clean_url}."
                if tail:
                    detail += f" yt-dlp: {tail}"
                else:
                    detail += (" No exception was raised; extractor returned no data."
                               " Common causes: JS-challenge/signature failure (install Node.js),"
                               " no formats available for this video, or an outdated yt-dlp"
                               " (update it in .venv).")
                log.error("[EMC2 INGEST] %s", detail)
                raise IngestError("extract_empty", detail)
            if info.get("_type") == "playlist":
                entries = [e for e in info.get("entries", []) if e]
                if not entries:
                    raise IngestError("unsupported_stream", "The playlist had no downloadable entries.")
                info = entries[0]
            filepath = ydl.prepare_filename(info)
            if not Path(filepath).is_file():
                candidates = sorted(
                    list(temp_dir.glob(f"{info.get('id', '*')}.*")) + list(DOWNLOAD_DIR.glob(f"{info.get('id', '*')}.*")),
                    key=lambda p: p.stat().st_mtime, reverse=True,
                )
                if not candidates:
                    raise IngestError("download_failed", "Download finished but the media file was not found.")
                filepath = str(candidates[0])
            return info, str(filepath)

    try:
        try:
            info, filepath = _extract_with(opts)
        except IngestError as exc:
            if exc.code != "extract_empty":
                raise
            # Empty extraction (no exception): some videos fail format negotiation
            # but a plain pre-merged single file still works. Retry once, keep the
            # first real cause if this also fails.
            log.warning("[EMC2 INGEST] empty extraction for %s; retrying once with plain format", clean_url)
            ydl_log.important.clear()
            simple_opts = {k: v for k, v in opts.items() if k != "merge_output_format"}
            simple_opts["format"] = "b[height<=1080]/b/best"
            try:
                info, filepath = _extract_with(simple_opts)
            except Exception:
                raise exc
        except Exception as exc:
            log.error("[EMC2 INGEST] yt-dlp extract failed for %s (node=%s ffmpeg=%s)",
                      clean_url, node_exe or "missing", ffmpeg_location or "missing", exc_info=True)
            if _is_ffmpeg_merge_error(exc):
                # Graceful fallback: retry without any merge-required format so a
                # pre-merged single-file stream can still be used when ffmpeg is absent.
                log.warning(
                    "[EMC2 INGEST] ffmpeg merge unavailable (%s); retrying with no-merge format",
                    _clean_exc_text(exc),
                )
                fallback_opts = {k: v for k, v in opts.items()
                                  if k not in ("merge_output_format", "ffmpeg_location")}
                fallback_opts["format"] = "b[height<=1080][ext=mp4]/best[height<=1080]/best"
                try:
                    info, filepath = _extract_with(fallback_opts)
                except IngestError:
                    raise
                except Exception as exc2:
                    log.error("[EMC2 INGEST] yt-dlp fallback failed for %s", clean_url, exc_info=True)
                    raise classify_ingest_exception(exc2) from exc2
            else:
                raise classify_ingest_exception(exc) from exc

        # Promote the finished file out of the per-request temp dir so no .part/-Frag*
        # cleanup races with other downloads, then retry move for transient WinError 32.
        final_path = DOWNLOAD_DIR / Path(filepath).name
        if Path(filepath).resolve() != final_path.resolve():
            final_path = _move_with_retry(Path(filepath), final_path)
            filepath = str(final_path)

        try:
            with get_conn() as conn:
                cur = conn.execute(
                    """INSERT INTO sources(project_id,kind,source_name,source_id,url,file_path,created_at)
                       VALUES (?,'url',?,?,?,?,?)""",
                    (project_id, info.get("title") or clean_url[:120], str(info.get("id") or ""),
                     clean_url, str(filepath), now_iso()),
                )
                sid = cur.lastrowid
            meta = probe_source(sid)
            with get_conn() as conn:
                row = conn.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
        except Exception as exc:
            err = classify_ingest_exception(exc)
            if err.code == "download_failed":
                err = IngestError("probe_failed", f"Downloaded media could not be probed: {_clean_exc_text(exc)}")
            raise err from exc
        return {**dict(row), "probe": meta, "uploader": info.get("uploader"), "channel": info.get("channel")}
    finally:
        _release_url(clean_url)
        _cleanup_dir(temp_dir)
