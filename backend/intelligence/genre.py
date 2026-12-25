"""Lightweight genre confidence estimation (lexicon + optional user-trained linear model)."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from ..config import PRESETS, DATA
from ..db import get_conn, jload

MODEL_PATH = DATA / "genre_model.joblib"

_cfg = json.loads((PRESETS / "genres.json").read_text(encoding="utf-8"))
GENRES: list[str] = _cfg["genres"]
LEXICON: dict[str, list[str]] = _cfg["lexicon"]

_TOKEN = re.compile(r"[\w']+", re.UNICODE)


def available_genres() -> list[str]:
    with get_conn() as conn:
        rows = conn.execute("SELECT allowed_genres_json FROM projects").fetchall()
    extra: list[str] = []
    for r in rows:
        for g in jload(r["allowed_genres_json"], []):
            if g not in GENRES and g not in extra:
                extra.append(g)
    return GENRES + extra


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text or "")]


def score_genres(text: str, audio_stats: dict | None = None) -> list[dict]:
    """Return ranked [{genre, confidence}] where confidence is a calibrated estimate 0-100."""
    tokens = _tokens(text)
    lower = " ".join(tokens)
    if not tokens:
        return [{"genre": "interesting", "confidence": 12.0}]

    scores: dict[str, float] = {g: 0.0 for g in GENRES}
    for genre, words in LEXICON.items():
        for kw in words:
            needle = kw.lower()
            hits = lower.count(needle)
            if hits:
                weight = 1.0 + 0.35 * len(needle.split())
                scores[genre] += hits * weight
            elif " " not in needle and any(t.startswith(needle[:4]) for t in tokens if len(needle) >= 4):
                scores[genre] += 0.25

    # Light audio/visual cue modulation (never overrides absent textual evidence)
    if audio_stats:
        peak = audio_stats.get("max_volume_db")
        if peak is not None and peak > -3.0 and scores["scary"] > 0:
            scores["scary"] += 1.5
        if audio_stats.get("silences") and scores["dramatic"] > 0:
            scores["dramatic"] += 1.0

    total = sum(scores.values())
    if total <= 0:
        return [{"genre": "interesting", "confidence": 22.0}]

    # Confidence reflects relative dominance + absolute evidence strength.
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best, best_val = ranked[0]
    dominance = best_val / total
    evidence = min(1.0, best_val / 5.0)
    confidence = round(min(98.0, 20.0 + 55.0 * dominance + 23.0 * evidence), 1)

    # Optional trained linear model blends with lexicon when available
    try:
        if MODEL_PATH.is_file():
            import joblib

            bundle = joblib.load(MODEL_PATH)
            clf, vec = bundle["clf"], bundle["vec"]
            probs = clf.predict_proba(vec.transform([lower]))[0]
            labels = clf.classes_
            idx = int(probs.argmax())
            model_conf = round(float(probs[idx]) * 100.0, 1)
            if labels[idx] == best:
                confidence = round(0.5 * confidence + 0.5 * model_conf, 1)
            elif model_conf > 65.0:
                return [{"genre": str(labels[idx]), "confidence": model_conf},
                        {"genre": best, "confidence": confidence}]
    except Exception:
        pass

    out = [{"genre": best, "confidence": confidence}]
    for g, val in ranked[1:4]:
        if val > 0:
            out.append({"genre": g, "confidence": round(min(95.0, (val / total) * 100.0), 1)})
    return out


def train_from_confirmed() -> dict:
    """Explicit, deliberate training step from user-confirmed labels in SQLite only."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT c.confirmed_genre, t.words_json, c.start_sec, c.end_sec
            FROM clips c JOIN sources s ON s.id = c.source_id
            JOIN transcripts t ON t.source_id = s.id
            WHERE c.confirmed_genre IS NOT NULL AND c.confirmed_genre != ''
        """).fetchall()
    texts, labels = [], []
    for r in rows:
        words = jload(r["words_json"], [])
        snippet = " ".join(str(w.get("text", "")) for w in words
                           if r["start_sec"] <= float(w.get("start", 0)) <= r["end_sec"])
        if snippet.strip():
            texts.append(snippet)
            labels.append(r["confirmed_genre"])
    if len(set(labels)) < 2 or len(texts) < 4:
        return {"trained": False, "reason": "Need at least 4 confirmed clips across 2+ genres",
                "examples": len(texts)}
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.svm import LinearSVC
    from sklearn.calibration import CalibratedClassifierCV
    import joblib

    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_features=20000, sublinear_tf=True)
    x = vec.fit_transform(texts)
    clf = CalibratedClassifierCV(LinearSVC(C=0.6, class_weight="balanced"), cv=min(3, len(texts) // 2))
    clf.fit(x, labels)
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"clf": clf, "vec": vec, "examples": len(texts)}, MODEL_PATH)
    return {"trained": True, "examples": len(texts), "classes": sorted(set(labels)),
            "model_path": str(MODEL_PATH)}
