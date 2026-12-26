"""Generic outro voiceover (Vaaya TTS, Kokoro) + dark end-card concat.

Zero local model weight: the only network call is Vaaya's speech endpoint,
keyed by VAAYA_API_KEY from .env. Audio is cached per text+voice so each
CTA line is generated once.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from ..config import DATA
from .ffmpeg_cmds import concat_filter_cmd, outro_endcard_cmd
from .render import binary, probe, run_ffmpeg

log = logging.getLogger("emc2.outro")

VAAYA_URL = "https://vaaya.ai/api/llm/v1/audio/speech"
OUTROS_DIR = DATA / "outros"

OUTRO_TEMPLATES = {
    "follow": "Follow for more stories like this.",
    "part2": "Want the full story? Follow and subscribe for part two.",
    "bio": "For the full breakdown, subscribe and check the link.",
}


def resolve_outro_text(template: str | None, custom: str | None = None) -> str:
    if not template or template == "none":
        return ""
    if template == "custom":
        return (custom or "").strip()[:200]
    return OUTRO_TEMPLATES.get(template, "")


def get_outro_audio(text: str, lang: str = "en") -> Path:
    """Fetch the TTS mp3 once per text+voice, cached in data/outros."""
    voice = "hf_alpha" if lang.lower().startswith("hi") else "af_heart"
    key = hashlib.sha1(f"{voice}:{text}".encode()).hexdigest()[:16]
    cache = OUTROS_DIR / f"{key}.mp3"
    if cache.is_file() and cache.stat().st_size > 0:
        return cache
    api_key = os.getenv("VAAYA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Outro voiceover needs VAAYA_API_KEY set in .env (Vaaya TTS)")
    import requests

    # shortcut: model id assumed stable; override with VAAYA_MODEL if Vaaya renames it
    resp = requests.post(
        VAAYA_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        json={"model": os.getenv("VAAYA_MODEL", "kokoro"),
              "input": text, "voice": voice, "response_format": "mp3"},
        timeout=90,
    )
    if resp.status_code != 200 or not resp.content:
        raise RuntimeError(f"Vaaya TTS failed: HTTP {resp.status_code} {resp.text[:200]}")
    OUTROS_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(resp.content)
    return cache


def append_outro(clip_path: Path, text: str, aspect: str = "9:16",
                 lang: str = "en", work_dir: Path | None = None) -> Path:
    """Render the voiceover end-card and concat it onto the clip in place."""
    audio = get_outro_audio(text, lang)
    spoken = float(probe(audio).get("format", {}).get("duration") or 2.5)
    card_dur = max(2.5, spoken + 0.4)
    work = Path(work_dir) if work_dir else OUTROS_DIR
    endcard = work / "outro_card.mp4"
    _, stderr, code = run_ffmpeg(outro_endcard_cmd(binary(), audio, card_dur, endcard, aspect))
    if code != 0 or not endcard.is_file():
        raise RuntimeError(f"Outro end-card render failed: {stderr[-400:]}")
    final = work / "outro_concat.mp4"
    _, stderr, code = run_ffmpeg(concat_filter_cmd(binary(), [clip_path, endcard], final))
    if code != 0 or not final.is_file():
        raise RuntimeError(f"Outro concat failed: {stderr[-400:]}")
    final.replace(clip_path)
    return clip_path
