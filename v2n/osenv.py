"""The few things that differ between macOS, Windows and Linux."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
FFMPEG_HINT = ("winget install Gyan.FFmpeg（装完要重新打开窗口）" if WINDOWS
               else "brew install ffmpeg" if MAC else "用系统的包管理器安装 ffmpeg")

# Extra subprocess arguments: on Windows a console tool started from a window app would
# otherwise flash a black console each time.
QUIET = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if WINDOWS else {}


def utf8_output() -> None:
    """Chinese Windows consoles default to GBK, which can't print ✅ or ▶ and would crash."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def python() -> str:
    """The console interpreter, even when the window itself runs under pythonw.exe."""
    exe = Path(sys.executable)
    if WINDOWS and exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))
    return str(exe)


def stop_tree(process: subprocess.Popen) -> None:
    """Stop a job and the programs it started (ffmpeg, the v2n.py step of a URL import)."""
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       check=False, capture_output=True, **QUIET)
    else:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)


def open_path(path: Path) -> None:
    if WINDOWS:
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.run(["open" if MAC else "xdg-open", str(path)], check=False)


def reveal(path: Path) -> None:
    """Show a file selected in Finder / File Explorer."""
    if MAC:
        subprocess.run(["open", "-R", str(path)], check=False)
    elif WINDOWS:
        subprocess.run(f'explorer /select,"{path}"', check=False)
    else:
        open_path(path if path.is_dir() else path.parent)
