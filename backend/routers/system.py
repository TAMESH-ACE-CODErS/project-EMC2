"""Health, kill switch, temp-space badge, and cleanup endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import __version__
from ..analytics.retention import clean_temp, tmp_usage
from ..config import ffmpeg_bin, ffprobe_bin
from ..db import get_setting, is_kill_switch_active, set_setting
from ..intelligence.transcribe import model_info
from ..models import KillSwitchIn
from ..publishing.oauth import oauth_configured

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health():
    return {
        "status": "ok",
        "version": __version__,
        "python": __import__("sys").version.split()[0],
        "ffmpeg": bool(ffmpeg_bin()),
        "ffprobe": bool(ffprobe_bin()),
        "whisper_model": model_info(),
        "kill_switch": is_kill_switch_active(),
        "tmp_usage": tmp_usage(),
        "oauth_configured": oauth_configured(),
    }


@router.post("/system/kill-switch")
def kill_switch(body: KillSwitchIn):
    set_setting("kill_switch", bool(body.active))
    return {"active": is_kill_switch_active(),
            "message": "PAUSE ALL engaged" if body.active else "PAUSE ALL released"}


@router.get("/system/temp")
def temp_status():
    return tmp_usage()


@router.post("/system/clean-temp")
def clean(dry_run: bool = True, max_age_hours: float = 0.0):
    if is_kill_switch_active():
        raise HTTPException(423, "Global kill switch active — cleanup blocked")
    return clean_temp(dry_run=dry_run, max_age_hours=max_age_hours)
