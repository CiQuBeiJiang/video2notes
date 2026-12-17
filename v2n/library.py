"""Where notes live: one library folder, lesson folders named like the lesson, rename and delete.

New notes go to ~/Documents/课刻笔记/<lesson name>/ instead of next to each video, so a semester of
lessons stays in one place and survives moving the videos. A lesson that was made before keeps
its folder, and making it again reuses that folder (and its paid-for cache).
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from .osenv import trash

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "user_data" / "settings.json"
DEFAULT_LIBRARY = Path.home() / "Documents" / "课刻笔记"


def settings() -> dict:
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_settings(**changes) -> dict:
    data = {**settings(), **changes}
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def root() -> Path:
    raw = settings().get("library")
    return Path(raw).expanduser() if raw else DEFAULT_LIBRARY


def safe_name(text: str, fallback: str = "未命名课程") -> str:
    """A folder name that works on macOS and Windows: no / \\ : * ? " < > |, no trailing dot or
    space, not too long."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", text).strip().strip(".").strip()
    name = re.sub(r"\s+", " ", name)[:60].strip()
    if name.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                        *(f"LPT{i}" for i in range(1, 10))}:
        name += " 笔记"
    return name or fallback


def free_folder(parent: Path, name: str, keep: Path | None = None) -> Path:
    """parent/name, or parent/name 2, name 3 … when that folder is taken by something else."""
    candidate, n = parent / name, 2
    while candidate.exists() and (keep is None or candidate.resolve() != keep.resolve()):
        candidate, n = parent / f"{name} {n}", n + 1
    return candidate


def recorded_source(out: Path) -> tuple[str, str]:
    """(video path, source URL) recorded by the run that made these notes."""
    url = ""
    try:
        url = str(json.loads((out / "notes.json").read_text(encoding="utf-8")).get("source_url") or "")
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    try:
        runs = json.loads((out / "usage.json").read_text(encoding="utf-8")).get("runs") or []
        video = str((runs[-1].get("metadata") or {}).get("video") or "") if runs else ""
    except (OSError, json.JSONDecodeError, AttributeError):
        video = ""
    return video, url


def find_existing(folders: list[Path], *, video: Path | None = None, url: str = "") -> Path | None:
    """The folder of a lesson already made from this video or URL, so a re-run reuses its cache."""
    for out in folders:
        recorded_video, recorded_url = recorded_source(out)
        if url and recorded_url == url:
            return out
        if video is not None and recorded_video:
            try:
                if Path(recorded_video).expanduser().resolve() == video:
                    return out
            except OSError:
                continue
    return None


def new_folder(*, video: Path | None = None, title: str = "") -> Path:
    base = root()
    name = safe_name(video.stem if video is not None else title, "网页课程")
    return free_folder(base, name)


def rename(out: Path, title: str) -> Path:
    """Give a lesson a new title, and its folder the same name (within the same parent)."""
    title = title.strip()
    if not title:
        raise ValueError("名字不能为空")
    if len(title) > 80:
        raise ValueError("名字太长了，80 个字以内")
    path = out / "notes.json"
    notes = json.loads(path.read_text(encoding="utf-8"))
    old_title = str(notes.get("title") or "")
    notes["title"] = title
    path.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
    _retitle_rendered(out, old_title, title)
    target = free_folder(out.parent, safe_name(title), keep=out)
    if target.resolve() != out.resolve():
        if target.name.casefold() == out.name.casefold():  # only the letter case changed
            temp = out.with_name(out.name + f".renaming-{datetime.now():%H%M%S}")
            out.rename(temp)
            out = temp
        shutil.move(str(out), str(target))
        out = target
    return out


def _retitle_rendered(out: Path, old: str, new: str) -> None:
    """notes.md / notes.html show the title too; change it there without re-rendering."""
    from html import escape
    if not old:
        return
    md = out / "notes.md"
    if md.is_file():
        text = md.read_text(encoding="utf-8")
        md.write_text(text.replace(f"# {old}\n", f"# {new}\n", 1), encoding="utf-8")
    page = out / "notes.html"
    if page.is_file():
        text = page.read_text(encoding="utf-8")
        for a, b in ((f"<title>{escape(old)}", f"<title>{escape(new)}"),
                     (f"<h1>{escape(old)}</h1>", f"<h1>{escape(new)}</h1>")):
            text = text.replace(a, b, 1)
        page.write_text(text, encoding="utf-8")


def delete(out: Path) -> Path:
    """Move a lesson folder to the Trash / Recycle Bin (never a permanent delete)."""
    if not (out / "notes.json").is_file():
        raise ValueError("这个文件夹里没有笔记，不会删除")
    return trash(out)
