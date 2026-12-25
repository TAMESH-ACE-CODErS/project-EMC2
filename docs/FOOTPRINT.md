# Footprint & Efficiency Notes

Target: **~1.5–2.5 GB max**, no local generative AI video models.

| Item | Size |
|---|---:|
| Python 3.11 `.venv` + FastAPI / uvicorn / pydantic / httpx | ~60 MB |
| `yt-dlp==2026.12.12` + `yt-dlp-ejs` (Node.js runtime reused) | ~6 MB |
| `faster-whisper` + `ctranslate2` + `av` + `onnxruntime` + `tokenizers` | ~115 MB |
| Whisper `base` int8 model (default) | ~145 MB |
| Whisper `small` int8 model (opt-in) | ~460 MB |
| `numpy` + `scipy` + `scikit-learn` | ~75 MB |
| `Pillow` + `imagehash` + `openpyxl` + `google-auth` + `edge-tts` | ~15 MB |
| Static FFmpeg full build (libass, libx264, loudnorm, silencedetect) | ~200 MB unpacked |
| Frontend `node_modules` + `dist` | ~180 MB |
| **Default total** | **~0.9–1.2 GB** |
| **Max with `small` + optional OpenCV + PyInstaller** | **~1.8–2.3 GB** |

## Making the lightweight stack fast and high quality

- **Lazy model load:** Whisper loads once on first transcription and is reused; no model download during export.
- **int8 CTranslate2 + Silero VAD** on CPU: no PyTorch, no GPU requirement.
- **FFmpeg `-preset veryfast`** single-pass render combining trim, reframe, `.ass` captions, interval watermark and `loudnorm`. Two-pass `loudnorm` only where accuracy matters.
- **Caching:** transcripts, ffprobe metadata, word JSON and perceptual hashes in SQLite — no repeated analysis.
- **Pure command builders** allow unit tests and predictable, reproducible renders.
- **Guarded cloud enhancement:** free LLM optional for research/copy; zero cost/latency when no key is set.
- **Portfolio strengths:** clean architecture diagram, footprint comparison, 49 REST endpoints, deterministic single-source pipeline, explicit rights & safety guardrails, 5-sheet Excel analytics and pytest suite.
