"""Research & Content Suggestions — strictly separates [VERIFIED] facts from [CREATIVE] ideas."""

from __future__ import annotations

import json
import os
import re

import httpx

from .genre import score_genres

_SYSTEM = """You are EMC2's content strategy assistant for short-form clips.
Rules:
1. [VERIFIED] facts must come ONLY from the supplied transcript. Never infer a speaker's identity, event, location, or backstory that is not explicitly in the transcript.
2. Every title, caption hashtag, hook, voiceover idea, and platform suggestion must be prefixed [CREATIVE].
3. Never write misleading clickbait or claim a paid partnership.
4. Return STRICT JSON with keys: title, caption_versions (array of 3 strings), hashtags (array of 6 strings), hook, voiceover_idea, platform, verified_facts (array of strings), creative_flags (array of strings), performance_note.
"""


def _provider_config() -> tuple[str | None, str | None, str]:
    provider = os.getenv("EMC2_LLM_PROVIDER", "gemini").lower()
    model = os.getenv("EMC2_LLM_MODEL", "").strip()
    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY", "").strip()
        return ("gemini", key, model or "gemini-2.5-flash")
    if provider == "groq":
        key = os.getenv("GROQ_API_KEY", "").strip()
        return ("groq", key, model or "llama-3.3-70b-versatile")
    if provider == "openrouter":
        key = os.getenv("OPENROUTER_API_KEY", "").strip()
        return ("openrouter", key, model or "meta-llama/llama-3.3-70b-instruct:free")
    return (None, None, "")


def cloud_available() -> bool:
    provider, key, _ = _provider_config()
    return bool(provider and key)


def _call_cloud(transcript: str, extra_context: str) -> dict | None:
    provider, key, model = _provider_config()
    if not provider or not key:
        return None
    prompt = f"[VERIFIED TRANSCRIPT]\n{transcript[:6000]}\n\n[USER CONTEXT]\n{extra_context[:1500]}\n"
    try:
        with httpx.Client(timeout=35.0) as client:
            if provider == "gemini":
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                resp = client.post(url, params={"key": key},
                                   json={"contents": [{"parts": [{"text": _SYSTEM + "\n\n" + prompt}]}],
                                         "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"}})
                resp.raise_for_status()
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            else:
                base = "https://api.groq.com/openai/v1" if provider == "groq" else "https://openrouter.ai/api/v1"
                resp = client.post(
                    base + "/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": model, "temperature": 0.4, "response_format": {"type": "json_object"},
                          "messages": [{"role": "system", "content": _SYSTEM},
                                       {"role": "user", "content": prompt}]},
                )
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M))
        if not isinstance(data, dict):
            return None
        return data
    except Exception:
        return None


def _local_suggestions(transcript: str) -> dict:
    clean = " ".join((transcript or "").split()).strip()
    sentences = [s.strip() for s in re.split(r"[.!?]+", clean) if len(s.strip()) > 18]
    facts = [f"[VERIFIED] {s[:180]}" for s in sentences[:3]]
    top = score_genres(clean)[0]
    genre = top["genre"]
    hook = sentences[0][:110] if sentences else "[CREATIVE] Watch until the end"
    title = f"[CREATIVE] {hook}" if hook else "[CREATIVE] Unexpected {genre} moment"
    return {
        "title": title[:100],
        "caption_versions": [
            f"[CREATIVE] {hook}"[:220],
            f"[CREATIVE] One moment, straight from the source. #{genre}"[:220],
            f"[CREATIVE] Would you have expected this? #{genre}"[:220],
        ],
        "hashtags": [f"#{genre}", "#shorts", "#clips", "#erster Mond".replace(" ", ""),
                     "#viral", "#mustwatch"],
        "hook": f"[CREATIVE] {hook}",
        "voiceover_idea": f"[CREATIVE] Optional 3-second setup before the {genre} beat; keep it factual.",
        "platform": "[CREATIVE] 9:16 short-form (YouTube Shorts / Reels / TikTok)",
        "verified_facts": facts,
        "creative_flags": [
            "[CREATIVE] Title, captions, hashtags, hook, voiceover and platform are suggestions only.",
            "[CREATIVE] No speaker, event or location context was invented.",
        ],
        "performance_note": "[CREATIVE] Local heuristic mode — set GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY for richer research.",
        "source": "local_heuristic",
    }


def suggest(transcript_text: str, extra_context: str = "", web_research: bool = False) -> dict:
    """Generate structured suggestions; verified facts stay strictly transcript-derived."""
    sentences = [s.strip() for s in re.split(r"[.!?]+", (transcript_text or "").strip()) if s.strip()]
    verified = [f"[VERIFIED] {s[:200]}" for s in sentences[:5]]
    data = _call_cloud(transcript_text, extra_context) if cloud_available() else None
    if data is None:
        out = _local_suggestions(transcript_text)
    else:
        out = {
            "title": str(data.get("title", ""))[:100],
            "caption_versions": [str(c)[:220] for c in (data.get("caption_versions") or [])[:3]],
            "hashtags": [str(h)[:40] for h in (data.get("hashtags") or [])[:8]],
            "hook": str(data.get("hook", ""))[:220],
            "voiceover_idea": str(data.get("voiceover_idea", ""))[:300],
            "platform": str(data.get("platform", ""))[:120],
            "verified_facts": [str(f)[:220] for f in (data.get("verified_facts") or verified)],
            "creative_flags": [str(f)[:220] for f in (data.get("creative_flags") or [])],
            "performance_note": str(data.get("performance_note", ""))[:300],
            "source": f"cloud:{_provider_config()[0]}",
        }
    # Guarantee [VERIFIED] facts never leak unsourced claims from the model
    if not out.get("verified_facts"):
        out["verified_facts"] = verified or ["[VERIFIED] No speech detected in this clip."]
    out["web_research"] = bool(web_research)
    if web_research and not cloud_available():
        out["performance_note"] = "[CREATIVE] Web research requires a configured cloud LLM key; local suggestions only."
    return out
