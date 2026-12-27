"""Pydantic request/response models."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

Mode = Literal["manual", "semi_auto", "auto"]
Aspect = Literal["9:16", "1:1", "16:9"]
CropMode = Literal["blurred_bg", "center_crop", "letterbox"]


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    mode: Mode = "semi_auto"
    allowed_genres: list[str] = Field(default_factory=list)
    min_confidence_pct: float = 50.0
    auto_transcribe: bool | None = None  # None = derive from mode (auto -> ON)
    field_ownership: dict[str, str] = Field(default_factory=lambda: {
        "moment_detection": "ai",
        "genre_classification": "ai",
        "captions": "ai",
        "watermark_placement": "user",
        "publish_approval": "user",
    })


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    mode: Mode | None = None
    field_ownership: dict[str, str] | None = None
    allowed_genres: list[str] | None = None
    min_confidence_pct: float | None = None
    auto_transcribe: bool | None = None


class SourceCreate(BaseModel):
    project_id: int
    url: str


class RightsUpdate(BaseModel):
    rights_confirmed: bool


class ClipExportRequest(BaseModel):
    project_id: int
    source_id: int
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    aspect_ratio: Aspect = "9:16"
    crop_mode: CropMode = "blurred_bg"
    crop_offset_x: int = 0
    crop_offset_y: int = 0
    captions_enabled: bool = False
    watermark_preset_id: int | None = None
    watermark_enabled: bool = False
    normalize_audio: bool = True
    remove_silence: bool = False
    preset_name: str | None = None  # unused; reserved for future
    predicted_genre: str | None = None
    genre_confidence: float | None = None
    confirmed_genre: str | None = None
    pad_pre: float = 0.0
    pad_post: float = 0.0
    use_smart_boundaries: bool = False
    end_pad_sec: float = 1.2
    outro_template: Literal["none", "follow", "part2", "bio", "custom"] = "none"
    outro_text: str | None = None


class CandidatesRequest(BaseModel):
    source_id: int
    project_id: int
    target_duration_sec: float = 30.0
    min_duration_sec: float = 20.0
    max_duration_sec: float = 60.0
    max_candidates: int = 8
    end_pad_sec: float = 1.2
    allow_overlap: bool = True
    max_overlap_ratio: float = 0.35


class CandidateRange(BaseModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    predicted_genre: str | None = None


class CandidateBatchCreate(BaseModel):
    source_id: int
    project_id: int
    ranges: list[CandidateRange] = Field(min_length=1, max_length=50)


class CandidateBulkAction(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=300)
    action: Literal["accept", "reject"]


class CandidateExportBatch(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=50)
    project_id: int
    aspect_ratio: Aspect = "9:16"
    crop_mode: CropMode = "blurred_bg"
    captions_enabled: bool = False
    normalize_audio: bool = True
    use_smart_boundaries: bool = True
    end_pad_sec: float = 1.2


class BatchDownloadCreate(BaseModel):
    clip_ids: list[int] = Field(min_length=1, max_length=200)


class BatchDeleteCreate(BaseModel):
    clip_ids: list[int] = Field(min_length=1, max_length=200)
    dry_run: bool = False


class ClipUpdate(BaseModel):
    confirmed_genre: str | None = None
    status: str | None = None
    genre_confidence: float | None = None
    reuse_note: str | None = None
    target_channel: str | None = None


class WatermarkPresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    logo_path: str | None = None
    text: str = ""
    font: str = "DejaVuSans-Bold.ttf"
    color: str = "#C9A227"
    font_size: int = 42
    opacity_pct: int = Field(default=85, ge=0, le=100)
    position: str = "top_right"
    margin_px: int = 48
    start_sec: float = 0.0
    end_sec: float | None = None
    animation: Literal["static", "fade"] = "fade"
    show_sec: float = 4.0
    every_sec: float = 20.0


class WatermarkPreviewIn(BaseModel):
    source_id: int | None = None
    time_sec: float = 0.0
    aspect_ratio: Aspect = "9:16"
    preset: WatermarkPresetIn


class CompilationCreate(BaseModel):
    project_id: int
    title: str = "EMC2 Compilation"
    clip_ids: list[int] = Field(default_factory=list)
    aspect: Aspect = "9:16"
    slide_sec: float = 2.0
    countdown: bool = True
    intro_text: str = ""
    outro_text: str = ""
    voiceover_enabled: bool = False
    top_n: int = 0
    genre: str | None = None


class ResearchIn(BaseModel):
    clip_id: int | None = None
    source_id: int | None = None
    transcript_text: str = ""
    web_research: bool = False


class DecisionIn(BaseModel):
    decision: Literal["accepted", "rejected", "edited", "pending"]


class GuardrailsUpdate(BaseModel):
    daily_target: int | None = None
    weekly_target: int | None = None
    monthly_target: int | None = None
    max_clips_per_day: int | None = None
    publish_windows: list[str] | None = None
    platforms: list[str] | None = None
    category_limits: dict[str, int] | None = None
    api_spend_cap_usd: float | None = None
    approval_threshold_pct: float | None = None
    duplicate_check_enabled: bool | None = None
    max_failed_retries: int | None = None
    rights_confirmed: bool | None = None
    paused: bool | None = None


class RetentionUpdate(BaseModel):
    years: int = 0
    months: int = 0
    days: int = 0
    hours: int = 0
    minutes: int = 0
    seconds: int = 0


class QueuePublishIn(BaseModel):
    clip_id: int
    project_id: int
    platform: str = "youtube"
    scheduled_at: str | None = None
    title: str | None = None
    description: str | None = None
    approved: bool = False


class KillSwitchIn(BaseModel):
    active: bool
