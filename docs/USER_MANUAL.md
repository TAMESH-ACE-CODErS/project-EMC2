# EMC² User Manual

Emoji-guided tour of the Erster Mond Clipping Console. All controls work locally; nothing leaves your machine unless you explicitly connect a cloud LLM or YouTube OAuth.

---

## 🚀 Getting started

1. **Double-click** `start_emc2.bat` (or run `powershell -ExecutionPolicy Bypass -File start_emc2.ps1`).
2. First run creates `.venv`, installs Python deps, bootstraps the static FFmpeg build (~208 MB), and installs frontend deps.
3. Browser opens the console at `http://localhost:5173` (API at `http://127.0.0.1:8000/docs`).

Manual alternative: `py -3.11 -m venv .venv`, install `requirements.txt`, then run uvicorn and `npm run dev`.

---

## 🧭 The seven sections (left sidebar)

| Section | What it does |
|---|---|
| 🏠 **Home** | Project switcher/creation, operating modes (Manual / Semi-Auto / Auto), quick source add (URL or file), kill switch, temp cleanup. |
| 📁 **Sources** | Add YouTube/stream URLs or local files, confirm clipping rights, transcribe to word-level timestamps, pick a source. |
| ✂️ **Clips** | Transcript workspace, candidate detection, clip export with dual scoring, review deck (status / genre edit / queue). |
| 🎬 **Montage** | Countdown slideshow builder: pick clips, aspect, slide duration, intro/outro, optional TTS voiceover. |
| 🔬 **Research** | Generate suggestions: `[VERIFIED]` transcript facts vs `[CREATIVE]` ideas; accept / reject / edit / pending per suggestion (`PATCH /api/research/{id}/decision`). |
| 📤 **Publish & Excel** | Publishing controls (guardrails, OAuth, queue, run) and the 5-sheet Excel dashboard. |
| ⚙️ **Settings** | Watermark presets, retention/TTL auto-delete (dry-run first), configuration status. |

The sidebar can be collapsed (icon-only) via the ⏮ button.

---

## 🏁 A typical workflow

1. 🏠 **Home** → create a project (or pick the default one).
2. 📁 **Sources** → paste a URL (live validation runs first) or drop a local file → wait for the ingest (yt-dlp) → transcribe.
3. ✂️ **Clips** → run candidate detection, export a clip (filename contract `{genre}({confidence})({seed}).mp4`).
4. 🔬 **Research** → generate suggestions from the transcript; mark each as accepted / rejected.
5. 📤 **Publish & Excel** → queue approved clips, run the publisher, inspect the Excel tracker.

---

## 🎛 Modes

Switch anytime in the status bar or Home → Operating Mode. Switching mode never deletes clips.

| Mode | Behavior |
|---|---|
| 🖐 **Manual** | AI scoring off; you choose every moment, genre and export setting. |
| 🅰️ **Semi-Auto** *(default)* | AI proposes moments/genres/scores; you approve or edit each field. |
| ⚡ **Auto** | Pipeline runs within guardrails (targets, approval threshold, PAUSE ALL). |

---

## 🧯 Troubleshooting

- **“Error: [object Object]”** — open the API error toast (top right) and choose **Show raw JSON**; it contains the full request record. Also available in the Recent Errors drawer (status bar badge).
- **Ingest rejected with a code** — the toast/drawer shows the backend's `detail`/`reason`; the console log contains `[EMC2 INGEST REJECTED]` with `code`, `status`, `project`, `url`, `reason`.
- **422 on a form** — check required fields; the toast shows the flattened validation errors.
- **“Backend unavailable”** — is the FastAPI process running? Start it via `start_emc2.ps1`.
- **PAUSE ALL** — red status pill; blocks rendering, publishing and cleanup. Release from the status bar or Home.
- **Missing FFmpeg / ffprobe** — the status bar shows `FFMPEG MISSING`; re-run the launcher to bootstrap.

---

## 🔒 Safety notes

- API keys and OAuth tokens are never sent to the UI except as boolean readiness flags (`GET /api/system/config-status`).
- Raw API error JSON can be copied via **Copy Error** (toast) or **Copy Error** / **Copy all** (drawer).
- Kill switch blocks automation, publishing and temp cleanup immediately.
