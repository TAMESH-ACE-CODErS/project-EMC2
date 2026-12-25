"""Smart clip boundaries & candidate moment detection from word timestamps."""

from __future__ import annotations

import re
from typing import Any

PUNCT_END = re.compile(r"[.!?…]$")
HIGH_ENERGY = re.compile(
    r"\b(ha|haha|lol|lmao|no|wait|what|omg|wow|stop|help|scared|scream|yes|why|how)\b|[!?]",
    re.I,
)


def snap_boundaries(
    words: list[dict],
    start: float,
    end: float,
    pad_pre: float = 2.0,
    pad_post: float = 2.0,
    max_snap: float = 3.0,
    duration: float | None = None,
) -> tuple[float, float, dict]:
    """Snap start/end to natural sentence or pause edges, then apply padding."""
    words = sorted(words, key=lambda w: float(w.get("start", 0)))
    if not words:
        return max(0.0, start - pad_pre), end + pad_post, {"snapped_start": False, "snapped_end": False}

    def is_boundary(w: dict, prev: dict | None) -> bool:
        if prev is not None and float(w["start"]) - float(prev["end"]) >= 0.45:
            return True
        return bool(PUNCT_END.search(str(w.get("text", ""))))

    snapped_start = start - pad_pre
    snapped_end = end + pad_post
    did_start = did_end = False

    for i, w in enumerate(words):
        ws, we = float(w["start"]), float(w["end"])
        prev = words[i - 1] if i > 0 else None
        if abs(ws - start) <= max_snap + pad_pre and is_boundary(w, prev):
            if ws <= start + 0.25 and (start - ws) <= max_snap:
                snapped_start = ws - pad_pre
                did_start = True
        if abs(we - end) <= max_snap + pad_post and is_boundary(w, prev):
            if we >= end - 0.25 and (we - end) <= max_snap:
                snapped_end = we + pad_post
                did_end = True

    snapped_start = max(0.0, snapped_start)
    if duration is not None:
        snapped_end = min(float(duration), snapped_end)
    if snapped_end <= snapped_start + 1.0:
        snapped_end = snapped_start + max(1.0, end - start)
    return round(snapped_start, 3), round(snapped_end, 3), {
        "snapped_start": did_start, "snapped_end": did_end,
        "pad_pre": pad_pre, "pad_post": pad_post,
    }


def detect_moments(
    words: list[dict],
    target_duration: float = 30.0,
    max_candidates: int = 12,
    duration: float | None = None,
) -> list[dict[str, Any]]:
    """Group transcript into pause-delimited candidate moments with an energy cue score."""
    words = sorted(words, key=lambda w: float(w.get("start", 0)))
    if not words:
        return []
    groups: list[list[dict]] = []
    current: list[dict] = [words[0]]
    for prev, w in zip(words, words[1:]):
        gap = float(w["start"]) - float(prev["end"])
        if gap >= 0.65 or len(current) >= 55 or float(w["start"]) - float(current[0]["start"]) > target_duration * 1.4:
            groups.append(current)
            current = [w]
        else:
            current.append(w)
    groups.append(current)

    # Merge very short fragments into their neighbour so short punchlines are kept.
    merged: list[list[dict]] = []
    for grp in groups:
        if (merged and (float(grp[-1]["end"]) - float(grp[0]["start"]) < 3.0
                        or float(grp[0]["start"]) - float(merged[-1][-1]["end"]) < 1.0)
                and (float(grp[-1]["end"]) - float(merged[-1][0]["start"])) <= target_duration * 1.4):
            merged[-1].extend(grp)
        else:
            merged.append(list(grp))
    groups = merged

    candidates = []
    for grp in groups:
        st, en = float(grp[0]["start"]), float(grp[-1]["end"])
        length = en - st
        if length < 1.5:
            continue
        text = " ".join(str(w.get("text", "")).strip() for w in grp).strip()
        hits = len(HIGH_ENERGY.findall(text))
        density = len(grp) / max(1.0, length)
        exclaim = text.count("!") + text.count("?")
        cue = min(100.0, 35.0 + hits * 8.0 + exclaim * 6.0 + density * 18.0)
        st, en, _ = snap_boundaries(words, st, en, 1.2, 1.8, 2.0, duration)
        if en - st > target_duration * 1.5:
            en = st + target_duration * 1.25
        candidates.append({
            "start_sec": round(st, 3), "end_sec": round(en, 3),
            "text": text[:1000], "cue_score": round(cue, 1),
        })
    candidates.sort(key=lambda c: c["cue_score"], reverse=True)
    return candidates[:max_candidates]
