"""EMC² — Erster Mond Clipping Console · FastAPI application entry point."""

from __future__ import annotations

import json
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .analytics.workbook import create_template, sync_workbook
from .config import FRONTEND, HOST, PORT, TMP_WORK, ensure_dirs, ffmpeg_bin, ffprobe_bin
from .db import get_conn, init_db, now_iso
from .routers import (
    analytics, clips, compilations, projects, publishing, research, sources,
    system, watermarks,
)

# Structured backend logs always go to the CMD/PowerShell console (stdout).
log = logging.getLogger("emc2")
if not log.handlers:
    _console = logging.StreamHandler(sys.stdout)
    _console.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S"
    ))
    log.addHandler(_console)
    log.setLevel(logging.INFO)
    log.propagate = False


def format_validation_errors(errors: list[dict]) -> str:
    parts = []
    for err in errors or []:
        loc = ".".join(str(x) for x in err.get("loc", [])) or "request"
        parts.append(f"{loc}: {err.get('msg', 'invalid value')}")
    return "; ".join(parts) or "Validation failed"


async def _safe_request_body(request: Request, limit: int = 2000) -> str:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return ""
    try:
        raw = await request.body()
    except Exception:
        return "<unreadable>"
    if not raw:
        return ""
    text = raw.decode("utf-8", errors="replace").replace("\r", " ").replace("\n", " ")
    return text[:limit] + ("…" if len(text) > limit else "")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    init_db()
    log.info(
        "FFmpeg resolved: %s | ffprobe resolved: %s",
        ffmpeg_bin() or "NOT FOUND", ffprobe_bin() or "NOT FOUND",
    )
    with get_conn() as conn:
        if conn.execute("SELECT COUNT(*) n FROM projects").fetchone()["n"] == 0:
            conn.execute("""
                INSERT INTO projects(name,description,mode,field_ownership_json,
                                     allowed_genres_json,min_confidence_pct,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?)
            """, (
                "Erster Mond — Shorts",
                "Default local clipping project. Switch Manual / Semi-Auto / Auto anytime.",
                "semi_auto",
                '{"moment_detection":"ai","genre_classification":"ai","captions":"ai",'
                '"watermark_placement":"user","publish_approval":"user"}',
                "[]", 50.0, now_iso(), now_iso(),
            ))
    create_template()
    # Keep tracker in sync with SQLite on every launch
    try:
        sync_workbook()
    except Exception:
        pass
    yield


app = FastAPI(
    title="EMC² — Erster Mond Clipping Console",
    description="Lightweight local clipping, montage, countdown slideshow & publishing console.",
    version="1.0.0",
    lifespan=lifespan,
)

@app.exception_handler(RequestValidationError)
async def on_validation_error(request: Request, exc: RequestValidationError):
    body = await _safe_request_body(request)
    errors = jsonable_encoder(exc.errors())
    reason = format_validation_errors(exc.errors())
    log.warning(
        "[EMC2 API ERROR] %s %s -> 422 | body=%s | detail=%s",
        request.method, request.url.path, body or "<empty>",
        json.dumps(errors, ensure_ascii=False, default=str),
    )
    return JSONResponse(
        status_code=422,
        content={"detail": errors, "code": "validation_error", "reason": reason},
    )


@app.exception_handler(StarletteHTTPException)
async def on_http_error(request: Request, exc: StarletteHTTPException):
    body = await _safe_request_body(request)
    detail = exc.detail
    reason = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False, default=str)
    log.warning(
        "[EMC2 API ERROR] %s %s -> %s | body=%s | detail=%s",
        request.method, request.url.path, exc.status_code, body or "<empty>", reason,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def on_unhandled_error(request: Request, exc: Exception):
    body = await _safe_request_body(request)
    reason = f"{type(exc).__name__}: {exc}"
    log.error(
        "[EMC2 API ERROR] %s %s -> 500 | body=%s | detail=%s",
        request.method, request.url.path, body or "<empty>", reason, exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"Internal server error — {reason}",
            "code": "internal_error",
            "reason": reason,
        },
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=[f"http://localhost:5173", f"http://127.0.0.1:5173",
                   f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (system, projects, sources, clips, watermarks, compilations,
          research, publishing, analytics):
    app.include_router(r.router)


@app.get("/media/{name}")
def serve_render_asset(name: str):
    safe = Path(name).name
    path = TMP_WORK / "renders" / safe
    if not path.is_file():
        from fastapi import HTTPException

        raise HTTPException(404, "Asset not found")
    return FileResponse(path)


# Serve built Vite frontend in standalone / static mode
DIST = FRONTEND / "dist"
if DIST.is_dir():
    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(DIST / "assets")), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        candidate = DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(DIST / "index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=HOST, port=PORT, reload=False)
