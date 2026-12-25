"""Audio intelligence: loudness, silence, clipping and quality scoring."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .ffmpeg_cmds import astats_cmd, loudnorm_apply_cmd, loudnorm_measure_cmd, silencedetect_cmd
from .render import binary, run_ffmpeg

_JSON_BLOCK = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)
_SILENCE_START = re.compile(r"silence_start:\s*([\d.]+)")
_SILENCE_END = re.compile(r"silence_end:\s*([\d.]+)")
_MAX_VOL = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")
_MEAN_VOL = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")


def measure_loudnorm(src: str | Path) -> dict[str, str]:
    _, stderr, _ = run_ffmpeg(loudnorm_measure_cmd(binary(), src))
    m = _JSON_BLOCK.search(stderr)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except ValueError:
        return {}


def apply_two_pass_loudnorm(src: str | Path, out: str | Path) -> Path:
    measured = measure_loudnorm(src)
    required = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    if all(k in measured for k in required):
        cmd = loudnorm_apply_cmd(binary(), src, out, measured)
    else:
        from .ffmpeg_cmds import trim_render_cmd
        cmd = [binary(), "-y", "-i", str(src), "-af",
               "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "copy",
               "-c:a", "aac", "-b:a", "192k", str(out)]
    _, stderr, code = run_ffmpeg(cmd)
    if code != 0:
        raise RuntimeError(f"loudnorm failed: {stderr[-800:]}")
    return Path(out)


def detect_silence(src: str | Path) -> list[tuple[float, float]]:
    _, stderr, _ = run_ffmpeg(silencedetect_cmd(binary(), src))
    starts = [float(x) for x in _SILENCE_START.findall(stderr)]
    ends = [float(x) for x in _SILENCE_END.findall(stderr)]
    spans = []
    for i, st in enumerate(starts):
        en = ends[i] if i < len(ends) else st
        spans.append((st, en))
    return spans


def audio_stats(src: str | Path) -> dict:
    _, stderr, _ = run_ffmpeg(astats_cmd(binary(), src))
    max_v = _MAX_VOL.search(stderr)
    mean_v = _MEAN_VOL.search(stderr)
    max_db = float(max_v.group(1)) if max_v else None
    mean_db = float(mean_v.group(1)) if mean_v else None
    clipping = max_db is not None and max_db >= -0.5
    # Quality 0-100: penalise inaudible mean level and clipping
    score = 80.0
    if mean_db is not None:
        if mean_db < -30:
            score -= 35
        elif mean_db < -22:
            score -= 15
        elif mean_db > -8:
            score -= 10
    if clipping:
        score -= 25
    if max_db is None and mean_db is None:
        score = 35.0  # no audio stream
    return {
        "score": round(max(0.0, min(100.0, score)), 1),
        "max_volume_db": max_db,
        "mean_volume_db": mean_db,
        "clipping_detected": clipping,
        "silences": detect_silence(src),
    }
