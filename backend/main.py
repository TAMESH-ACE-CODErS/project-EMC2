"""EMC² — Erster Mond Clipping Console · FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .analytics.workbook import create_template, sync_workbook
from .config import FRONTEND, HOST, PORT, TMP_WORK, ensure_dirs
from .db import get_conn, init_db, now_iso
from .routers import (
    analytics, clips, compilations, projects, publishing, research, sources,
    system, watermarks,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    init_db()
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
