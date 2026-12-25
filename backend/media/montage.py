"""Pillow countdown / intro / outro slides + FFmpeg montage assembly."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from ..config import TMP_WORK
from .ffmpeg_cmds import (
    ASPECT_SIZES,
    concat_demuxer_cmd,
    concat_filter_cmd,
    normalize_segment_cmd,
    slide_segment_cmd,
)
from .render import binary, run_ffmpeg
from .watermark import load_font


def make_slide(
    label: str,
    out: str | Path,
    aspect: str = "9:16",
    subtitle: str = "",
    accent: str = "#C9A227",
    big: bool = True,
) -> Path:
    """Create a crisp dark-first Erster Mond divider slide."""
    w, h = ASPECT_SIZES.get(aspect, (1080, 1920))
    img = Image.new("RGB", (w, h), (11, 13, 16))
    draw = ImageDraw.Draw(img)
    gold = tuple(int(accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))

    # Architectural double frame
    inset = int(min(w, h) * 0.055)
    draw.rectangle([inset, inset, w - inset, h - inset], outline=(*gold,), width=3)
    draw.rectangle([inset + 14, inset + 14, w - inset - 14, h - inset - 14],
                   outline=(46, 43, 32), width=1)
    draw.line([(inset + 40, h // 2 - 190), (w - inset - 40, h // 2 - 190)],
              fill=(*gold,), width=2)
    draw.line([(inset + 40, h // 2 + 210), (w - inset - 40, h // 2 + 210)],
              fill=(*gold,), width=2)

    size = int(min(w, h) * (0.30 if big else 0.11))
    font = load_font(size)
    draw.text((w // 2, h // 2 - 10), label, font=font, fill=(*gold,), anchor="mm")

    small = load_font(int(min(w, h) * 0.025))
    draw.text((w // 2, inset + 70), "ERSTER MOND  ·  EMC²", font=small,
              fill=(150, 154, 162), anchor="mm")
    if subtitle:
        draw.text((w // 2, h // 2 + 285), subtitle, font=load_font(int(min(w, h) * 0.035)),
                  fill=(215, 218, 224), anchor="mm")

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, quality=92)
    return out_path


def generate_countdown_slides(
    count: int,
    work_dir: Path,
    aspect: str = "9:16",
    slide_sec: float = 2.0,
    intro_text: str = "",
    outro_text: str = "",
    voiceover_enabled: bool = False,
) -> list[dict]:
    """Generate intro, #N..#1 countdown slides, and outro segment descriptors."""
    work_dir.mkdir(parents=True, exist_ok=True)
    segments: list[dict] = []
    order = 0

    import uuid

    token = uuid.uuid4().hex[:8]

    def slide(label: str, subtitle: str = "", big: bool = True) -> None:
        nonlocal order
        path = make_slide(label, work_dir / f"slide_{token}_{order:02d}.png",
                          aspect, subtitle, big=big)
        segments.append({"kind": "slide", "path": path, "duration": slide_sec,
                         "label": label, "order": order})
        order += 1

    if intro_text:
        slide(intro_text, "ERSTER MOND CLIPPING CONSOLE", big=False)
    for n in range(count, 0, -1):
        slide(f"#{n}", "MOMENT", big=True)
    if outro_text:
        slide(outro_text, "ERSTER MOND", big=False)

    if voiceover_enabled:
        try:
            import asyncio
            import edge_tts

            for seg in segments:
                voice = work_dir / f"voice_{seg['order']:02d}.mp3"
                text = seg["label"].replace("#", "Number ")
                asyncio.run(edge_tts.Communicate(text, "en-US-AndrewMultilingualNeural").save(str(voice)))
                seg["voiceover"] = voice
        except Exception:
            # Voiceover is strictly optional; silent slides keep the montage working.
            pass
    return segments


def build_montage(
    work_dir: Path,
    clip_paths: list[str | Path],
    out: str | Path,
    aspect: str = "9:16",
    slide_sec: float = 2.0,
    countdown: bool = True,
    intro_text: str = "",
    outro_text: str = "",
    voiceover_enabled: bool = False,
    ordered_segments: list[dict] | None = None,
) -> Path:
    """Build slide-to-clip montage with -c copy fast path and filter fallback."""
    work_dir.mkdir(parents=True, exist_ok=True)
    segments: list[dict] = []
    if ordered_segments is not None:
        segments = ordered_segments
    else:
        if intro_text:
            segments += generate_countdown_slides(
                0, work_dir / "slides", aspect, slide_sec, intro_text, "", voiceover_enabled
            )
        if countdown and clip_paths:
            segments += generate_countdown_slides(
                len(clip_paths), work_dir / "slides", aspect, slide_sec,
                "", "", voiceover_enabled
            )
        for clip in clip_paths:
            segments.append({"kind": "clip", "path": Path(clip)})
        if outro_text:
            segments += generate_countdown_slides(
                0, work_dir / "slides", aspect, slide_sec, "", outro_text, voiceover_enabled
            )

    normalized: list[Path] = []
    for idx, seg in enumerate(segments):
        dest = work_dir / f"seg_{idx:03d}.mp4"
        if seg["kind"] == "slide":
            cmd = slide_segment_cmd(
                binary(), seg["path"], float(seg.get("duration", slide_sec)), dest,
                aspect, seg.get("voiceover"),
            )
        else:
            cmd = normalize_segment_cmd(binary(), seg["path"], dest, aspect)
        _, stderr, code = run_ffmpeg(cmd)
        if code != 0:
            raise RuntimeError(f"Montage segment {idx} failed: {stderr[-600:]}")
        normalized.append(dest)

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_file = work_dir / "concat_list.txt"
    list_file.write_text(
        "".join(f"file '{p.as_posix()}'\n" for p in normalized), encoding="utf-8"
    )
    _, stderr, code = run_ffmpeg(concat_demuxer_cmd(binary(), list_file, out_path))
    if code != 0:
        _, stderr2, code2 = run_ffmpeg(concat_filter_cmd(binary(), normalized, out_path))
        if code2 != 0:
            raise RuntimeError(f"Montage concat failed: {stderr[-400:]} | {stderr2[-400:]}")
    return out_path
