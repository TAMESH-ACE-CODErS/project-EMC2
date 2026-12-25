"""Research & Content Suggestions mode ([VERIFIED] facts vs [CREATIVE] ideas)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..db import get_conn, jdump, now_iso
from ..intelligence.research import cloud_available, suggest
from ..models import DecisionIn, ResearchIn

router = APIRouter(prefix="/api/research", tags=["research"])


@router.get("")
def list_suggestions(clip_id: int | None = None):
    with get_conn() as conn:
        if clip_id:
            rows = conn.execute("SELECT * FROM ai_suggestions WHERE clip_id=? ORDER BY id DESC",
                                (clip_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM ai_suggestions ORDER BY id DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]


@router.get("/status")
def status():
    return {"cloud_llm_available": cloud_available(),
            "note": "[VERIFIED] facts come only from transcript; everything else is [CREATIVE]."}


@router.post("")
def research(body: ResearchIn):
    transcript = body.transcript_text
    if not transcript and body.clip_id:
        with get_conn() as conn:
            c = conn.execute("SELECT * FROM clips WHERE id=?", (body.clip_id,)).fetchone()
            if c:
                t = conn.execute(
                    "SELECT words_json FROM transcripts WHERE source_id=? ORDER BY id DESC LIMIT 1",
                    (c["source_id"],),
                ).fetchone()
                if t:
                    import json

                    words = json.loads(t["words_json"])
                    transcript = " ".join(str(w.get("text", "")) for w in words
                                          if c["start_sec"] <= float(w.get("start", 0)) <= c["end_sec"])
    if not transcript and body.source_id:
        with get_conn() as conn:
            t = conn.execute(
                "SELECT words_json FROM transcripts WHERE source_id=? ORDER BY id DESC LIMIT 1",
                (body.source_id,),
            ).fetchone()
        if t:
            import json

            transcript = " ".join(str(w.get("text", "")) for w in json.loads(t["words_json"]))

    data = suggest(transcript, web_research=body.web_research)
    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO ai_suggestions(clip_id,source_id,title,caption_versions_json,
                                       hashtags_json,hook,voiceover_idea,platform,
                                       verified_facts_json,creative_flags_json,
                                       performance_note,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (body.clip_id, body.source_id, data["title"],
              jdump(data["caption_versions"]), jdump(data["hashtags"]),
              data["hook"], data["voiceover_idea"], data["platform"],
              jdump(data["verified_facts"]), jdump(data["creative_flags"]),
              data["performance_note"], now_iso()))
        sid = cur.lastrowid
    return {"id": sid, **data}


@router.patch("/{suggestion_id}/decision")
def set_decision(suggestion_id: int, body: DecisionIn | None = None, decision: str | None = None):
    """Accept a JSON body ``{"decision": "accepted"}``.

    A legacy ``?decision=accepted`` query parameter is still supported.
    """
    value = body.decision if body is not None else decision
    if value is None:
        raise HTTPException(422, "Missing 'decision' field — send JSON {\"decision\": \"accepted|rejected|edited|pending\"}")
    if value not in ("accepted", "rejected", "edited", "pending"):
        raise HTTPException(400, "Invalid decision — use accepted, rejected, edited or pending")
    with get_conn() as conn:
        row = conn.execute("SELECT id FROM ai_suggestions WHERE id=?", (suggestion_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Suggestion not found")
        conn.execute("UPDATE ai_suggestions SET user_decision=? WHERE id=?", (value, suggestion_id))
        row = conn.execute("SELECT * FROM ai_suggestions WHERE id=?", (suggestion_id,)).fetchone()
    return dict(row)
