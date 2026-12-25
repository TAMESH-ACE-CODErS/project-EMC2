"""Optional watermark rendering (Pillow RGBA PNG, SVG via resvg, live preview frame)."""

from __future__ import annotations

import colorsys
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..config import RESVG_DIR, TMP_WORK, resvg_bin
from .ffmpeg_cmds import ASPECT_SIZES, margin_default, watermark_xy
from .render import binary, run_ffmpeg
from .ffmpeg_cmds import frame_grab_cmd


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = (value or "#C9A227").lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    try:
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (201, 162, 39)


def load_font(size: int, name: str = "") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = []
    if name:
        candidates += [Path(name), Path("C:/Windows/Fonts") / name]
    candidates += [
        Path("C:/Windows/Fonts/segoeuib.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/consolab.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for path in candidates:
        try:
            if path.is_file():
                return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default()


def rasterize_svg(svg: str | Path, out: str | Path, size: int = 512) -> Path:
    """Rasterize SVG once to PNG using resvg (tiny single binary) when available."""
    exe = resvg_bin()
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if exe:
        cmd = [exe, "-w", str(size), "-h", str(size), str(svg), str(out_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0 and out_path.is_file():
            return out_path
    # Fallback: try cairosvg if installed by the user
    try:
        import cairosvg  # type: ignore

        cairosvg.svg2png(url=str(svg), write_to=str(out_path), output_width=size, output_height=size)
        return out_path
    except Exception as exc:
        raise RuntimeError(
            "SVG logo needs tools/resvg/resvg.exe (download from resvg releases) "
            "or the optional cairosvg package; PNG uploads work without either."
        ) from exc


def render_watermark_png(preset: dict) -> Path:
    """Build a single transparent RGBA PNG containing optional logo + text."""
    opacity = max(0.0, min(100.0, float(preset.get("opacity_pct", 85)))) / 100.0
    text = (preset.get("text") or "").strip()
    logo_path = preset.get("logo_path")
    font_size = int(preset.get("font_size", 42))
    color = hex_to_rgb(preset.get("color", "#C9A227"))
    font = load_font(font_size, preset.get("font", ""))

    text_w, text_h = 0, 0
    if text:
        probe_img = Image.new("RGBA", (8, 8))
        box = ImageDraw.Draw(probe_img).textbbox((0, 0), text, font=font)
        text_w, text_h = box[2] - box[0], box[3] - box[1]

    logo: Image.Image | None = None
    if logo_path and Path(logo_path).is_file():
        ext = Path(logo_path).suffix.lower()
        source = Path(logo_path)
        if ext == ".svg":
            converted = TMP_WORK / f"svg_{source.stem}.png"
            source = rasterize_svg(source, converted)
        logo = Image.open(source).convert("RGBA")
        max_logo_h = 120
        if logo.height > max_logo_h:
            ratio = max_logo_h / logo.height
            logo = logo.resize((int(logo.width * ratio), max_logo_h), Image.Resampling.LANCZOS)

    logo_w, logo_h = logo.size if logo else (0, 0)
    pad = 16
    w = max(40, max(logo_w, text_w) + pad * 2)
    h = max(30, logo_h + (text_h + 12 if text else 0) + pad * 2)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = pad
    if logo is not None:
        canvas.alpha_composite(logo, ((w - logo_w) // 2, y))
        y += logo_h + 12
    if text:
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text(
            ((w - text_w) // 2, y), text, font=font,
            fill=(*color, int(255 * opacity)),
        )
        canvas = Image.alpha_composite(canvas, layer)

    if logo is not None:
        alpha = canvas.getchannel("A").point(lambda a: int(a * opacity))
        canvas.putalpha(alpha)

    out = TMP_WORK / "renders" / "watermark.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


def compose_preview_frame(
    src: str | Path | None,
    time_sec: float,
    preset: dict,
    aspect: str = "9:16",
) -> Path:
    """Render an actual video frame (or neutral studio plate) with optional watermark overlay."""
    w, h = ASPECT_SIZES.get(aspect, (1080, 1920))
    if src and Path(src).is_file():
        frame_path = TMP_WORK / "renders" / "preview_frame.png"
        frame_path.parent.mkdir(parents=True, exist_ok=True)
        _, stderr, code = run_ffmpeg(frame_grab_cmd(binary(), src, time_sec, frame_path))
        if code != 0:
            raise RuntimeError(f"Could not grab preview frame: {stderr[-400:]}")
        base = Image.open(frame_path).convert("RGBA")
        if base.size != (w, h):
            bg = base.resize((w, h), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(18))
            fg_ratio = min(w / base.width, h / base.height)
            fg = base.resize((int(base.width * fg_ratio), int(base.height * fg_ratio)),
                             Image.Resampling.LANCZOS)
            bg.paste(fg, ((w - fg.width) // 2, (h - fg.height) // 2))
            base = bg
    else:
        base = Image.new("RGBA", (w, h), (16, 19, 25, 255))
        d = ImageDraw.Draw(base)
        d.rectangle([0, 0, w, h], outline=(201, 162, 39, 60), width=2)
        d.text((w // 2, h // 2), "EMC² PREVIEW PLATE", font=load_font(36),
               fill=(201, 162, 39, 160), anchor="mm")

    wm_path = render_watermark_png(preset)
    if wm_path.is_file():
        wm = Image.open(wm_path).convert("RGBA")
        margin = int(preset.get("margin_px", margin_default(aspect)))
        x, y = watermark_xy(w, h, wm.width, wm.height,
                            preset.get("position", "top_right"), margin)
        base.alpha_composite(wm, (x, y))
        # Safe-margin guide (subtle gold hairline)
        guide = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(guide)
        m = int(preset.get("margin_px", margin_default(aspect)))
        gd.rectangle([m, m, w - m, h - m], outline=(201, 162, 39, 55), width=2)
        base = Image.alpha_composite(base, guide)

    out = TMP_WORK / "renders" / "watermark_preview.png"
    base.convert("RGB").save(out, quality=88)
    return out
