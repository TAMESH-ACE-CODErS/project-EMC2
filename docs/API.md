# EMC² API Reference

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

## System
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Python, ffmpeg/ffprobe, whisper info, kill switch, `tmp_work/` usage |
| POST | `/api/system/kill-switch` | `{active: bool}` — global PAUSE ALL |
| GET | `/api/system/temp` | temp usage |
| POST | `/api/system/clean-temp?dry_run=true&max_age_hours=0` | preview or clean `tmp_work/` |

## Projects
| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/api/projects` | list / create project (`name`, `mode`, `allowed_genres`, `min_confidence_pct`, `field_ownership`) |
| GET / PATCH | `/api/projects/{id}` | detail (with `guardrails` + `retention`) / switch mode anytime |
| PATCH | `/api/projects/{id}/guardrails` | targets, windows, caps, rights, approval threshold, retries |
| PUT / GET | `/api/projects/{id}/retention` | set TTL (`years/months/days/hours/minutes/seconds`) |
| GET | `/api/projects/{id}/retention/preview` | dry-run file list + MB |
| POST | `/api/projects/{id}/retention/run` | delete expired files, preserve SQLite & Excel |

## Sources
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/sources` | list sources |
| POST | `/api/sources/url` | form: `project_id`, `url`, optional `cookies_from_browser` |
| POST | `/api/sources/upload` | multipart: `project_id`, `file` |
| GET | `/api/sources/{id}/media` | stream source media for the browser player |
| GET | `/api/sources/{id}/probe` | ffprobe metadata |
| POST / GET | `/api/sources/{id}/transcribe` / `/transcript` | word-level timestamps |
| PATCH | `/api/sources/{id}/rights` | `{rights_confirmed: bool}` |

## Clips & candidates
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/clips/genres` | default + custom genres |
| GET / POST | `/api/clips/candidates` | list / run detection with strict genre gate |
| GET / POST | `/api/clips` | list / export clip (`ClipExportRequest`) |
| GET / PATCH / DELETE | `/api/clips/{id}` | inspect, confirm genre/status, delete |
| GET | `/api/clips/{id}/file`, `/thumbnail` | stream clip or thumbnail |
| POST | `/api/clips/train-genre` | deliberate classifier training from confirmed labels |

## Watermarks (optional)
| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/api/watermarks` | list / save preset |
| DELETE | `/api/watermarks/{id}` | delete preset |
| POST | `/api/watermarks/upload` | PNG / SVG / JPG / WebP logo |
| POST | `/api/watermarks/preview` | live overlay PNG on a real video frame |

## Compilations, research, publishing, analytics
| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/api/compilations` | create countdown slideshow / montage |
| GET | `/api/compilations/{id}/file` | stream compilation |
| GET / POST | `/api/research` | `[VERIFIED]` vs `[CREATIVE]` suggestions |
| PATCH | `/api/research/{id}/decision` | accepted / rejected / edited / pending |
| GET | `/api/publish/oauth/status`, `/oauth/start`, `/oauth/callback` | YouTube OAuth flow |
| GET / POST | `/api/publish/queue` | list / enqueue with guardrail checks |
| POST | `/api/publish/run` | guarded publisher pass |
| POST | `/api/publish/export-bundle/{queue_id}` | manual upload fallback ZIP |
| POST | `/api/publish/metrics/refresh` | `videos.list?part=statistics` polling |
| GET | `/api/analytics/summary`, `/feedback`, `/workbook` | dashboard JSON, recommendations, 5-sheet `.xlsx` |
