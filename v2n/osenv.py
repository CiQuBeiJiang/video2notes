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


def trash(path: Path) -> Path:
    """Move a file or folder to the Trash (macOS, Linux) or Recycle Bin (Windows), so a delete
    can be undone. Returns where it went (Windows: the original path, the Recycle Bin hides it)."""
    if WINDOWS:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                        ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                        ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

        FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT = 3, 0x40, 0x10, 0x4
        op = SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom=str(path) + "\0\0",
                             fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT)
        if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) or op.fAnyOperationsAborted:
            raise OSError(f"没能移到回收站：{path}")
        return path
    bin_dir = Path.home() / (".Trash" if MAC else ".local/share/Trash/files")
    bin_dir.mkdir(parents=True, exist_ok=True)
    target, n = bin_dir / path.name, 2
    while target.exists():
        target, n = bin_dir / f"{path.name} {n}", n + 1
    import shutil
    shutil.move(str(path), str(target))
    return target


def notify(title: str, body: str) -> None:
    """A system notification; best effort, silent if the system refuses."""
    try:
        if MAC:
            script = f"display notification {_applescript(body)} with title {_applescript(title)}"
            subprocess.run(["osascript", "-e", script], check=False, capture_output=True, timeout=5)
        elif WINDOWS:
            # Toast XML handed over through environment variables: no quoting of user text.
            ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
                  "ContentType=WindowsRuntime] > $null; "
                  "$x = [Windows.Data.Xml.Dom.XmlDocument]::new(); "
                  "$t = $x.CreateElement('text'); $t.InnerText = $env:KEKE_TITLE; "
                  "$b = $x.CreateElement('text'); $b.InnerText = $env:KEKE_BODY; "
                  "$x.LoadXml('<toast><visual><binding template=\"ToastGeneric\"/></visual></toast>'); "
                  "$n = $x.SelectSingleNode('//binding'); $n.AppendChild($x.ImportNode($t, $true)) > $null; "
                  "$n.AppendChild($x.ImportNode($b, $true)) > $null; "
                  "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
                  r"'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe')"
                  ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")
            env = {**os.environ, "KEKE_TITLE": title, "KEKE_BODY": body}
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env,
                           check=False, capture_output=True, timeout=15, **QUIET)
        else:
            subprocess.run(["notify-send", title, body], check=False, capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def _applescript(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
