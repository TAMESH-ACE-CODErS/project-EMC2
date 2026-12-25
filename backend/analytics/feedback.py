"""Structured performance feedback for Semi-Auto / Auto ranking (NO model retraining)."""

from __future__ import annotations

from ..db import get_conn, jload


def structured_feedback() -> dict:
    """Aggregate available metrics into human-readable, prompt-ready recommendations."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT c.confirmed_genre, c.predicted_genre, c.genre_confidence,
                   c.quality_overall, p.views, p.likes, p.comments, p.shares,
                   p.watch_time_sec, p.retention_pct, s.title, s.user_decision
            FROM performance p
            LEFT JOIN clips c ON c.id = p.clip_id
            LEFT JOIN ai_suggestions s ON s.clip_id = p.clip_id
        """).fetchall()
    agg: dict[str, dict] = {}
    accepted_titles: list[str] = []
    for r in rows:
        g = r["confirmed_genre"] or r["predicted_genre"] or "unknown"
        a = agg.setdefault(g, {"n": 0, "views": 0, "watch": 0.0,
                               "comments": 0, "likes": 0, "shares": 0})
        a["n"] += 1
        for key, col in (("views", "views"), ("watch", "watch_time_sec"),
                         ("comments", "comments"), ("likes", "likes"), ("shares", "shares")):
            val = r[col]
            if val is not None and str(val).replace(".", "", 1).isdigit():
                a[key] += float(val)
        if r["title"] and r["user_decision"] == "accepted":
            accepted_titles.append(r["title"])

    if not rows:
        return {
            "has_data": False,
            "message": "No published performance data yet. Recommendations activate after uploads report metrics.",
            "recommendations": [],
            "mode": "structured_feedback_only",
            "model_retraining": "disabled",
        }

    recs = []
    best_views = max(agg.items(), key=lambda kv: kv[1]["views"] / max(1, kv[1]["n"]))
    best_watch = max(agg.items(), key=lambda kv: kv[1]["watch"] / max(1, kv[1]["n"]))
    best_comments = max(agg.items(), key=lambda kv: kv[1]["comments"] / max(1, kv[1]["n"]))
    recs.append(f"Test more {best_views[0]} clips — highest average views ({best_views[1]['views'] / best_views[1]['n']:.0f}).")
    recs.append(f"{best_watch[0]} leads average watch time ({best_watch[1]['watch'] / best_watch[1]['n']:.1f}s).")
    recs.append(f"{best_comments[0]} drives the most comments — useful for engagement-focused batches.")
    if accepted_titles:
        recs.append(f"Accepted title pattern to emulate: '{accepted_titles[-1][:90]}'.")
    return {
        "has_data": True,
        "observations": {g: {"samples": v["n"],
                             "avg_views": round(v["views"] / max(1, v["n"]), 1),
                             "avg_watch_time_sec": round(v["watch"] / max(1, v["n"]), 1),
                             "avg_comments": round(v["comments"] / max(1, v["n"]), 1)}
                         for g, v in agg.items()},
        "recommendations": recs,
        "mode": "structured_feedback_only",
        "model_retraining": "disabled",
    }
