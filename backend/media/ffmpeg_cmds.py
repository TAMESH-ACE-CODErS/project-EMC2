"""Pure FFmpeg command builders (list arguments, no shell quoting issues)."""

from __future__ import annotations

from pathlib import Path

ASPECT_SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}


def _size_for(aspect: str) -> tuple[int, int]:
    return ASPECT_SIZES.get(aspect, (1080, 1920))


def trim_render_cmd(
    ffmpeg: str,
    src: str | Path,
    start: float,
    duration: float,
    out: str | Path,
    aspect: str = "9:16",
    crop_mode: str = "blurred_bg",
    offset_x: int = 0,
    offset_y: int = 0,
    normalize_audio: bool = True,
    loudnorm_params: str | None = None,
    captions_rel: str | None = None,
    watermark_rel: str | None = None,
    watermark_opts: dict | None = None,
    remove_silence: bool = False,
) -> list[str]:
    """Build full single-pass trim + reframe + captions + watermark + audio command."""
    w, h = _size_for(aspect)
    vf_parts: list[str] = []
    fc_parts: list[str] = []

    if crop_mode == "blurred_bg":
        fc_parts.append(
            f"[0:v]split=2[bg][fg];"
            f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},boxblur=20:2,eq=brightness=-0.08[blurred];"
            f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[front];"
            f"[blurred][front]overlay=(W-w)/2:(H-h)/2:shortest=1[vbase]"
        )
    elif crop_mode == "letterbox":
        fc_parts.append(
            f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black[vbase]"
        )
    else:  # center_crop (with manual offset override)
        ox = f"x={offset_x}" if offset_x else "x=(iw-ow)/2"
        oy = f"y={offset_y}" if offset_y else "y=(ih-oh)/2"
        fc_parts.append(
            f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h}:{ox}:{oy}[vbase]"
        )

    current = "vbase"
    if captions_rel:
        safe = captions_rel.replace("\\", "/")
        fc_parts.append(f"[{current}]ass='{safe}'[vcaps]")
        current = "vcaps"

    inputs: list[str] = [ffmpeg, "-y", "-ss", f"{start:.3f}", "-i", str(src)]
    if watermark_rel and watermark_opts:
        inputs = _append_watermark_inputs(inputs, w, h, watermark_rel, watermark_opts)
        wm_chain, current = _watermark_filter(watermark_opts, current, w, h)
        fc_parts.append(wm_chain)

    if fc_parts:
        vf_args = ["-filter_complex", ";".join(fc_parts),
                   "-map", f"[{current}]", "-map", "0:a:0?"]
    else:
        vf_args = ["-map", "0:v:0", "-map", "0:a:0?"]

    audio_parts: list[str] = []
    if remove_silence:
        audio_parts.append("silenceremove=start_periods=1:start_silence=0.4:start_threshold=-35dB")
    if normalize_audio:
        if loudnorm_params:
            audio_parts.append(f"loudnorm=I=-14:TP=-1.5:LRA=11:{loudnorm_params}")
        else:
            audio_parts.append("loudnorm=I=-14:TP=-1.5:LRA=11")
    af_args = ["-af", ",".join(audio_parts)] if audio_parts else []

    return (
        inputs
        + ["-t", f"{duration:.3f}"]
        + vf_args
        + af_args
        + [
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", str(out),
        ]
    )


def watermark_xy(
    width: int, height: int, wm_w: int, wm_h: int, position: str, margin: int
) -> tuple[int, int]:
    positions = {
        "top_left": (margin, margin),
        "top_right": (width - wm_w - margin, margin),
        "top_center": ((width - wm_w) // 2, margin),
        "bottom_left": (margin, height - wm_h - margin),
        "bottom_right": (width - wm_w - margin, height - wm_h - margin),
        "bottom_center": ((width - wm_w) // 2, height - wm_h - margin),
        "center": ((width - wm_w) // 2, (height - wm_h) // 2),
    }
    return positions.get(position, positions["top_right"])


def _append_watermark_inputs(
    inputs: list[str], w: int, h: int, watermark_rel: str, opts: dict
) -> list[str]:
    animation = opts.get("animation", "fade")
    every = max(float(opts.get("every_sec", 20.0)), 1.0)
    if animation == "fade":
        inputs += ["-loop", "1", "-framerate", "30", "-t", f"{every:.3f}", "-i", watermark_rel]
        inputs += ["-f", "lavfi", "-t", f"{every:.3f}", "-i",
                   f"color=c=black@0.0:s={w}x{h}:r=30"]
    else:
        inputs += ["-loop", "1", "-framerate", "30", "-i", watermark_rel]
    return inputs


def _watermark_filter(opts: dict, current: str, w: int, h: int) -> tuple[str, str]:
    animation = opts.get("animation", "fade")
    opacity = max(0.0, min(1.0, float(opts.get("opacity_pct", 85)) / 100.0))
    show = max(0.2, float(opts.get("show_sec", 4.0)))
    every = max(show, float(opts.get("every_sec", 20.0)))
    start = max(0.0, float(opts.get("start_sec", 0.0)))
    end = opts.get("end_sec")
    pos = opts.get("position", "top_right")
    margin = int(opts.get("margin_px", margin_default(opts.get("aspect", "9:16"))))
    wm_w = int(opts.get("wm_w", 260))
    wm_h = int(opts.get("wm_h", 80))
    x, y = watermark_xy(w, h, wm_w, wm_h, pos, margin)

    window = f"between(t,{start:.3f},{float(end):.3f})" if end is not None else f"gte(t,{start:.3f})"

    if animation == "fade":
        fade_out_st = max(0.0, show - 0.3)
        chain = (
            f"[2:v]format=rgba[wmc];"
            f"[wmc][1:v]overlay=(W-w)/2:(H-h)/2:shortest=1,format=rgba,"
            f"fade=t=in:st=0:d=0.3:alpha=1,"
            f"fade=t=out:st={fade_out_st:.3f}:d=0.3:alpha=1[wmanim];"
            f"[{current}][wmanim]overlay=x={x}:y={y}:shortest=0:eof_action=repeat:"
            f"enable='{window}'[vout]"
        )
    else:
        chain = (
            f"[1:v]format=rgba,colorchannelmixer=aa={opacity:.3f}[wmstatic];"
            f"[{current}][wmstatic]overlay=x={x}:y={y}:shortest=0:eof_action=repeat:"
            f"enable='between(mod(t,{every:.3f}),0,{show:.3f})*{window}'[vout]"
        )
    return chain, "vout"


def margin_default(aspect: str) -> int:
    return 54 if aspect == "9:16" else 48


def captions_burn_cmd(ffmpeg: str, clip: str | Path, ass_rel: str, out: str | Path) -> list[str]:
    return [
        ffmpeg, "-y", "-i", str(clip),
        "-vf", f"ass='{ass_rel.replace(chr(92), '/')}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-c:a", "copy", str(out),
    ]


def slide_segment_cmd(
    ffmpeg: str,
    slide: str | Path,
    duration: float,
    out: str | Path,
    aspect: str = "9:16",
    voiceover: str | Path | None = None,
    zoom: bool = True,
) -> list[str]:
    w, h = _size_for(aspect)
    audio = ["-i", str(voiceover)] if voiceover else [
        "-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=r=48000:cl=stereo"
    ]
    vf = [f"scale={w}:{h}", f"fade=t=in:st=0:d=0.3",
          f"fade=t=out:st={max(0.0, duration - 0.3):.3f}:d=0.3"]
    if zoom:
        vf.append(f"zoompan=z='min(zoom+0.0004,1.05)':d=1:s={w}x{h}:fps=30")
    return [
        ffmpeg, "-y", "-loop", "1", "-framerate", "30", "-t", f"{duration:.3f}",
        "-i", str(slide), *audio,
        "-vf", ",".join(vf),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest", str(out),
    ]


def outro_endcard_cmd(
    ffmpeg: str,
    audio: str | Path,
    duration: float,
    out: str | Path,
    aspect: str = "9:16",
) -> list[str]:
    """Dark studio end-card (palette bg) that plays the outro voiceover."""
    w, h = _size_for(aspect)
    return [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", f"color=c=0x0B0D10:s={w}x{h}:r=30",
        "-i", str(audio),
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest", str(out),
    ]


def concat_demuxer_cmd(ffmpeg: str, list_file: str | Path, out: str | Path) -> list[str]:
    return [
        ffmpeg, "-y", "-f", "concat", "-safe", "0",
        "-i", str(list_file), "-c", "copy", "-movflags", "+faststart", str(out),
    ]


def concat_filter_cmd(ffmpeg: str, segments: list[str | Path], out: str | Path) -> list[str]:
    cmd = [ffmpeg, "-y"]
    for seg in segments:
        cmd += ["-i", str(seg)]
    parts = []
    for i in range(len(segments)):
        parts.append(f"[{i}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[a{i}];")
    for i in range(len(segments)):
        parts.append(f"[{i}:v][a{i}]")
    parts.append(f"concat=n={len(segments)}:v=1:a=1[v][a]")
    return cmd + [
        "-filter_complex", "".join(parts), "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", str(out),
    ]


def normalize_segment_cmd(ffmpeg: str, src: str | Path, out: str | Path, aspect: str) -> list[str]:
    w, h = _size_for(aspect)
    return [
        ffmpeg, "-y", "-i", str(src),
        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
               f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(out),
    ]


def silencedetect_cmd(ffmpeg: str, src: str | Path) -> list[str]:
    return [ffmpeg, "-i", str(src), "-af", "silencedetect=noise=-35dB:d=0.4", "-f", "null", "-"]


def loudnorm_measure_cmd(ffmpeg: str, src: str | Path) -> list[str]:
    return [ffmpeg, "-i", str(src), "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"]


def loudnorm_apply_cmd(ffmpeg: str, src: str | Path, out: str | Path, measured: dict) -> list[str]:
    params = (
        f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true:print_format=summary"
    )
    return [
        ffmpeg, "-y", "-i", str(src), "-af",
        f"loudnorm=I=-14:TP=-1.5:LRA=11:{params}",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(out),
    ]


def astats_cmd(ffmpeg: str, src: str | Path) -> list[str]:
    return [ffmpeg, "-i", str(src), "-af",
            "volumedetect,astats=metadata=1:reset=0", "-f", "null", "-"]


def framemd5_cmd(ffmpeg: str, src: str | Path) -> list[str]:
    return [ffmpeg, "-i", str(src), "-vf", "fps=1,scale=32:18,format=gray", "-f", "framemd5", "-"]


def thumbnail_cmd(ffmpeg: str, src: str | Path, at_sec: float, out: str | Path) -> list[str]:
    return [
        ffmpeg, "-y", "-ss", f"{max(0.0, at_sec):.3f}", "-i", str(src),
        "-frames:v", "1", "-q:v", "2", str(out),
    ]


def probe_cmd(ffprobe: str, src: str | Path) -> list[str]:
    return [
        ffprobe, "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(src),
    ]


def frame_grab_cmd(ffmpeg: str, src: str | Path, at_sec: float, out: str | Path) -> list[str]:
    return [
        ffmpeg, "-y", "-ss", f"{max(0.0, at_sec):.3f}", "-i", str(src),
        "-frames:v", "1", str(out),
    ]
