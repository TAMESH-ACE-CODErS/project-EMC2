"""Smart clip boundaries & candidate moment detection from word timestamps."""

from __future__ import annotations

import re
from typing import Any

PUNCT_END = re.compile(r"[.!?…]$")
INCOMPLETE_END = re.compile(r"(,|and|but|or|so|because|then)$", re.I)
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


def snap_end_forward(
    words: list[dict],
    end: float,
    hard_limit: float | None = None,
    end_pad_sec: float = 1.2,
    grace: float = 15.0,
    min_pause: float = 0.6,
) -> float:
    """Never cut before the punchline.

    Moves `end` forward to the next sentence-ending punctuation or natural
    pause (>= min_pause), never landing inside a word. A dangling conjunction
    (', and', 'but', ...) is an incomplete clause and extends to the next
    sentence end. Stops at end + grace (storytelling payoff allowance) and
    hard_limit (media duration), then applies the tail pad.
    """
    if not words:
        return end
    words = sorted(words, key=lambda w: float(w.get("start", 0)))
    cap = end + max(0.0, grace)
    if hard_limit is not None:
        cap = min(cap, float(hard_limit))

    # If end falls inside a word, move to that word's end first.
    for w in words:
        ws, we = float(w["start"]), float(w["end"])
        if ws < end < we:
            end = we
            break

    # Already at a sentence end? Just add the tail pad.
    last = None
    for w in words:
        if float(w["end"]) <= end + 0.05:
            last = w
        else:
            break
    if last is not None and PUNCT_END.search(str(last.get("text", "")).strip()):
        return round(min(end + end_pad_sec, cap), 3)

    cut = None
    for i, w in enumerate(words):
        we = float(w["end"])
        if we <= end:
            continue
        if float(w["start"]) > cap:
            break
        text = str(w.get("text", "")).strip()
        if PUNCT_END.search(text):
            cut = we
            break
        nxt = words[i + 1] if i + 1 < len(words) else None
        if not INCOMPLETE_END.search(text) and (
            nxt is None or float(nxt["start"]) - we >= min_pause
        ):
            cut = we
            break

    if cut is None or cut <= end:
        return end
    return round(min(cut + end_pad_sec, cap), 3)


def detect_moments(
    words: list[dict],
    target_duration: float = 30.0,
    max_candidates: int = 12,
    duration: float | None = None,
    min_duration: float = 20.0,
    max_duration: float = 60.0,
    end_pad_sec: float = 1.2,
) -> list[dict[str, Any]]:
    """Build non-overlapping candidate windows across a long transcript.

    For long videos this guarantees multiple candidates instead of collapsing
    into one giant window.
    """
    words = sorted(words, key=lambda w: float(w.get("start", 0)))
    if not words and not duration:
        return []

    max_candidates = max(1, min(int(max_candidates), 20))
    target_duration = max(5.0, float(target_duration or 30.0))
    min_duration = max(5.0, float(min_duration or 20.0))
    max_duration = max(min_duration, float(max_duration or 60.0))
    window = min(max(target_duration, min_duration), max_duration)

    source_end = float(duration) if duration else float(words[-1].get("end", 0))
    source_start = float(words[0].get("start", 0)) if words else 0.0
    if source_end <= source_start + 1.0:
        return []

    candidates: list[dict[str, Any]] = []
    cursor = max(0.0, source_start)
    # Build sequential non-overlapping windows.
    while cursor < source_end - 1.0 and len(candidates) < max_candidates:
        raw_start = cursor
        raw_end = min(source_end, raw_start + window)
        remaining = source_end - raw_end
        if 0 < remaining < min_duration:
            # absorb a tail too short for its own window instead of leaving a tiny orphan
            raw_end = source_end
        st, en, _ = snap_boundaries(words, raw_start, raw_end, 0.6, 0.8, 2.0, duration)
        st = max(cursor, st)
        en = min(source_end, en)
        if en <= st + 1.5:
            st, en = raw_start, raw_end
        if en - st > max_duration:
            en = st + max_duration
        # Never cut before the punchline: land the end on the next sentence end
        # or natural pause, with up to +15s grace past max_duration.
        en = snap_end_forward(words, en, source_end, end_pad_sec)
        if en - st < min_duration and (source_end - st) >= min_duration:
            en = min(source_end, st + min_duration)
            en = snap_end_forward(words, en, source_end, end_pad_sec)
        if en <= st + 1.5:
            cursor = raw_end
            continue

        grp = [w for w in words if float(w.get("end", 0)) >= st and float(w.get("start", 0)) <= en]
        text = " ".join(str(w.get("text", "")).strip() for w in grp).strip()
        hits = len(HIGH_ENERGY.findall(text))
        density = (len(grp) / max(1.0, en - st)) if grp else 0.0
        exclaim = text.count("!") + text.count("?")
        cue = min(100.0, 35.0 + hits * 8.0 + exclaim * 6.0 + density * 18.0)
        candidates.append({
            "start_sec": round(max(0.0, st), 3),
            "end_sec": round(min(source_end, en), 3),
            "text": text[:1000],
            "cue_score": round(cue, 1),
        })
        cursor = en  # non-overlapping

    # If no words but we have duration, emit plain time windows.
    if not candidates and duration:
        cursor = 0.0
        while cursor < source_end - 1.0 and len(candidates) < max_candidates:
            en = min(source_end, cursor + window)
            if en - cursor < 1.5:
                break
            candidates.append({
                "start_sec": round(cursor, 3),
                "end_sec": round(en, 3),
                "text": "",
                "cue_score": 35.0,
            })
            cursor = en

    candidates.sort(key=lambda c: c["cue_score"], reverse=True)
    return candidates[:max_candidates]
