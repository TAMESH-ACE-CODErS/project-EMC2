"""5-sheet analytics/emc2_tracker.xlsx generator via openpyxl (formulas never evaluated by openpyxl)."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..config import TEMPLATE_WORKBOOK_PATH, WORKBOOK_PATH
from ..db import get_conn, jload, now_iso

HEADERS = {
    "Clips": [
        "ID", "Seed", "Filename", "Project", "Source Name", "Source ID", "Source URL",
        "Start", "End", "Duration", "Predicted Genre", "Genre Confidence", "Confirmed Genre",
        "Audio", "Visual", "Boundary", "Context", "Duplicate", "Quality Overall",
        "Captions", "Watermark", "Aspect", "Model/Version", "Status",
        "Overlap Info", "Reuse Note", "Target Channel", "Created At",
    ],
    "Publishing": [
        "Clip ID", "Platform", "Scheduled Date", "Scheduled Time", "Status",
        "Retries", "Remote URL", "Approved By", "Error", "Created At",
    ],
    "Performance & Dashboard": [
        "Clip ID", "Genre", "Platform", "Publish Date", "Views", "Likes", "Comments",
        "Shares", "Watch Time (s)", "Avg Duration (s)", "Retention %",
        "Subscriber Δ", "Eng. Rate",
    ],
    "AI Suggestions": [
        "Clip ID", "Suggested Title", "Caption Version", "Hashtags", "Hook",
        "Voiceover Recommendation", "Platform", "[VERIFIED] Facts",
        "[CREATIVE] Flags", "User Decision", "Performance-Based Recommendation", "Created At",
    ],
    "Automation History": [
        "Execution ID", "Start", "End", "Source", "Mode", "Clips Created",
        "Skipped by Threshold", "Failures", "Error Messages",
    ],
}

GOLD = "C9A227"
BG = "14171D"
HEADER_FILL = PatternFill("solid", fgColor="1D2129")
HEADER_FONT = Font(name="Consolas", bold=True, color=GOLD, size=10)
BODY_FONT = Font(name="Consolas", color="E6E8EC", size=10)
NA_FILL = PatternFill("solid", fgColor="2B2118")


def _style_sheet(ws, widths: list[int] | None = None) -> None:
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 26
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center", horizontal="left")
    for i, col in enumerate(ws.columns, start=1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = (widths[i - 1] if widths and i <= len(widths) else 18)
    ws.auto_filter.ref = ws.dimensions


def _na(value) -> str:
    return "N/A" if value is None or value == "" else str(value)


def _create_base(wb: Workbook) -> None:
    for name, cols in HEADERS.items():
        ws = wb.create_sheet(title=name)
        ws.append(cols)
        _style_sheet(ws, [16] * len(cols))


def create_template(path: Path = TEMPLATE_WORKBOOK_PATH) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    _create_base(wb)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def sync_workbook(path: Path = WORKBOOK_PATH) -> dict:
    """Rebuild the 5-sheet tracker from SQLite, preserving formulas and explicit N/A."""
    wb = Workbook()
    wb.remove(wb.active)
    _create_base(wb)

    with get_conn() as conn:
        projects = {r["id"]: r["name"] for r in conn.execute("SELECT id,name FROM projects")}
        sources = {r["id"]: r for r in conn.execute("SELECT * FROM sources")}
        presets = {r["id"]: r["name"] for r in conn.execute("SELECT id,name FROM watermark_presets")}
        clips = conn.execute("SELECT * FROM clips ORDER BY id").fetchall()
        queue = conn.execute("SELECT * FROM publish_queue ORDER BY id").fetchall()
        perf = conn.execute("SELECT * FROM performance ORDER BY id").fetchall()
        sugg = conn.execute("SELECT * FROM ai_suggestions ORDER BY id").fetchall()
        runs = conn.execute("SELECT * FROM automation_runs ORDER BY start_time").fetchall()

    # Sheet 1 — Clips
    ws = wb["Clips"]
    for c in clips:
        s = sources.get(c["source_id"]) if c["source_id"] else None
        row_idx = ws.max_row + 1
        ws.append([
            c["id"], c["seed"], c["filename"], projects.get(c["project_id"], "N/A"),
            s["source_name"] if s else "N/A", _na(s["source_id"] if s else None),
            _na(s["url"] if s else None),
            c["start_sec"], c["end_sec"], c["duration_sec"],
            c["predicted_genre"] or "N/A", c["genre_confidence"] or "N/A",
            c["confirmed_genre"] or "N/A",
            c["audio_quality"] if c["audio_quality"] is not None else "N/A",
            c["visual_quality"] if c["visual_quality"] is not None else "N/A",
            c["boundary_quality"] if c["boundary_quality"] is not None else "N/A",
            c["context_completeness"] if c["context_completeness"] is not None else "N/A",
            c["duplicate_score"] if c["duplicate_score"] is not None else "N/A",
            f"=ROUND(AVERAGE(N{row_idx}:R{row_idx}),1)" if c["audio_quality"] is not None else "N/A",
            "yes" if c["captions_enabled"] else "no",
            presets.get(c["watermark_preset_id"], "None") if c["watermark_preset_id"] else "None",
            c["aspect_ratio"], c["model_version"] or "N/A", c["status"],
            c["overlap_info"] or "N/A", c["reuse_note"] or "N/A", c["target_channel"] or "N/A",
            c["created_at"],
        ])
        if c["duplicate_score"] is not None and c["duplicate_score"] >= 75:
            ws.cell(row_idx, 18).fill = NA_FILL

    # Sheet 2 — Publishing
    ws = wb["Publishing"]
    for q in queue:
        date, time = (q["scheduled_at"].split("T") + [""])[:2]
        ws.append([q["clip_id"], q["platform"], date, time, q["status"], q["retries"],
                   _na(q["remote_url"]), "user" if q["approved_by_user"] else "auto",
                   _na(q["error"]), q["created_at"]])

    # Sheet 3 — Performance & Dashboard (Python-computed summary + live Excel formulas)
    ws = wb["Performance & Dashboard"]
    summary = [
        ("TOTAL CLIPS", f"=COUNTA(Clips!A2:A10000)", len(clips)),
        ("PUBLISHED", f'=COUNTIF(Publishing!E2:E10000,"published")',
         sum(1 for q in queue if q["status"] == "published")),
        ("AVG GENRE CONFIDENCE",
         f'=IFERROR(AVERAGE(Clips!L2:L10000),"N/A")',
         round(sum(c["genre_confidence"] or 0 for c in clips if c["genre_confidence"] is not None)
               / max(1, sum(1 for c in clips if c["genre_confidence"] is not None)), 1)
         if any(c["genre_confidence"] is not None for c in clips) else "N/A"),
        ("AVG QUALITY SCORE",
         f'=IFERROR(AVERAGE(Clips!S2:S10000),"N/A")',
         round(sum(c["quality_overall"] or 0 for c in clips if c["quality_overall"] is not None)
               / max(1, sum(1 for c in clips if c["quality_overall"] is not None)), 1)
         if any(c["quality_overall"] is not None for c in clips) else "N/A"),
        ("TOTAL VIEWS", '=IFERROR(SUM(E15:E10000),"N/A")',
         sum(int(p["views"]) for p in perf if str(p["views"]).isdigit())),
        ("MISSING METRICS", "Explicit N/A — never guessed", "N/A"),
    ]
    for label, formula, cached in summary:
        ws.append([label, formula, cached])
        ws.cell(ws.max_row, 1).font = HEADER_FONT
    ws.append([])  # row 8/9 spacer before table header at row 14
    header_row = 14
    for cell in ws[header_row]:
        cell.fill = HEADER_FILL
    for col, title in enumerate(HEADERS["Performance & Dashboard"], start=1):
        ws.cell(header_row, col, title)
    for p in perf:
        r = ws.max_row + 1
        ws.append([
            p["clip_id"], "N/A", p["platform"], "N/A",
            _na(p["views"]), _na(p["likes"]), _na(p["comments"]), _na(p["shares"]),
            _na(p["watch_time_sec"]), _na(p["avg_view_duration_sec"]),
            _na(p["retention_pct"]), _na(p["subscriber_delta"]),
            f'=IFERROR((F{r}+G{r}+H{r})/E{r},"N/A")',
        ])

    # Sheet 4 — AI Suggestions
    ws = wb["AI Suggestions"]
    for s in sugg:
        ws.append([
            s["clip_id"], s["title"], (jload(s["caption_versions_json"], []) or [""])[0],
            ", ".join(jload(s["hashtags_json"], []) or []), s["hook"], s["voiceover_idea"],
            s["platform"], "; ".join(jload(s["verified_facts_json"], []) or []),
            "; ".join(jload(s["creative_flags_json"], []) or []),
            s["user_decision"], s["performance_note"] or "N/A", s["created_at"],
        ])

    # Sheet 5 — Automation History
    ws = wb["Automation History"]
    for r in runs:
        ws.append([
            r["execution_id"], r["start_time"], r["end_time"] or "N/A",
            r["source_id"] if r["source_id"] else "N/A", r["mode"] or "N/A",
            r["clips_created"], r["skipped_by_threshold"],
            "; ".join(jload(r["failures_json"], []) or []) or "none",
            r["error_message"] or "N/A",
        ])

    # Final polish
    for name, cols in HEADERS.items():
        _style_sheet(wb[name], [20 if i == 0 else 18 for i in range(len(cols))])
    wb["Performance & Dashboard"].freeze_panes = "A15"

    import uuid

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.stem}_{uuid.uuid4().hex[:8]}.tmp.xlsx")
    wb.save(tmp)
    tmp.replace(path)
    return path


def read_dashboard() -> dict:
    with get_conn() as conn:
        clips = conn.execute("SELECT * FROM clips").fetchall()
        queue = conn.execute("SELECT * FROM publish_queue").fetchall()
        perf = conn.execute("SELECT * FROM performance").fetchall()
        sugg = conn.execute("SELECT * FROM ai_suggestions").fetchall()
        runs = conn.execute("SELECT * FROM automation_runs ORDER BY start_time DESC LIMIT 20").fetchall()
    by_genre: dict[str, dict] = {}
    for c in clips:
        g = c["confirmed_genre"] or c["predicted_genre"] or "unknown"
        entry = by_genre.setdefault(g, {"count": 0, "confidence_sum": 0.0, "quality_sum": 0.0, "n": 0})
        entry["count"] += 1
        if c["genre_confidence"] is not None:
            entry["confidence_sum"] += c["genre_confidence"]
        if c["quality_overall"] is not None:
            entry["quality_sum"] += c["quality_overall"]
            entry["n"] += 1
    genres = {
        g: {"count": v["count"],
            "avg_confidence": round(v["confidence_sum"] / max(1, v["count"]), 1),
            "avg_quality": round(v["quality_sum"] / max(1, v["n"]), 1) if v["n"] else "N/A"}
        for g, v in by_genre.items()
    }
    return {
        "total_clips": len(clips),
        "published": sum(1 for q in queue if q["status"] == "published"),
        "queued": sum(1 for q in queue if q["status"] in ("queued", "approved")),
        "failed": sum(1 for q in queue if q["status"] == "failed"),
        "suggestions": len(sugg),
        "performance_rows": len(perf),
        "by_genre": genres,
        "recent_runs": [dict(r) for r in runs],
        "workbook": str(WORKBOOK_PATH),
        "workbook_exists": WORKBOOK_PATH.is_file(),
        "updated_at": now_iso(),
    }
