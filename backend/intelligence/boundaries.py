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
TRANSITION_RE = re.compile(
    r"^(anyway|anyways|moving on|next story|another time|so anyway|okay so|ok so)\b", re.I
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


def _overlap_ratio(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0:
        return 0.0
    return inter / max(1e-6, min(a_end - a_start, b_end - b_start))


def _topic_break(prev: dict | None, cur: dict) -> bool:
    """A likely story boundary: long pause or an explicit transition phrase."""
    if prev is None:
        return False
    gap = float(cur.get("start", 0)) - float(prev.get("end", 0))
    if gap >= 1.5:
        return True
    text = str(cur.get("text", "")).strip().lower()
    return bool(TRANSITION_RE.match(text))


def _window_text(words: list[dict], start: float, end: float) -> str:
    return " ".join(str(w.get("text", "")) for w in words
                    if float(w.get("end", 0)) >= start and float(w.get("start", 0)) <= end).strip()


def detect_moments(
    words: list[dict],
    target_duration: float = 30.0,
    max_candidates: int = 12,
    duration: float | None = None,
    min_duration: float = 20.0,
    max_duration: float = 60.0,
    end_pad_sec: float = 1.2,
    allow_overlap: bool = True,
    max_overlap_ratio: float = 0.35,
) -> list[dict[str, Any]]:
    """Build candidate windows across a long transcript.

    When allow_overlap is True (default), windows may share a meaningful bridge
    (overlap <= max_overlap_ratio) but near-duplicates are skipped. Topic
    transitions (long pauses / transition phrases) are preferred split points so
    two stories don't blend into one clip.
    """
    words = sorted(words, key=lambda w: float(w.get("start", 0)))
    if not words and not duration:
        return []

    max_candidates = max(1, min(int(max_candidates), 20))
    target_duration = max(5.0, float(target_duration or 30.0))
    min_duration = max(5.0, float(min_duration or 20.0))
    max_duration = max(min_duration, float(max_duration or 60.0))
    window = min(max(target_duration, min_duration), max_duration)
    max_overlap_ratio = max(0.0, min(float(max_overlap_ratio), 0.95))

    source_end = float(duration) if duration else float(words[-1].get("end", 0))
    source_start = float(words[0].get("start", 0)) if words else 0.0
    if source_end <= source_start + 1.0:
        return []

    def _transition_cut(start: float, end: float) -> float | None:
        # Prefer ending at a topic break (pause >=1.5s / transition phrase) so two
        # stories don't blend. Only accept a break that keeps the clip long enough.
        for i, w in enumerate(words):
            if i == 0:
                continue
            we = float(w["end"])
            if we <= start + min_duration * 0.5:
                continue
            if float(w["start"]) > end:
                break
            if _topic_break(words[i - 1], w) and we >= start + min_duration * 0.5:
                # cut at the previous word's end (before the new story starts)
                cut = float(words[i - 1]["end"])
                if cut >= start + 1.5:
                    return cut
        return None

    candidates: list[dict[str, Any]] = []
    cursor = max(0.0, source_start)
    last_end = cursor
    while cursor < source_end - 1.0 and len(candidates) < max_candidates:
        raw_start = cursor
        raw_end = min(source_end, raw_start + window)
        remaining = source_end - raw_end
        if 0 < remaining < min_duration:
            raw_end = source_end

        # Prefer a topic-transition break inside the window over blending stories.
        tcut = _transition_cut(raw_start, raw_end)
        if tcut is not None and tcut < raw_end and (raw_end - tcut) <= window * 0.6:
            raw_end = tcut

        st, en, _ = snap_boundaries(words, raw_start, raw_end, 0.6, 0.8, 2.0, duration)
        st = max(cursor if not allow_overlap else max(0.0, raw_start - 0.5), st)
        if not allow_overlap:
            st = max(last_end, st)
        en = min(source_end, en)
        if en <= st + 1.5:
            st, en = raw_start, raw_end
        if en - st > max_duration:
            en = st + max_duration
        # Never cut before the punchline: land the end on the next sentence end
        # or natural pause, with up to +15s grace past max_duration.
        en = snap_end_forward(words, en, source_end, end_pad_sec)
        # If punchline snap pushed the end past a topic break into a new story,
        # pull back to the break when it still leaves a usable clip.
        if tcut is not None and en > tcut + 1.0 and (tcut - st) >= min_duration * 0.6:
            en = min(en, snap_end_forward(words, tcut, source_end, end_pad_sec))
            if en > tcut + 1.0:
                en = tcut
        if en - st < min_duration and (source_end - st) >= min_duration:
            en = min(source_end, st + min_duration)
            en = snap_end_forward(words, en, source_end, end_pad_sec)
        if en <= st + 1.5:
            cursor = raw_end
            last_end = max(last_end, raw_end)
            continue

        # Near-duplicate guard: skip windows that overlap an existing candidate
        # beyond the allowed ratio (meaningful bridges are allowed).
        too_much = False
        for c in candidates:
            if _overlap_ratio(st, en, c["start_sec"], c["end_sec"]) > max_overlap_ratio:
                too_much = True
                break
        if too_much:
            # advance past this duplicate window
            cursor = (st + max(1.0, (en - st) * (1 - max_overlap_ratio))) if allow_overlap else en
            last_end = max(last_end, en)
            if cursor <= st:
                cursor = en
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

        if allow_overlap:
            # Advance by a step that permits a meaningful shared bridge but never
            # creates a near-duplicate (> max_overlap_ratio) window.
            step = max(min_duration * 0.5, (en - st) * (1 - max_overlap_ratio))
            cursor = st + step
            if cursor <= st + 0.5:
                cursor = en
        else:
            cursor = en  # non-overlapping
        last_end = max(last_end, en)

    # If no words but we have duration, emit plain time windows.
    if not candidates and duration:
        cursor = 0.0
        while cursor < source_end - 1.0 and len(candidates) < max_candidates:
            en = min(source_end, cursor + window)
            if en - cursor < 1.5:
                break
            st = round(cursor, 3)
            en_r = round(en, 3)
            too_much = allow_overlap and any(
                _overlap_ratio(st, en_r, c["start_sec"], c["end_sec"]) > max_overlap_ratio
                for c in candidates)
            if not too_much:
                candidates.append({
                    "start_sec": st,
                    "end_sec": en_r,
                    "text": "",
                    "cue_score": 35.0,
                })
            if allow_overlap:
                cursor = cursor + max(min_duration * 0.5, (en - cursor) * (1 - max_overlap_ratio))
            else:
                cursor = en

    candidates.sort(key=lambda c: c["cue_score"], reverse=True)
    return candidates[:max_candidates]
