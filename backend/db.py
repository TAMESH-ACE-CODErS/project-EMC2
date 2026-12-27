"""SQLite persistence layer (WAL mode, single file, zero external DB server)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import DB_PATH, ensure_dirs


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def jdump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def jload(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'semi_auto' CHECK(mode IN ('manual','semi_auto','auto')),
    field_ownership_json TEXT NOT NULL DEFAULT '{}',
    allowed_genres_json TEXT NOT NULL DEFAULT '[]',
    min_confidence_pct REAL NOT NULL DEFAULT 50.0,
    auto_transcribe INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('url','local')),
    source_name TEXT NOT NULL,
    source_id TEXT,
    url TEXT,
    file_path TEXT,
    duration_sec REAL,
    width INTEGER,
    height INTEGER,
    fps REAL,
    rights_confirmed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transcripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    language TEXT,
    model_version TEXT,
    words_json TEXT NOT NULL DEFAULT '[]',
    segments_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    predicted_genre TEXT,
    genre_confidence REAL,
    quality_json TEXT NOT NULL DEFAULT '{}',
    gate_status TEXT NOT NULL DEFAULT 'accepted',
    reject_reason TEXT,
    overlap_info TEXT,
    reuse_note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seed TEXT NOT NULL UNIQUE,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    filename TEXT NOT NULL,
    output_path TEXT NOT NULL,
    thumb_path TEXT,
    ass_path TEXT,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    duration_sec REAL NOT NULL,
    aspect_ratio TEXT NOT NULL DEFAULT '9:16',
    crop_mode TEXT NOT NULL DEFAULT 'blurred_bg',
    crop_offset_json TEXT NOT NULL DEFAULT '{}',
    predicted_genre TEXT,
    genre_confidence REAL,
    confirmed_genre TEXT,
    audio_quality REAL,
    visual_quality REAL,
    boundary_quality REAL,
    context_completeness REAL,
    duplicate_score REAL,
    quality_overall REAL,
    captions_enabled INTEGER NOT NULL DEFAULT 0,
    watermark_preset_id INTEGER,
    audio_settings_json TEXT NOT NULL DEFAULT '{}',
    model_version TEXT,
    status TEXT NOT NULL DEFAULT 'created',
    overlap_info TEXT,
    reuse_note TEXT,
    target_channel TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watermark_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    logo_path TEXT,
    text TEXT NOT NULL DEFAULT '',
    font TEXT NOT NULL DEFAULT 'DejaVuSans-Bold.ttf',
    color TEXT NOT NULL DEFAULT '#C9A227',
    font_size INTEGER NOT NULL DEFAULT 42,
    opacity_pct INTEGER NOT NULL DEFAULT 85,
    position TEXT NOT NULL DEFAULT 'top_right',
    margin_px INTEGER NOT NULL DEFAULT 48,
    start_sec REAL NOT NULL DEFAULT 0,
    end_sec REAL,
    animation TEXT NOT NULL DEFAULT 'fade',
    show_sec REAL NOT NULL DEFAULT 4,
    every_sec REAL NOT NULL DEFAULT 20,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS compilations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    aspect TEXT NOT NULL DEFAULT '9:16',
    slide_sec REAL NOT NULL DEFAULT 2.0,
    voiceover_enabled INTEGER NOT NULL DEFAULT 0,
    output_path TEXT,
    status TEXT NOT NULL DEFAULT 'created',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS compilation_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compilation_id INTEGER NOT NULL REFERENCES compilations(id) ON DELETE CASCADE,
    item_type TEXT NOT NULL CHECK(item_type IN ('clip','slide')),
    clip_id INTEGER REFERENCES clips(id) ON DELETE SET NULL,
    label TEXT,
    order_index INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS publish_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    clip_id INTEGER REFERENCES clips(id) ON DELETE SET NULL,
    platform TEXT NOT NULL DEFAULT 'youtube',
    scheduled_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    retries INTEGER NOT NULL DEFAULT 0,
    remote_url TEXT,
    error TEXT,
    approval_required INTEGER NOT NULL DEFAULT 1,
    approved_by_user INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    publish_id INTEGER NOT NULL REFERENCES publish_queue(id) ON DELETE CASCADE,
    clip_id INTEGER REFERENCES clips(id) ON DELETE SET NULL,
    platform TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    views TEXT, likes TEXT, comments TEXT, shares TEXT,
    watch_time_sec TEXT, avg_view_duration_sec TEXT,
    retention_pct TEXT, subscriber_delta TEXT
);

CREATE TABLE IF NOT EXISTS ai_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clip_id INTEGER REFERENCES clips(id) ON DELETE SET NULL,
    source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    title TEXT, caption_versions_json TEXT, hashtags_json TEXT,
    hook TEXT, voiceover_idea TEXT, platform TEXT,
    verified_facts_json TEXT, creative_flags_json TEXT,
    user_decision TEXT NOT NULL DEFAULT 'pending',
    performance_note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS automation_settings (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    daily_target INTEGER NOT NULL DEFAULT 3,
    weekly_target INTEGER NOT NULL DEFAULT 15,
    monthly_target INTEGER NOT NULL DEFAULT 60,
    max_clips_per_day INTEGER NOT NULL DEFAULT 5,
    publish_windows_json TEXT NOT NULL DEFAULT '[]',
    platforms_json TEXT NOT NULL DEFAULT '["youtube"]',
    category_limits_json TEXT NOT NULL DEFAULT '{}',
    api_spend_cap_usd REAL NOT NULL DEFAULT 0.0,
    approval_threshold_pct REAL NOT NULL DEFAULT 75.0,
    duplicate_check_enabled INTEGER NOT NULL DEFAULT 1,
    max_failed_retries INTEGER NOT NULL DEFAULT 3,
    rights_confirmed INTEGER NOT NULL DEFAULT 0,
    paused INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS automation_runs (
    execution_id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    start_time TEXT NOT NULL,
    end_time TEXT,
    source_id INTEGER,
    mode TEXT,
    clips_created INTEGER NOT NULL DEFAULT 0,
    skipped_by_threshold INTEGER NOT NULL DEFAULT 0,
    failures_json TEXT NOT NULL DEFAULT '[]',
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS duplicate_hashes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clip_id INTEGER NOT NULL REFERENCES clips(id) ON DELETE CASCADE,
    hash_type TEXT NOT NULL,
    hash_value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS retention_policies (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    years INTEGER NOT NULL DEFAULT 0,
    months INTEGER NOT NULL DEFAULT 0,
    days INTEGER NOT NULL DEFAULT 0,
    hours INTEGER NOT NULL DEFAULT 0,
    minutes INTEGER NOT NULL DEFAULT 0,
    seconds INTEGER NOT NULL DEFAULT 0,
    total_seconds INTEGER NOT NULL DEFAULT 0,
    last_run_at TEXT
);

CREATE TABLE IF NOT EXISTS oauth_tokens (
    provider TEXT PRIMARY KEY,
    account_label TEXT,
    encrypted_blob TEXT NOT NULL,
    expires_at REAL,
    scopes TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_clips_project_date ON clips(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_clips_seed ON clips(seed);
CREATE INDEX IF NOT EXISTS idx_candidates_source_gate ON candidates(source_id, gate_status);
CREATE INDEX IF NOT EXISTS idx_publish_status_date ON publish_queue(status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_dup_hash ON duplicate_hashes(hash_value);
"""


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    ensure_dirs()
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    ensure_dirs()
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        # Migrate pre-existing DBs: per-project auto-transcribe preference.
        # Runs exactly once (the ALTER fails once the column exists).
        try:
            conn.execute(
                "ALTER TABLE projects ADD COLUMN auto_transcribe INTEGER NOT NULL DEFAULT 0"
            )
            # Default ON for existing Auto-mode projects, matching new-project behavior.
            conn.execute("UPDATE projects SET auto_transcribe=1 WHERE mode='auto'")
        except sqlite3.OperationalError:
            pass  # column already exists
        # Overlap tracking / reuse notes / channel routing (one column per ALTER).
        for table, col in (
            ("candidates", "overlap_info TEXT"),
            ("candidates", "reuse_note TEXT"),
            ("clips", "overlap_info TEXT"),
            ("clips", "reuse_note TEXT"),
            ("clips", "target_channel TEXT"),
            ("publish_queue", "description TEXT"),
        ):
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass  # column already exists
        conn.execute(
            "INSERT OR IGNORE INTO app_settings(key, value_json) VALUES ('kill_switch', 'false')"
        )
        # Seed reusable watermark presets (never forced onto clips)
        ts = now_iso()
        for name, text, pos in (
            ("None", "", "top_right"),
            ("Erster Mond", "ERSTER MOND", "top_right"),
        ):
            conn.execute(
                """INSERT OR IGNORE INTO watermark_presets
                   (name, text, position, created_at) VALUES (?,?,?,?)""",
                (name, text, pos, ts),
            )


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def get_setting(key: str, default: Any = None) -> Any:
    with get_conn() as conn:
        row = conn.execute("SELECT value_json FROM app_settings WHERE key=?", (key,)).fetchone()
    return jload(row["value_json"], default) if row else default


def set_setting(key: str, value: Any) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO app_settings(key,value_json) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
            (key, jdump(value)),
        )


def is_kill_switch_active() -> bool:
    from .config import KILL_SWITCH_ENV

    return bool(KILL_SWITCH_ENV or get_setting("kill_switch", False))
