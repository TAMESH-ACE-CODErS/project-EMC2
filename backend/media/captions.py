"""Word-level transcript JSON -> burn-in ready SubRip/Advanced SubStation Alpha (.ass)."""

from __future__ import annotations

from pathlib import Path


def _ass_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int((sec - int(sec)) * 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape(text: str) -> str:
    return (text.replace("\\", r"\\").replace("{", r"\{")
            .replace("}", r"\}").replace("\n", r"\N"))


def write_ass(
    words: list[dict],
    out: str | Path,
    *,
    width: int = 1080,
    height: int = 1920,
    max_words_per_line: int = 6,
    font: str = "DejaVu Sans",
    font_size: int = 58,
    primary: str = "&H00F8F8F8",
    accent: str = "&H0027A2C9",  # BGR for #C9A227 gold
) -> Path:
    """Group word timings into short caption lines and write an .ass file."""
    words = sorted([w for w in words if w.get("text", "").strip()],
                   key=lambda w: float(w.get("start", 0)))
    lines: list[tuple[float, float, str]] = []
    buf: list[dict] = []

    def flush() -> None:
        if not buf:
            return
        text = " ".join(str(w.get("text", "")).strip() for w in buf).strip()
        if text:
            lines.append((float(buf[0].get("start", 0)),
                          float(buf[-1].get("end", 0)), text))
        buf.clear()

    for w in words:
        if buf and (len(buf) >= max_words_per_line
                    or float(w.get("start", 0)) - float(buf[-1].get("end", 0)) > 1.2):
            flush()
        buf.append(w)
    flush()

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{font_size},{primary},{accent},&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,1,2,60,60,180,1
Style: Highlight,{font},{font_size},{accent},{primary},&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,1,2,60,60,180,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = "".join(
        f"Dialogue: 0,{_ass_time(st)},{_ass_time(en)},Default,,0,0,0,,{_escape(txt)}\n"
        for st, en, txt in lines
    )
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(header + events, encoding="utf-8")
    return out_path
