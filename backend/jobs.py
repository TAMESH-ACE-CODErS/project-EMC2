"""Clipping & candidate-detection jobs (single source of truth for render pipeline)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from .analytics.workbook import sync_workbook
from .config import EXPORTS, TMP_WORK, WHISPER_MODEL, WHISPER_COMPUTE
from .db import get_conn, jdump, now_iso
from .ingest.downloader import probe_source
from .intelligence.boundaries import detect_moments, snap_boundaries, snap_end_forward
from .intelligence.duplicate import duplicate_score, store_clip_hashes
from .intelligence.genre import score_genres
from .intelligence.quality import compute_quality
from .intelligence.transcribe import transcribe_source
from .media.captions import write_ass
from .media.ffmpeg_cmds import ASPECT_SIZES, thumbnail_cmd, trim_render_cmd
from .media.outro import append_outro, resolve_outro_text
from .media.render import binary, run_ffmpeg
from .media.watermark import render_watermark_png
from .models import CandidatesRequest, ClipExportRequest


def new_seed() -> str:
    return uuid.uuid4().hex[:12]


def clip_filename(genre: str, confidence: float, seed: str) -> str:
    safe_genre = "".join(c.lower() if c.isalnum() or c == "_" else "_" for c in (genre or "interesting"))
    return f"{safe_genre}({float(confidence):.1f})({seed}).mp4"


def _words_for_source(source_id: int) -> list[dict]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT words_json FROM transcripts WHERE source_id=? ORDER BY id DESC LIMIT 1",
            (source_id,),
        ).fetchone()
    return json.loads(row["words_json"]) if row else []


def _text_window(words: list[dict], start: float, end: float) -> str:
    return " ".join(str(w.get("text", "")) for w in words
                    if start <= float(w.get("start", 0)) <= end).strip()


def _overlap_meta(conn, *, table: str, source_id: int, start: float, end: float,
                  exclude_id: int | None = None) -> tuple[str | None, str | None]:
    """Find overlapping rows in the same source and build a reuse note."""
    assert table in ("clips", "candidates")
    q = f"SELECT id, start_sec, end_sec FROM {table} WHERE source_id=?"
    params: list = [source_id]
    if exclude_id is not None:
        q += " AND id<>?"
        params.append(exclude_id)
    rows = conn.execute(q, params).fetchall()
    hits: dict[str, str] = {}
    for r in rows:
        rs, re_ = float(r["start_sec"]), float(r["end_sec"])
        inter = max(0.0, min(end, re_) - max(start, rs))
        if inter <= 0:
            continue
        label = "Clip" if table == "clips" else "Candidate"
        hits[str(r["id"])] = f"{label} #{r['id']}: {rs:.2f}-{re_:.2f}s"
    if not hits:
        return None, None
    info = json.dumps(hits, ensure_ascii=False)
    note = ("Reused segment overlaps " + "; ".join(hits.values())
            + ". Previous asset reused — tweak caption/angle before posting to another channel.")
    return info, note


def export_clip(req: ClipExportRequest) -> dict:
    with get_conn() as conn:
        src = conn.execute("SELECT * FROM sources WHERE id=?", (req.source_id,)).fetchone()
        proj = conn.execute("SELECT * FROM projects WHERE id=?", (req.project_id,)).fetchone()
        wm = (conn.execute("SELECT * FROM watermark_presets WHERE id=?",
                           (req.watermark_preset_id,)).fetchone()
              if req.watermark_preset_id else None)
    if not src:
        raise ValueError("Source not found")
    if not proj:
        raise ValueError("Project not found")
    path = Path(src["file_path"])
    if not path.is_file():
        raise ValueError("Source media file missing")

    duration = src["duration_sec"] or probe_source(src["id"])["duration_sec"]
    words = _words_for_source(src["id"])
    start, end = float(req.start_sec), float(req.end_sec)
    if req.use_smart_boundaries:
        start, end, _ = snap_boundaries(
            words, start, end, req.pad_pre or 2.0, req.pad_post or 2.0,
            duration=duration,
        )
        # Never cut before the punchline: land on the next sentence end / pause.
        end = snap_end_forward(words, end, duration, req.end_pad_sec)
    start, end = max(0.0, start), min(float(duration or end), end)
    if end <= start + 0.5:
        raise ValueError("Clip end must be after start")
    clip_len = end - start

    text = _text_window(words, start, end)
    ai_enabled = proj["mode"] != "manual"
    if ai_enabled:
        scores = score_genres(text)
        top = scores[0]
        genre = req.confirmed_genre or req.predicted_genre or top["genre"]
        confidence = (float(req.genre_confidence) if req.genre_confidence is not None
                      else float(top["confidence"]))
    else:
        # Manual mode: AI completely disabled — no automatic scoring or genre inference.
        genre = req.confirmed_genre or "manual"
        confidence = float(req.genre_confidence) if req.genre_confidence is not None else 0.0
    seed = new_seed()
    filename = clip_filename(genre, confidence, seed)
    work = TMP_WORK / "renders" / seed
    work.mkdir(parents=True, exist_ok=True)
    out_dir = EXPORTS / "clips"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / filename
    thumb_path = out_dir / f"{genre}({confidence:.1f})({seed}).jpg"
    ass_path = out_dir / f"{genre}({confidence:.1f})({seed}).ass"

    # Captions (.ass)
    captions_rel = None
    if req.captions_enabled:
        write_ass(words, ass_path,
                  width=ASPECT_SIZES[req.aspect_ratio][0],
                  height=ASPECT_SIZES[req.aspect_ratio][1])
        import shutil

        shutil.copy2(ass_path, work / ass_path.name)
        captions_rel = ass_path.name

    # Optional watermark (never forced)
    wm_opts = None
    watermark_rel = None
    if req.watermark_enabled and wm and wm["name"] != "None":
        wm_png = render_watermark_png(dict(wm))
        from PIL import Image

        with Image.open(wm_png) as im:
            wm_w, wm_h = im.size
        wm_opts = {
            **dict(wm),
            "wm_w": wm_w,
            "wm_h": wm_h,
            "opacity_pct": wm["opacity_pct"],
            "aspect": req.aspect_ratio,
        }
        import shutil

        shutil.copy2(wm_png, work / wm_png.name)
        watermark_rel = wm_png.name

    quality = compute_quality(path, start, end, words, 0.0, req.aspect_ratio,
                              req.crop_mode, duration)

    cmd = trim_render_cmd(
        binary(), path, start, clip_len, out_path,
        aspect=req.aspect_ratio, crop_mode=req.crop_mode,
        offset_x=req.crop_offset_x, offset_y=req.crop_offset_y,
        normalize_audio=req.normalize_audio,
        captions_rel=captions_rel,
        watermark_rel=watermark_rel,
        watermark_opts=wm_opts,
        remove_silence=req.remove_silence,
    )
    _, stderr, code = run_ffmpeg(cmd, cwd=work, total_duration=clip_len)
    if code != 0 or not out_path.is_file():
        raise RuntimeError(f"FFmpeg export failed: {stderr[-900:]}")

    outro_text = resolve_outro_text(req.outro_template, req.outro_text)
    if outro_text:
        lang = "en"
        with get_conn() as conn:
            trow = conn.execute(
                "SELECT language FROM transcripts WHERE source_id=? ORDER BY id DESC LIMIT 1",
                (src["id"],),
            ).fetchone()
        if trow and (trow["language"] or "").lower().startswith("hi"):
            lang = "hi"
        append_outro(out_path, outro_text, req.aspect_ratio, lang, work)

    _, _, tcode = run_ffmpeg(thumbnail_cmd(binary(), out_path, min(1.0, clip_len / 3), thumb_path))
    if tcode != 0:
        thumb_path = None

    model_version = f"emc2:{WHISPER_MODEL}:{WHISPER_COMPUTE}"
    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO clips(
                seed, project_id, source_id, filename, output_path, thumb_path, ass_path,
                start_sec, end_sec, duration_sec, aspect_ratio, crop_mode, crop_offset_json,
                predicted_genre, genre_confidence, confirmed_genre,
                audio_quality, visual_quality, boundary_quality, context_completeness,
                duplicate_score, quality_overall, captions_enabled, watermark_preset_id,
                audio_settings_json, model_version, status, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            seed, req.project_id, req.source_id, filename, str(out_path),
            str(thumb_path) if thumb_path else None,
            str(ass_path) if req.captions_enabled else None,
            start, end, round(clip_len, 3), req.aspect_ratio, req.crop_mode,
            jdump({"x": req.crop_offset_x, "y": req.crop_offset_y}),
            top["genre"], confidence, req.confirmed_genre,
            quality["audio_quality"], quality["visual_quality"],
            quality["boundary_quality"], quality["context_completeness"],
            quality["duplicate_score"], quality["quality_overall"],
            1 if req.captions_enabled else 0, req.watermark_preset_id if wm else None,
            jdump({"normalize_audio": req.normalize_audio,
                   "remove_silence": req.remove_silence}),
            model_version, "created", now_iso(),
        ))
        clip_id = cur.lastrowid
    # Duplicate check runs on the actual exported clip, then updates the quality composite.
    dup = duplicate_score(out_path, text)
    adjusted = round(
        0.25 * quality["audio_quality"] + 0.20 * quality["visual_quality"]
        + 0.20 * quality["boundary_quality"] + 0.20 * quality["context_completeness"]
        + 0.15 * (100.0 - dup), 1,
    )
    with get_conn() as conn:
        conn.execute("UPDATE clips SET duplicate_score=?, quality_overall=? WHERE id=?",
                     (dup, adjusted, clip_id))
    store_clip_hashes(clip_id, out_path, text)
    with get_conn() as conn:
        overlap_info, reuse_note = _overlap_meta(
            conn, table="clips", source_id=req.source_id, start=start, end=end, exclude_id=clip_id)
        if overlap_info:
            conn.execute("UPDATE clips SET overlap_info=?, reuse_note=? WHERE id=?",
                         (overlap_info, reuse_note, clip_id))
    sync_workbook()
    with get_conn() as conn:
        return dict(conn.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone())


def detect_candidates(req: CandidatesRequest) -> dict:
    """Detect moments, apply strict genre threshold gate, store rejected scores without rendering."""
    with get_conn() as conn:
        src = conn.execute("SELECT * FROM sources WHERE id=?", (req.source_id,)).fetchone()
        proj = conn.execute("SELECT * FROM projects WHERE id=?", (req.project_id,)).fetchone()
    if not src or not proj:
        raise ValueError("Source or project not found")
    if proj["mode"] == "manual":
        raise ValueError("AI moment detection is disabled in Manual mode — switch to Semi-Auto or Auto")
    ownership = json.loads(proj["field_ownership_json"] or "{}") if proj["mode"] == "semi_auto" else {}
    if ownership.get("moment_detection") == "user":
        raise ValueError("Moment detection is assigned to the user in this Semi-Auto project")
    transcript = transcribe_source(req.source_id)
    words = transcript["words"]
    duration = src["duration_sec"] or probe_source(req.source_id)["duration_sec"]
    moments = detect_moments(
        words, req.target_duration_sec, req.max_candidates, duration,
        min_duration=getattr(req, "min_duration_sec", 20.0),
        max_duration=getattr(req, "max_duration_sec", 60.0),
        end_pad_sec=getattr(req, "end_pad_sec", 1.2),
        allow_overlap=getattr(req, "allow_overlap", True),
        max_overlap_ratio=getattr(req, "max_overlap_ratio", 0.35),
    )

    allowed = json.loads(proj["allowed_genres_json"] or "[]")
    min_conf = float(proj["min_confidence_pct"] or 0.0)
    exec_id = uuid.uuid4().hex[:12]
    started = now_iso()
    accepted, rejected = 0, 0
    with get_conn() as conn:
        for m in moments:
            auto_genre = ownership.get("genre_classification", "ai") == "ai"
            ranked = score_genres(m["text"]) if auto_genre else []
            top = ranked[0] if ranked else {"genre": None, "confidence": None}
            genre, conf = top["genre"], (float(top["confidence"]) if top["confidence"] is not None else None)
            passes = True
            reason = None
            gate_status = "accepted" if auto_genre else "pending_user"
            if auto_genre and allowed and (genre not in allowed or conf < min_conf):
                passes = False
                gate_status = "rejected_threshold"
                reason = (f"Genre '{genre}' not in allowed_genres or "
                          f"confidence {conf:.1f}% < {min_conf:.1f}%")
            quality = {
                "cue_score": m["cue_score"],
                "audio_quality": "N/A (not rendered)",
                "genre_ranking": ranked[:3],
            }
            cur = conn.execute("""
                INSERT INTO candidates(source_id,start_sec,end_sec,predicted_genre,
                                       genre_confidence,quality_json,gate_status,reject_reason,created_at)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, (req.source_id, m["start_sec"], m["end_sec"], genre, conf,
                  jdump(quality), gate_status, reason, now_iso()))
            cand_id = cur.lastrowid
            overlap_info, reuse_note = _overlap_meta(
                conn, table="candidates", source_id=req.source_id,
                start=m["start_sec"], end=m["end_sec"], exclude_id=cand_id)
            if overlap_info:
                conn.execute("UPDATE candidates SET overlap_info=?, reuse_note=? WHERE id=?",
                             (overlap_info, reuse_note, cand_id))
            if passes:
                accepted += 1
            else:
                rejected += 1
        conn.execute("""
            INSERT INTO automation_runs(execution_id,project_id,start_time,end_time,source_id,mode,
                                        clips_created,skipped_by_threshold,failures_json)
            VALUES (?,?,?,?,?,?,?,?,'[]')
        """, (exec_id, req.project_id, started, now_iso(), req.source_id,
              proj["mode"], accepted, rejected))
        rows = conn.execute(
            "SELECT * FROM candidates WHERE source_id=? ORDER BY id DESC LIMIT ?",
            (req.source_id, req.max_candidates),
        ).fetchall()
    sync_workbook()
    return {"execution_id": exec_id, "transcript_words": len(words),
            "accepted": accepted, "rejected_by_threshold": rejected,
            "candidates": [dict(r) for r in rows]}
