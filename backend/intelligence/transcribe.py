"""Lazy-loaded faster-whisper (CTranslate2 int8 + Silero VAD) with word timestamps."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from ..config import WHISPER_COMPUTE, WHISPER_DEVICE, WHISPER_MODEL
from ..db import get_conn, jdump, now_iso

_model = None
_lock = threading.Lock()
_model_info = {"name": WHISPER_MODEL, "compute_type": WHISPER_COMPUTE, "loaded": False}


def get_model():
    global _model
    if _model is not None:
        return _model
    with _lock:
        if _model is not None:
            return _model
        from faster_whisper import WhisperModel

        _model = WhisperModel(
            WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE,
            cpu_threads=0, num_workers=1,
        )
        _model_info["loaded"] = True
        return _model


def model_info() -> dict:
    return dict(_model_info)


def transcribe_file(src: str | Path) -> dict[str, Any]:
    """Return {'language', 'words', 'segments', 'model_version'}."""
    model = get_model()
    segments_iter, info = model.transcribe(
        str(src),
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        beam_size=5,
        condition_on_previous_text=False,
    )
    words: list[dict] = []
    segments: list[dict] = []
    for seg in segments_iter:
        segments.append({
            "start": round(float(seg.start), 3),
            "end": round(float(seg.end), 3),
            "text": seg.text.strip(),
        })
        for w in (seg.words or []):
            words.append({
                "text": w.word.strip(),
                "start": round(float(w.start), 3),
                "end": round(float(w.end), 3),
                "probability": round(float(w.probability), 3),
            })
    return {
        "language": info.language,
        "words": words,
        "segments": segments,
        "model_version": f"faster-whisper:{WHISPER_MODEL}:{WHISPER_COMPUTE}",
    }


def transcribe_source(source_id: int, force: bool = False) -> dict[str, Any]:
    with get_conn() as conn:
        src = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        if not src:
            raise ValueError(f"Source {source_id} not found")
        if not force:
            cached = conn.execute(
                "SELECT * FROM transcripts WHERE source_id=? ORDER BY id DESC LIMIT 1",
                (source_id,),
            ).fetchone()
            if cached and cached["words_json"] != "[]":
                return {
                    "id": cached["id"], "source_id": source_id,
                    "language": cached["language"],
                    "words": json.loads(cached["words_json"]),
                    "segments": json.loads(cached["segments_json"]),
                    "model_version": cached["model_version"],
                    "cached": True,
                }
        path = src["file_path"]
    if not path or not Path(path).is_file():
        raise ValueError("Source media file is not available locally")
    result = transcribe_file(path)
    with get_conn() as conn:
        conn.execute("DELETE FROM transcripts WHERE source_id=?", (source_id,))
        cur = conn.execute(
            """INSERT INTO transcripts(source_id, language, model_version, words_json,
                                       segments_json, created_at) VALUES (?,?,?,?,?,?)""",
            (source_id, result["language"], result["model_version"],
             jdump(result["words"]), jdump(result["segments"]), now_iso()),
        )
        result["id"] = cur.lastrowid
    result["cached"] = False
    return result
