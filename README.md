# EMC² — Erster Mond Clipping Console

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-local%20API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React + Vite](https://img.shields.io/badge/React%20%2B%20Vite-console-61DAFB?logo=vite&logoColor=white)](https://vite.dev/)
[![Footprint ~1.2 GB](https://img.shields.io/badge/Disk%20footprint-~1.2%20GB-C9A227)](#footprint)
[![License MIT](https://img.shields.io/badge/License-MIT-grey)](LICENSE)

> **Lightweight, locally hosted clipping, montage, countdown slideshow and automated publishing console.**
> Zero local generative AI video models. Zero PyTorch. Zero diffusers. Quality-first FFmpeg pipelines.
> Brand: [Erster Mond](https://erster-mond.vercel.app/)

---

## What EMC² does

Import a **YouTube URL, supported stream URL, or local video file** → transcribe with word-level timestamps → select a sentence or timestamp → export a cleanly reframed clip with optional captions, optional interval watermark, and `-14 LUFS` audio. Organize clips into **Manual / Semi-Auto / Auto** projects with strict genre thresholds, dual scoring, duplicate detection, 5-sheet Excel tracking, countdown slideshow compilations, guarded YouTube OAuth publishing, and custom TTL auto-delete.

**Filename contract:** `{genre}({confidence})({seed}).mp4` — e.g. `funny(72.3)(a1b2c3d4e5f6).mp4`. The matching `.jpg` thumbnail and `.ass` caption file share the same unique `seed`.

---

## Architecture

```mermaid
flowchart LR
  B[Browser · React/Vite\nDark studio console] -->|/api| F[FastAPI\n127.0.0.1:8000]
  F --> DB[(SQLite WAL\ndata/emc2.db)]
  F --> X[(5-sheet Excel\nanalytics/emc2_tracker.xlsx)]
  F --> Y[yt-dlp 2026.12.12\nURL / stream ingest]
  F --> W[faster-whisper int8\nCTranslate2 + Silero VAD]
  F --> FF[FFmpeg / ffprobe\nlibass · loudnorm · libx264]
  F --> P[Pillow\nslides · watermark PNG · dHash]
  F -. optional key .-> L[Free cloud LLM\nGemini / Groq / OpenRouter]
  F -. OAuth .-> YT[YouTube Data API v3\nvideos.insert + videos.list]
```

---

## Footprint

| Component | Default | Notes |
|---|---:|---|
| Python venv + FastAPI / yt-dlp / openpyxl / Pillow / sklearn | ~250 MB | no PyTorch, no diffusers |
| faster-whisper `base` int8 model + CTranslate2 / PyAV / ONNX VAD | ~260 MB | `small` int8 opt-in (+460 MB) |
| Static FFmpeg full build (`libass`, `loudnorm`, `silencedetect`) | ~200 MB unpacked | bootstrapped to `tools/ffmpeg` |
| Frontend `node_modules` + built `dist` | ~180 MB | React 19 + Vite 6 |
| **Typical total** | **~0.9–1.2 GB** | **~1.8–2.3 GB with `small` + OpenCV + PyInstaller** |
| Heavy integrated AI-video suites (E2MC-style) | ~50 GB | local generative video checkpoints & repos |

---

## Quick Start (Windows, one click)

1. Install **Python 3.11+** and **Node.js 18+** if not present.
2. Double-click **`start_emc2.bat`** (or run `powershell -ExecutionPolicy Bypass -File start_emc2.ps1`).
3. First run automatically creates `.venv`, installs `requirements.txt` + npm deps, and downloads the static FFmpeg build (~208 MB) into `tools/ffmpeg/`.
4. Browser opens `http://localhost:5173` (API at `http://127.0.0.1:8000/docs`).

Optional build: `powershell -ExecutionPolicy Bypass -File build_exe.ps1` packages a lightweight PyInstaller `--onedir` launcher (models & FFmpeg are still bootstrapped on first run).

### Manual setup

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend; npm install; cd ..
copy .env.example .env
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
# second terminal:
cd frontend; npm run dev
```

---

## Operating modes (interchangeable anytime per project)

| Capability | Manual | Semi-Auto *(default)* | Auto |
|---|---|---|---|
| AI usage | **Completely disabled** | Per-field ownership (`field_ownership_json`) | Full pipeline under guardrails |
| Source & timestamps | User | AI proposes moments, user approves | AI detects under limits & genre gate |
| Genre & confidence | User / filename input | AI estimates, user confirms | Strict `allowed_genres` + `min_confidence_pct` |
| Captions / titles | User checkboxes | AI proposes, user edits | Auto-generated, logged in Excel |
| Watermark | Strictly optional, user chooses | Placement suggestion, user approves | Preset-driven, never forced |
| Publishing | Manual export | Requires explicit approval | Time windows, caps, rights check, kill switch |

**Automatic never means unrestricted:** `daily/weekly/monthly targets`, `max_clips_per_day`, `publishing_time_windows`, `api_spend_cap_usd`, `rights_confirmed`, `approval_threshold_pct`, duplicate-content check, failed-upload retry cap, and global **PAUSE ALL** kill switch.

---

## Dual-scoring (never conflated)

| Measure | What it means |
|---|---|
| **Genre confidence** (0–100%) | Estimated likelihood the moment belongs to `funny`, `horror`, `scary`, `whimsical`, `educational`, `motivational`, `emotional`, `interesting`, `dramatic`, `informative`, `gaming`, `podcast`, `reaction`, `storytelling`, `music`, `devotion`, `comedy` or a custom label |
| **Overall clip quality** (0–100) | Weighted composite of **Audio** (clarity, clipping, LUFS), **Visual** (resolution, framing), **Boundary** (natural start/end), **Context** (standalone coherence) and **Duplicate** (similarity to prior clips) |

Rejected candidates are recorded in SQLite (`candidates` table) **without rendering**, so thresholds can be studied later.

---

## Configuration (`.env`)

Copy `.env.example` → `.env`. All keys optional for Manual mode.

- `EMC2_WHISPER_MODEL=base` (`small` optional), `EMC2_WHISPER_COMPUTE=int8`, `EMC2_WHISPER_DEVICE=cpu`
- `GEMINI_API_KEY` / `OPENROUTER_API_KEY` / `GROQ_API_KEY` + `EMC2_LLM_PROVIDER` — optional free cloud LLM for **Research & Content Suggestions**. Every fact is explicitly labelled `[VERIFIED]` (transcript only) vs `[CREATIVE]` (suggestion); the app never invents speaker or event context.
- `EMC2_TTS_ENABLED` + optional `edge-tts` slide voiceover in compilations.
- `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REDIRECT_URI` — see [YouTube OAuth setup](docs/YOUTUBE_OAUTH.md).
- `EMC2_KILL_SWITCH=1` blocks all automation and publishing.

---

## Excel tracker (5 sheets)

`analytics/emc2_tracker.xlsx` is maintained via `openpyxl` and available from the **Analytics** tab:

1. **Clips** — ID, seed, filename, source name/ID/URL, timestamps, predicted vs confirmed category, confidence, 6 quality scores, settings, model version, status.
2. **Publishing** — platform, schedule, status, retries, remote URL.
3. **Performance & Dashboard** — views, likes, comments, shares, watch time, avg duration, retention, subscriber delta, summary formulas. Missing API metrics are explicitly `N/A`, never guessed.
4. **AI Suggestions** — titles, captions, hashtags, voiceover, `[VERIFIED]`/`[CREATIVE]`, user decision.
5. **Automation History** — execution ID, start/end, source, mode, clips created, skipped by threshold, failures.

Structured performance stats feed future Semi-Auto/Auto recommendations. **No automatic model retraining from Excel** — training a genre estimator is a separate explicit action from user-confirmed labels in SQLite.

---

## Documentation

- [Features & release notes](docs/FEATURES_AND_RELEASE_NOTES.md)
- [User manual](docs/USER_MANUAL.md)
- [Architecture & folder tree](docs/ARCHITECTURE.md)
- [API reference](docs/API.md)
- [YouTube OAuth & quota notes](docs/YOUTUBE_OAUTH.md)
- [Footprint & efficiency notes](docs/FOOTPRINT.md)

## License & credits

MIT. Uses `yt-dlp`, `faster-whisper` (CTranslate2), FFmpeg (GPL static build from yt-dlp/FFmpeg-Builds — check redistribution terms), Pillow, `openpyxl`, `imagehash`, `scikit-learn`, `edge-tts`, React and Vite. Always confirm you have rights to clip a source; watermarks are optional and never forced.
