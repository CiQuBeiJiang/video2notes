"""FFmpeg helpers: probe, extract audio, grab frames, cut clips."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .osenv import FFMPEG_HINT, QUIET


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **QUIET)


def check_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise SystemExit(f"找不到 {tool}，请先安装：{FFMPEG_HINT}")


def duration(video: Path) -> float:
    out = _run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "json", str(video),
    ]).stdout
    return float(json.loads(out)["format"]["duration"])


def extract_audio(video: Path, wav: Path) -> Path:
    """16 kHz mono WAV for Whisper."""
    wav.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(video),
          "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
    return wav


def grab_frame(video: Path, t: float, out: Path, width: int = 1280) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(t, 0):.2f}", "-i", str(video),
          "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-q:v", "3", str(out)])
    return out


def cut_audio(video: Path, start: float, end: float, out: Path) -> Path:
    """Cut a demo clip (AAC .m4a, with a short fade in/out)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    dur = max(end - start, 0.5)
    fade = min(0.3, dur / 4)
    _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(start, 0):.2f}", "-i", str(video),
          "-t", f"{dur:.2f}", "-vn", "-ac", "2", "-c:a", "aac", "-b:a", "160k",
          "-af", f"afade=t=in:d={fade:.2f},afade=t=out:st={dur - fade:.2f}:d={fade:.2f}",
          str(out)])
    return out


def fmt_ts(sec: float) -> str:
    sec = int(round(max(sec, 0)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
