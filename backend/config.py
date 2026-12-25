"""Paths, environment loading, and external binary resolution."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
DATA = ROOT / "data"
EXPORTS = ROOT / "exports"
TMP_WORK = ROOT / "tmp_work"
ANALYTICS = ROOT / "analytics"
PRESETS = ROOT / "presets"
TOOLS = ROOT / "tools"
FFMPEG_DIR = TOOLS / "ffmpeg"
RESVG_DIR = TOOLS / "resvg"

DB_PATH = DATA / "emc2.db"
WORKBOOK_PATH = ANALYTICS / "emc2_tracker.xlsx"
TEMPLATE_WORKBOOK_PATH = ANALYTICS / "sample_tracker_template.xlsx"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader without extra dependencies."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv()


def ensure_dirs() -> None:
    for folder in (DATA, EXPORTS, TMP_WORK, ANALYTICS, PRESETS, TOOLS,
                   TMP_WORK / "downloads", TMP_WORK / "renders",
                   TMP_WORK / "slides", TMP_WORK / "logs", EXPORTS / "clips",
                   EXPORTS / "compilations", EXPORTS / "bundles"):
        folder.mkdir(parents=True, exist_ok=True)


def _resolve_binary(name: str, override: str | None, tool_subdir: Path) -> str | None:
    if override:
        candidate = Path(override)
        if candidate.is_file():
            return str(candidate)
    bundled = tool_subdir / "bin" / (name + (".exe" if os.name == "nt" else ""))
    if bundled.is_file():
        return str(bundled)
    bundled_alt = tool_subdir / (name + (".exe" if os.name == "nt" else ""))
    if bundled_alt.is_file():
        return str(bundled_alt)
    for nested in tool_subdir.glob("*/bin/" + name + (".exe" if os.name == "nt" else "")):
        if nested.is_file():
            return str(nested)
    return shutil.which(name)


def ffmpeg_bin() -> str | None:
    return _resolve_binary("ffmpeg", os.getenv("EMC2_FFMPEG"), FFMPEG_DIR)


def ffprobe_bin() -> str | None:
    return _resolve_binary("ffprobe", os.getenv("EMC2_FFPROBE"), FFMPEG_DIR)


def resvg_bin() -> str | None:
    return _resolve_binary("resvg", os.getenv("EMC2_RESVG"), RESVG_DIR)


def env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, ""))
    except ValueError:
        return default


def env_bool(key: str, default: bool = False) -> bool:
    value = os.getenv(key)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


HOST = os.getenv("EMC2_HOST", "127.0.0.1")
PORT = env_int("EMC2_PORT", 8000)
WHISPER_MODEL = os.getenv("EMC2_WHISPER_MODEL", "base")
WHISPER_COMPUTE = os.getenv("EMC2_WHISPER_COMPUTE", "int8")
WHISPER_DEVICE = os.getenv("EMC2_WHISPER_DEVICE", "cpu")
KILL_SWITCH_ENV = env_bool("EMC2_KILL_SWITCH", False)
