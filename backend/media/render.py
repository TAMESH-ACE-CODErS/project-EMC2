"""Subprocess execution for ffmpeg/ffprobe with kill-switch cancellation."""

from __future__ import annotations

import logging
import re
import subprocess
import threading
from pathlib import Path
from typing import Callable

from ..config import ffmpeg_bin, ffprobe_bin
from ..db import is_kill_switch_active

log = logging.getLogger("emc2.render")

_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")


class RenderError(RuntimeError):
    pass


class CancelledError(RuntimeError):
    pass


def binary(kind: str = "ffmpeg") -> str:
    path = ffmpeg_bin() if kind == "ffmpeg" else ffprobe_bin()
    if not path:
        raise RenderError(
            f"{kind} not found. Run start_emc2.ps1 to bootstrap FFmpeg into tools/ffmpeg/bin, "
            f"or add {kind} to PATH."
        )
    return path


def run_cmd(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    timeout: float | None = 7200,
    progress: Callable[[float], None] | None = None,
    total_duration: float | None = None,
    check_kill_switch: bool = True,
) -> tuple[str, str, int]:
    """Run a command, streaming stderr for progress. Returns (stdout, stderr, returncode)."""
    if check_kill_switch and is_kill_switch_active():
        raise CancelledError("Global kill switch is active — operation blocked.")
    cmd_str = " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd)
    log.info("RUN %s", cmd_str)
    proc = subprocess.Popen(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW if __import__("os").name == "nt" else 0,
    )
    out_lines: list[str] = []
    err_lines: list[str] = []
    assert proc.stderr is not None and proc.stdout is not None
    # Drain stdout concurrently: Windows pipes have a small (~4 KB) buffer and reading
    # stderr only can deadlock when ffprobe/ffmpeg writes more than that to stdout.
    stdout_holder: list[str] = []
    stdout_thread = threading.Thread(target=lambda: stdout_holder.append(proc.stdout.read()),
                                     daemon=True)
    stdout_thread.start()
    for line in proc.stderr:
        err_lines.append(line)
        if progress and total_duration and total_duration > 0:
            m = _TIME_RE.search(line)
            if m:
                secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
                try:
                    progress(min(100.0, secs / total_duration * 100.0))
                except Exception:
                    pass
        if check_kill_switch and is_kill_switch_active():
            proc.kill()
            proc.wait()
            raise CancelledError("Global kill switch activated during render.")
    stdout_thread.join(timeout=timeout)
    stdout = stdout_holder[0] if stdout_holder else ""
    proc.wait(timeout=timeout)
    if proc.returncode != 0:
        log.error("CMD FAILED (%s): %s", proc.returncode, "".join(err_lines)[-2000:])
    return stdout, "".join(err_lines), proc.returncode


def run_ffmpeg(cmd: list[str], **kwargs) -> tuple[str, str, int]:
    return run_cmd(cmd, **kwargs)


def probe(src: str | Path) -> dict:
    from .ffmpeg_cmds import probe_cmd

    stdout, stderr, code = run_cmd(probe_cmd(binary("ffprobe"), src), check_kill_switch=False)
    if code != 0:
        raise RenderError(f"ffprobe failed: {stderr[-800:]}")
    import json

    return json.loads(stdout)
