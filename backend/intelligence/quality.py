"""Separate 6-metric scoring object — never conflated with genre confidence."""

from __future__ import annotations

from pathlib import Path

from ..media.audio import audio_stats
from ..media.render import probe
from .boundaries import PUNCT_END


def visual_quality(src: str | Path, aspect: str = "9:16", crop_mode: str = "blurred_bg") -> dict:
    info = probe(src)
    vs = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    width = int(vs.get("width") or 0)
    height = int(vs.get("height") or 0)
    fps_raw = str(vs.get("r_frame_rate") or "0/1")
    try:
        a, b = fps_raw.split("/")
        fps = float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    short = min(width, height)
    score = 92.0
    if short < 360:
        score -= 35
    elif short < 720:
        score -= 15
    if fps and fps < 24:
        score -= 12
    if crop_mode == "center_crop" and width and height:
        # Heavy horizontal-to-vertical crop loses field of view
        if width / max(1, height) > 1.7 and aspect == "9:16":
            score -= 12
    return {"score": round(max(0.0, min(100.0, score)), 1),
            "width": width, "height": height, "fps": round(fps, 2)}


def boundary_quality(
    words: list[dict], start: float, end: float, duration: float | None = None
) -> dict:
    if not words:
        return {"score": 60.0, "reason": "No transcript word timings available"}
    score = 85.0
    near_start = [w for w in words if abs(float(w.get("start", 0)) - start) < 1.5]
    near_end = [w for w in words if abs(float(w.get("end", 0)) - end) < 1.5]
    if near_start and PUNCT_END.search(str(near_start[0].get("text", ""))):
        score -= 18
    if near_end and not PUNCT_END.search(str(near_end[-1].get("text", ""))):
        score -= 18
    if duration and end > duration - 0.5:
        score -= 8
    return {"score": round(max(0.0, min(100.0, score)), 1)}


def context_completeness(
    words: list[dict], start: float, end: float, target_length: float = 60.0
) -> dict:
    inside = [w for w in words
              if start <= float(w.get("start", 0)) <= end]
    if not inside:
        return {"score": 55.0, "word_count": 0}
    text = " ".join(str(w.get("text", "")) for w in inside).strip()
    score = 70.0 + min(25.0, len(inside) / max(1.0, target_length) * 10.0)
    if len(inside) < 8:
        score -= 25
    if PUNCT_END.search(text):
        score += 5
    return {"score": round(max(0.0, min(100.0, score)), 1), "word_count": len(inside)}


def compute_quality(
    src: str | Path,
    start: float,
    end: float,
    words: list[dict],
    duplicate_score: float,
    aspect: str = "9:16",
    crop_mode: str = "blurred_bg",
    duration: float | None = None,
) -> dict:
    a = audio_stats(src)
    v = visual_quality(src, aspect, crop_mode)
    b = boundary_quality(words, start, end, duration)
    c = context_completeness(words, start, end)
    overall = round(
        0.25 * a["score"] + 0.20 * v["score"] + 0.20 * b["score"]
        + 0.20 * c["score"] + 0.15 * (100.0 - duplicate_score),
        1,
    )
    return {
        "audio_quality": a["score"],
        "visual_quality": v["score"],
        "boundary_quality": b["score"],
        "context_completeness": c["score"],
        "duplicate_score": round(float(duplicate_score), 1),
        "quality_overall": overall,
        "breakdown": {
            "audio": a, "visual": v, "boundary": b, "context": c,
        },
    }
