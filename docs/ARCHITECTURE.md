# EMC² Architecture

## Folder tree

```text
project-EMC2/
├── start_emc2.bat / start_emc2.ps1 / build_exe.ps1
├── requirements.txt · .env.example · .gitignore · README.md · LICENSE
├── backend/
│   ├── main.py          FastAPI app, lifespan, CORS, static SPA mount
│   ├── config.py        paths, .env, ffmpeg/ffprobe/resvg binary resolution
│   ├── db.py            SQLite WAL schema (18 tables), settings, kill switch
│   ├── models.py        Pydantic request schemas
│   ├── jobs.py          candidate detection + clip export pipeline
│   ├── ingest/          yt-dlp downloader, local registration, ffprobe
│   ├── intelligence/    transcribe, boundaries, genre, quality, duplicate, research
│   ├── media/           ffmpeg_cmds (pure builders), render, audio, captions, watermark, montage
│   ├── publishing/      oauth (DPAPI), youtube, scheduler, metrics
│   ├── analytics/       workbook (5 sheets), feedback, retention (TTL)
│   └── routers/         projects, sources, clips, watermarks, compilations, research, publishing, analytics, system
├── frontend/            React 19 + Vite 6 dark-first studio console
├── analytics/           emc2_tracker.xlsx (generated) + sample_tracker_template.xlsx
├── exports/             clips/, compilations/, bundles/
├── tmp_work/            downloads/, renders/, slides/, logs/, ytdlp_archive.txt
├── presets/             genres.json, watermarks via SQLite, logos/
├── tools/               bootstrapped ffmpeg/ and optional resvg/
├── data/                emc2.db, genre_model.joblib (optional explicit training)
└── tests/               pytest unit tests
```

## Data flow — export a clip

1. `POST /api/sources/url` or `/upload` → `yt-dlp` / local copy → `ffprobe` metadata → `sources` row.
2. `POST /api/sources/{id}/transcribe` → lazy `faster-whisper(base, int8, VAD)` → word JSON cached in `transcripts`.
3. `POST /api/clips/candidates` → pause/sentence grouping → lexicon + optional trained score → strict `allowed_genres`/`min_confidence_pct` gate → `candidates` rows (rejected scores kept unrendered).
4. `POST /api/clips` → optional smart boundary snapping → `.ass` captions (optional) → Pillow watermark PNG (optional, SVG via `resvg`) → FFmpeg single-pass trim + reframing + interval overlay + `loudnorm` → thumbnail → 6-metric quality + perceptual duplicate hash → filename `{genre}({confidence:.1f})({seed}).mp4` → SQLite + Excel sync.

## Design decisions

- **Discriminative local ML only.** Whisper is CTranslate2 int8 (no PyTorch); genre estimation uses a transparent lexicon plus an *optional* explicitly trained TF-IDF + calibrated LinearSVC from user-confirmed labels. Cloud LLM is optional and strictly separated into `[VERIFIED]` and `[CREATIVE]`.
- **Pure FFmpeg command builders** in `media/ffmpeg_cmds.py` take list arguments (no shell quoting/injection) and are unit tested.
- **Localhost-only binding** (`127.0.0.1`), CORS restricted to local Vite/API origins, OAuth tokens encrypted with Windows DPAPI.
- **Kill switch** checked before render and during FFmpeg stderr streaming; also blocks publishing and cleanup.
