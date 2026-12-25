"""Perceptual frame-hash + transcript n-gram near-duplicate detection."""

from __future__ import annotations

import re
from pathlib import Path

from ..db import get_conn, jload
from ..media.render import binary, run_ffmpeg

_TOKEN = re.compile(r"[\w']+")


def dhash_frames(path: str | Path, fps: float = 1.0) -> list[int]:
    """Compute 64-bit dHash values from 9x8 grayscale frames sampled at fps."""
    cmd = [binary(), "-i", str(path), "-vf", f"fps={fps},scale=9:8,format=gray",
           "-f", "rawvideo", "-"]
    stdout, _, code = run_ffmpeg(cmd)
    if code != 0 or not stdout:
        return []
    frame_size = 9 * 8
    hashes: list[int] = []
    for off in range(0, len(stdout) - frame_size + 1, frame_size):
        frame = stdout[off:off + frame_size]
        bits = 0
        for row in range(8):
            base = row * 9
            for col in range(8):
                bits = (bits << 1) | (1 if frame[base + col] > frame[base + col + 1] else 0)
        hashes.append(bits)
    return hashes


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def best_frame_similarity(hashes_a: list[int], hashes_b: list[int]) -> float:
    """0-100 similarity from best-aligned median Hamming distance."""
    if not hashes_a or not hashes_b:
        return 0.0
    best = 64
    for a in hashes_a[:60]:
        d = min(hamming(a, b) for b in hashes_b[:60])
        if d < best:
            best = d
    return round(max(0.0, min(100.0, (64 - best) / 64 * 100.0)), 1)


def ngrams(text: str, n: int = 5) -> set[str]:
    toks = _TOKEN.findall((text or "").lower())
    return {" ".join(toks[i:i + n]) for i in range(max(0, len(toks) - n + 1))}


def transcript_similarity(a: str, b: str) -> float:
    ga, gb = ngrams(a), ngrams(b)
    if not ga or not gb:
        return 0.0
    return round(len(ga & gb) / len(ga | gb) * 100.0, 1)


def duplicate_score(path: str | Path, text: str = "") -> float:
    """Max duplicate score against existing clips in this DB (0-100, higher = more duplicate)."""
    hashes = dhash_frames(path) if path and Path(path).is_file() else []
    grams = ngrams(text)
    with get_conn() as conn:
        rows = conn.execute("SELECT id, output_path FROM clips").fetchall()
        existing = conn.execute(
            "SELECT clip_id, hash_value FROM duplicate_hashes WHERE hash_type='dhash'"
        ).fetchall()
    by_clip: dict[int, list[int]] = {}
    for r in existing:
        try:
            by_clip.setdefault(r["clip_id"], []).append(int(r["hash_value"]))
        except ValueError:
            continue
    best = 0.0
    for r in rows:
        sim = best_frame_similarity(hashes, by_clip.get(r["id"], [])) if hashes else 0.0
        if grams:
            with get_conn() as conn:
                t = conn.execute("""
                    SELECT t.words_json FROM transcripts t
                    JOIN sources s ON s.id=t.source_id
                    JOIN clips c ON c.source_id=s.id WHERE c.id=?
                """, (r["id"],)).fetchone()
            if t:
                words = jload(t["words_json"], [])
                other_text = " ".join(str(w.get("text", "")) for w in words)
                sim = max(sim, transcript_similarity(text, other_text))
        best = max(best, sim)
    return round(best, 1)


def store_clip_hashes(clip_id: int, path: str | Path, text: str = "") -> None:
    hashes = dhash_frames(path)
    with get_conn() as conn:
        conn.execute("DELETE FROM duplicate_hashes WHERE clip_id=?", (clip_id,))
        conn.executemany(
            "INSERT INTO duplicate_hashes(clip_id, hash_type, hash_value) VALUES (?,'dhash',?)",
            [(clip_id, str(h)) for h in hashes],
        )
        if text.strip():
            conn.execute(
                "INSERT INTO duplicate_hashes(clip_id, hash_type, hash_value) VALUES (?,'ngram_sig',?)",
                (clip_id, "|".join(sorted(ngrams(text))[:40])),
            )
