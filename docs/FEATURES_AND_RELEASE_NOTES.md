# EMC² Features & Release Notes

**Version: v0.1.0-alpha** *(backend application version remains `1.0.0`)*

This is the release that fixed the three reported error bugs and redesigned the console UI.

---

## Highlights (v0.1.0-alpha)

- **Redesigned console UI** — collapsible 7-section left sidebar, persistent status bar, Recent Errors slide-out drawer, and an API-error toast with expandable raw JSON plus one-click **Copy Error**.
- **Dual logging for API errors** — every failed request is logged twice: `console.error("[EMC2 API ERROR]", { method, url, status, payload, detail })` in the browser, and the same record is kept in an in-memory error ring buffer (max 50 entries) that feeds the Recent Errors badge and drawer.
- **Readable FastAPI 422 formatting** — `422` validation details (arrays of `{loc, msg, type}`) are rendered as readable text instead of `Error: [object Object]`.
- **Structured source-URL failures** — rejected ingests now return `{detail, code, reason, url}` with machine-readable codes and log `[EMC2 INGEST REJECTED]` with timestamp/code/status/project/url/reason.
- **Config-status endpoint** — `GET /api/system/config-status` returns booleans only (never raw API keys/secrets).
- **Research decision contract** — `PATCH /api/research/{suggestion_id}/decision` accepts a JSON body `{"decision": "accepted"|"rejected"|"edited"|"pending"}`; the legacy `?decision=...` query fallback still works.

---

## Bug fixes in this release

### 1. `422 Unprocessable Entity` on `POST /api/research/{id}/decision`

**Root cause:** the frontend sent the decision as a raw string (`api.patch(url, decision)`), so the body was JSON-encoded as a string instead of an object. The backend expected a JSON body model (`DecisionIn`) or a legacy `decision` query parameter.

**Fix:**
- Backend: `DecisionIn` model (`decision: Literal["accepted", "rejected", "edited", "pending"]`) and `set_decision(suggestion_id, body: DecisionIn | None = None, decision: str | None = None)` on `PATCH /api/research/{suggestion_id}/decision`.
- Frontend: `ResearchPanel` `decide()` now sends `api.patch(\`/api/research/${id}/decision\`, { decision })` and handles failures with try/catch plus busy/disabled state on the Accept/Reject buttons.

### 2. `400 Bad Request` on `POST /api/sources/url`

**Root cause:** `add_url` caught every exception and returned a generic 400.

**Fix:** URL validation and yt-dlp error classification (`invalid_url`, `missing_extractor`, `unsupported_stream`, `auth_required`, `bad_payload`, `download_failed`, `probe_failed`) via `IngestError`. Rejections return a structured JSON response:

```json
{ "detail": "...", "code": "invalid_url", "reason": "...", "url": "https://..." }
```

with the HTTP status taken from `IngestError.status_code`. Every rejection is logged with `[EMC2 INGEST REJECTED]`.

### 3. `Error: [object Object]` in `api.js`

**Root cause:** the frontend threw/reported raw response `detail` payloads (FastAPI 422 arrays, objects) without flattening them.

**Fix:** `formatDetail()` flattens FastAPI `detail` shapes (string, 422 error array, nested object) into readable text; `recordFailure()` enriches thrown errors with `status`, `method`, `url`, `payload`, `detail`, and emits both the structured `console.error("[EMC2 API ERROR]", {...})` entry and the UI toast/drawer.

---

## UI redesign

- **Collapsible left sidebar** with 7 sections: `Home`, `Sources`, `Clips`, `Montage`, `Research`, `Publish & Excel`, `Settings`. Collapse toggles the sidebar to icon-only; on screens ≤ 900 px the sidebar becomes an overlay with a backdrop.
- **Persistent status bar** showing the active project, the mode switcher (Manual | Semi-Auto | Auto), kill-switch/FFmpeg indicators, and a **Recent Errors** badge (count) that opens the slide-out error drawer.
- **Recent Errors drawer** — slide-out panel listing the last 50 API errors, expandable raw JSON per entry, per-entry and copy-all actions, and a clear action.
- **API error toast** — appears for failed requests; expandable raw JSON and 1-click **Copy Error**.
- **ErrorBoundary** — a render crash shows a fallback card with the error details instead of a blank page.
- **Home panel** — project creation, mode cards, quick source add (with live URL validation), kill switch / temp-clean actions.
- **Sources view** — source panel, active-source details, and an ingest checklist (add source → confirm rights → transcribe → clip).
- **Settings view** — watermark presets, retention/TTL panel, and a configuration status readout (booleans only).

---

## API error contract (backend)

| Situation | Response |
|---|---|
| Request validation error (`RequestValidationError`) | `422` with `{"detail": [ …validation errors… ], "code": "validation_error", "reason": "..."}` |
| Starlette `HTTPException` | same status with `{"detail": "..."}` |
| Unhandled exception | `500` with `{"detail": "Internal server error — …", "code": "internal_error", "reason": "..."}` |

All backend logs use the `emc2` stdout logger (timestamped) and the `[EMC2 API ERROR]` prefix.

## Config-status endpoint (no secrets)

`GET /api/system/config-status` returns only:

```json
{
  "gemini": true,
  "groq": false,
  "openrouter": true,
  "youtube_oauth": true,
  "cookies_from_browser": false,
  "tts_enabled": false,
  "llm_provider": "auto",
  "whisper_model": "base"
}
```

Raw keys are never returned.

---

## Docs

- [User Manual](USER_MANUAL.md)
- [Architecture](ARCHITECTURE.md) · [API reference](API.md) · [YouTube OAuth](YOUTUBE_OAUTH.md) · [Footprint](FOOTPRINT.md)
