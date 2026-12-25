"""Performance metrics polling via videos.list?part=statistics (missing fields stay N/A)."""

from __future__ import annotations

import re

from ..analytics.workbook import sync_workbook
from ..db import get_conn, now_iso
from .youtube import fetch_statistics

_VIDEO_ID = re.compile(r"[?&]v=([\w-]{11})")


def refresh_metrics() -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM publish_queue WHERE status='published' AND remote_url IS NOT NULL"
        ).fetchall()
    ids = []
    id_to_q = {}
    for r in rows:
        m = _VIDEO_ID.search(r["remote_url"] or "")
        if m:
            ids.append(m.group(1))
            id_to_q[m.group(1)] = r
    if not ids:
        return {"updated": 0, "message": "No published YouTube URLs to poll"}
    stats = fetch_statistics(ids)
    updated = 0
    with get_conn() as conn:
        for vid, s in stats.items():
            q = id_to_q.get(vid)
            if not q:
                continue
            conn.execute("""
                INSERT INTO performance(publish_id,clip_id,platform,retrieved_at,
                                        views,likes,comments,shares,watch_time_sec,
                                        avg_view_duration_sec,retention_pct,subscriber_delta)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (q["id"], q["clip_id"], q["platform"], now_iso(),
                  s["views"], s["likes"], s["comments"], s["shares"],
                  s["watch_time_sec"], s["avg_view_duration_sec"],
                  s["retention_pct"], s["subscriber_delta"]))
            updated += 1
    sync_workbook()
    return {"updated": updated, "polled": len(ids),
            "note": "Metrics not exposed by the API remain explicitly 'N/A'."}
