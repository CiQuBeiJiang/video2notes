"""Dependency-free local web UI for launching and monitoring Video2Notes."""
from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import webbrowser
from collections import deque
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import library, study
from .osenv import MAC, QUIET, WINDOWS, notify, python, stop_tree, utf8_output

ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = ROOT / "web"
HISTORY = ROOT / "user_data" / "history.json"
STUDY = ROOT / "user_data" / "study.json"
STUDY_LOCK = threading.Lock()
# Windows takes these from the registry, where another program may have changed them; WebView2
# then refuses a stylesheet that isn't served as text/css.
for _type, _suffix in (("text/javascript", ".js"), ("text/css", ".css"), ("text/html", ".html"),
                       ("image/svg+xml", ".svg"), ("application/json", ".json")):
    mimetypes.add_type(_type, _suffix)
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"}


# ---- Lessons already turned into notes (the window's sidebar) ----

def _lesson_info(out: Path) -> dict | None:
    """Title, one-liner and counts from a finished output folder, or None if it has no notes."""
    notes_json = out / "notes.json"
    if not notes_json.is_file():
        return None
    try:
        notes = json.loads(notes_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    sections = notes.get("sections") or []
    fmts = [f for f in ("html", "md") if (out / f"notes.{f}").is_file()]
    thumbnail = next((str(s.get("frame")) for s in sections
                      if s.get("frame") and (out / str(s["frame"])).is_file()), None)
    source_type = str(notes.get("source_type") or "video")
    duration_seconds = max((float(s.get("end") or 0) for s in sections), default=0)
    evidence = (notes.get("quality") or {}).get("evidence") or {}
    video = _lesson_video(out)
    return {
        "out": str(out),
        "title": str(notes.get("title") or out.name.removesuffix("_notes")),
        "one_liner": str(notes.get("one_liner") or ""),
        "sections": len(sections),
        "chapters": len(notes.get("chapters") or []),
        "thumbnail": thumbnail,
        "duration_seconds": duration_seconds,
        "duration": "" if source_type == "article" else _fmt_time(duration_seconds),
        "visuals": sum(1 for s in sections if s.get("frame")),
        "usage": _usage_summary(out),
        "audit_ok": source_type != "article" and not evidence.get("no_evidence") and not evidence.get("weak_evidence"),
        "video_available": video is not None,
        "source_type": source_type,
        "source_url": str(notes.get("source_url") or ""),
        "video_name": video.name if video else "",
        "has_mindmap": any("思维导图" in p.read_text(encoding="utf-8", errors="ignore")
                           for p in (out / "notes.md", out / "notes.html") if p.is_file()),
        "formats": fmts,
        "updated": datetime.fromtimestamp(notes_json.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
    }


def _fmt_time(seconds: float) -> str:
    value = max(0, int(round(seconds)))
    hours, remainder = divmod(value, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _usage_summary(out: Path) -> dict:
    """Totals over every recorded run of this lesson (usage.json plus kept usage_run*.json)."""
    total = {"tokens": 0, "cost_off_peak": 0.0, "cost_peak": 0.0, "runs": 0}
    for path in [out / "usage.json", *sorted(out.glob("usage_run*.json"))]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for run in data.get("runs") or []:
            try:
                totals = run.get("totals") or {}
                cost = totals.get("estimated_cost_cny") or {}
                total["tokens"] += int(totals.get("total_tokens") or 0)
                total["cost_off_peak"] += float(cost.get("off_peak") or 0)
                total["cost_peak"] += float(cost.get("peak") or 0)
                total["runs"] += 1
            except (AttributeError, TypeError, ValueError):
                continue
    return total


def _lesson_video(out: Path) -> Path | None:
    """Return the original video recorded by the latest successful run, if it still exists."""
    candidates = [out / "usage.json"]
    candidates.extend(sorted(out.glob("usage_run*.json"),
                             key=lambda path: path.stat().st_mtime, reverse=True))
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            runs = data.get("runs") or []
            raw = ((runs[-1].get("metadata") or {}).get("video") if runs else "")
            video = Path(str(raw)).expanduser().resolve()
            if video.is_file() and video.suffix.lower() in VIDEO_SUFFIXES:
                return video
        except (OSError, json.JSONDecodeError, IndexError, TypeError, ValueError):
            continue
    return None


# Terms so common in a singing lesson that highlighting them would light up every line.
_PLAIN_TERMS = {"气息", "吸气", "呼气", "关闭", "通道", "节奏", "撑", "高音", "低音", "喉咙", "口腔",
                "音准", "音色", "音域", "真声", "叹气"}


def _glossary_terms() -> list[str]:
    try:
        glossary = json.loads((ROOT / "v2n" / "profiles" / "vocal.json").read_text(encoding="utf-8"))["glossary"]
    except (OSError, json.JSONDecodeError, KeyError):
        return []
    return sorted({t for t in glossary if len(t) >= 2 and t not in _PLAIN_TERMS}, key=len, reverse=True)


def lesson_detail(index: int) -> dict:
    paths = _lesson_paths()
    if not 0 <= index < len(paths):
        raise ValueError("课程不存在")
    out = Path(paths[index]).expanduser().resolve()
    info = _lesson_info(out)
    if info is None:
        raise ValueError("课程笔记不存在")
    notes = json.loads((out / "notes.json").read_text(encoding="utf-8"))
    from .render import _english, _flag_text
    english = _english(notes)

    def item(it) -> dict:
        if not isinstance(it, dict):
            return {"text": str(it), "at": None, "flags": []}
        return {"text": str(it.get("text") or ""),
                "at": float(it["at"]) if it.get("at") is not None else None,
                "flags": [_flag_text(f, english) for f in it.get("flags") or [] if isinstance(f, dict)]}

    sections = []
    for section in notes.get("sections") or []:
        figure = section.get("figure") or {}
        sections.append({
            "title": str(section.get("title") or "未命名小节"),
            "start": float(section.get("start") or 0),
            "end": float(section.get("end") or 0),
            "points": [item(x) for x in section.get("points") or []],
            "mistakes": [item(x) for x in section.get("mistakes") or []],
            "exercises": [item(x) for x in section.get("exercises") or []],
            "demos": [{"start": float(d.get("start") or 0), "desc": str(d.get("desc") or ""),
                       "audio": d.get("file") or d.get("audio")}
                      for d in section.get("demos") or [] if isinstance(d, dict)],
            "frame": section.get("frame"),
            "figure": {
                "time": float(figure.get("time") or section.get("start") or 0),
                "caption": str(figure.get("caption") or ""),
            },
        })
    chapters = notes.get("chapters") or [{"title": "课程内容", "sections": list(range(len(sections)))}]
    safe_chapters = []
    for chapter in chapters:
        indexes = [int(i) for i in chapter.get("sections") or []
                   if str(i).lstrip("-").isdigit()]
        safe_chapters.append({
            "title": str(chapter.get("title") or "课程内容"),
            "sections": indexes,
        })
    return {
        **info,
        "summary": str(notes.get("summary") or ""),
        "note_language": str(notes.get("note_language") or "zh"),
        "source_type": str(notes.get("source_type") or "video"),
        "source_url": str(notes.get("source_url") or ""),
        "summary_points": [str(x) for x in notes.get("summary_points") or []],
        "terms": [] if str(notes.get("source_type") or "video") == "article" else _glossary_terms(),
        "homework": [item(x) for x in notes.get("homework") or []],
        "practice": [item(x) for x in notes.get("practice") or []],
        "quiz": [{"q": str(q.get("q") or ""), "a": str(q.get("a") or ""),
                  "flags": [_flag_text(f, english) for f in q.get("flags") or [] if isinstance(f, dict)]}
                 for q in notes.get("quiz") or [] if isinstance(q, dict)],
        "one_liner": str(notes.get("one_liner") or ""),
        "chapters_detail": safe_chapters,
        "sections_detail": sections,
    }


def _validated_video(raw: str) -> Path:
    video = Path(raw).expanduser().resolve()
    if not video.is_file() or video.suffix.lower() not in VIDEO_SUFFIXES:
        raise ValueError("找不到可读取的视频文件")
    return video


def video_meta(video: Path) -> dict:
    result = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "json", str(video),
    ], check=True, capture_output=True, text=True, timeout=15, **QUIET)
    seconds = float(json.loads(result.stdout)["format"]["duration"])
    return {"duration_seconds": seconds, "duration": _fmt_time(seconds)}


def video_preview(video: Path) -> bytes:
    seconds = video_meta(video)["duration_seconds"]
    seek = min(max(seconds * 0.12, 1.0), 12.0)
    result = subprocess.run([
        "ffmpeg", "-v", "error", "-ss", f"{seek:.2f}", "-i", str(video),
        "-frames:v", "1", "-vf", "scale='min(1280,iw)':-2",
        "-q:v", "3", "-f", "image2pipe", "-vcodec", "mjpeg", "-",
    ], check=True, capture_output=True, timeout=20, **QUIET)
    if not result.stdout:
        raise ValueError("无法读取视频画面")
    return result.stdout


def _history_paths() -> list[str]:
    try:
        data = json.loads(HISTORY.read_text(encoding="utf-8"))
        return [str(p) for p in data if isinstance(p, str)]
    except (OSError, json.JSONDecodeError):
        return []


def _open_lessons() -> list[tuple[Path, dict]]:
    """Remembered lessons that can be read now, in sidebar order. Every lesson index in the API
    refers to this list, so a moved or deleted folder can't shift the others."""
    lessons = []
    for p in _history_paths():
        try:
            notes = json.loads((Path(p) / "notes.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(notes, dict):
            lessons.append((Path(p), notes))
    return lessons


def _lesson_paths() -> list[str]:
    return [str(p) for p, _ in _open_lessons()]


def study_overview(lesson: int | None = None) -> dict:
    cards = study.cards(_open_lessons(), study.load(STUDY))
    if lesson is not None:
        cards = [c for c in cards if c["lesson"] == lesson]
    return {"cards": cards, "due": sum(c["state"] in {"wrong", "due"} for c in cards),
            "new": sum(c["state"] == "new" for c in cards),
            "wrong": sum(c["state"] == "wrong" for c in cards)}


def anki_export(lesson: int | None = None) -> str:
    cards = study_overview(lesson)["cards"]
    if not cards:
        raise ValueError("还没有自测题可以导出")
    return study.anki_text(cards)


def remember_lesson(out: Path) -> dict:
    info = _lesson_info(out.expanduser().resolve())
    if info is None:
        raise ValueError("这个文件夹里没有生成好的笔记（找不到 notes.json）")
    paths = [p for p in _history_paths() if p != info["out"]]
    paths.insert(0, info["out"])
    _save_history(paths)
    return info


def _save_history(paths: list[str]) -> None:
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(paths, ensure_ascii=False, indent=2), encoding="utf-8")


def _lesson_folder(index: int) -> Path:
    paths = _lesson_paths()
    if not 0 <= index < len(paths):
        raise ValueError("课程不存在")
    out = Path(paths[index])
    if STATE.status in {"running", "stopping"} and STATE.out is not None and STATE.out.resolve() == out.resolve():
        raise ValueError("这节课正在处理，等处理完再改")
    return out


def rename_lesson(index: int, title: str) -> dict:
    """New title, and the folder renamed to match; review history follows the folder."""
    out = _lesson_folder(index)
    notes = json.loads((out / "notes.json").read_text(encoding="utf-8"))
    new_out = library.rename(out, title)
    if new_out != out:
        _save_history([str(new_out) if p == str(out) else p for p in _history_paths()])
        with STUDY_LOCK:
            study.move(STUDY, out, new_out, [str(q.get("q")) for q in notes.get("quiz") or []
                                             if isinstance(q, dict) and q.get("q")])
    info = _lesson_info(new_out)
    assert info is not None
    return info


def remove_lesson(index: int, to_trash: bool) -> dict:
    """Take a lesson off the list; with to_trash, also move its folder to the Trash."""
    out = _lesson_folder(index)
    where = str(library.delete(out)) if to_trash else ""
    _save_history([p for p in _history_paths() if p != str(out)])
    return {"trashed_to": where}


# Measured on 2026-12-17 with the default settings (off-peak prices, cheap review): five lessons
# cost ¥0.004–0.007 per minute of video. Strict review adds about ¥0.01 per minute.
COST_PER_MINUTE = (0.004, 0.007)
STRICT_PER_MINUTE = 0.01


def estimate_cost(seconds: float, *, strict: bool = False, no_llm: bool = False) -> dict:
    minutes = max(seconds, 0) / 60
    if no_llm or minutes <= 0:
        return {"low": 0.0, "high": 0.0}
    extra = STRICT_PER_MINUTE * minutes if strict else 0.0
    low, high = (max(rate * minutes + extra, 0.01) for rate in COST_PER_MINUTE)
    return {"low": round(low, 2), "high": round(high, 2), "peak_factor": 2}


def list_lessons() -> list[dict]:
    lessons = [_lesson_info(Path(p)) for p in _lesson_paths()]
    return [x for x in lessons if x]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def set_env_value(path: Path, name: str, value: str) -> None:
    """Set one .env value without exposing or discarding the other lines."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    updated, found = [], False
    for line in lines:
        if line.lstrip().startswith(f"{name}="):
            updated.append(f"{name}={value}")
            found = True
        else:
            updated.append(line)
    if not found:
        updated.append(f"{name}={value}")
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text("\n".join(updated).rstrip() + "\n", encoding="utf-8")
    os.chmod(temp, 0o600)
    os.replace(temp, path)


def _env_value(name: str) -> str:
    path = ROOT / ".env"
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def api_key_configured() -> bool:
    value = _env_value("DEEPSEEK_API_KEY")
    return bool(value and value != "sk-xxxxxxxx")


# ---- Saved API keys (user_data/api_keys.json, 0600, gitignored) ----
# The active key is mirrored into .env so the CLI uses it too. Keys never leave this
# machine and the browser only ever sees a masked form.
KEYS_FILE = ROOT / "user_data" / "api_keys.json"
DEFAULT_BASE_URL = "https://api.deepseek.com"


def _mask(key: str) -> str:
    return key[:3] + "…" + key[-4:] if len(key) > 10 else "…"


def _load_keys() -> dict:
    try:
        store = json.loads(KEYS_FILE.read_text(encoding="utf-8"))
        if isinstance(store.get("keys"), list):
            return store
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    store = {"active": None, "keys": []}
    if api_key_configured():  # adopt the key already in .env
        store["keys"].append({"id": "k1", "name": "DeepSeek",
                              "key": _env_value("DEEPSEEK_API_KEY"),
                              "base_url": _env_value("DEEPSEEK_BASE_URL") or DEFAULT_BASE_URL})
        store["active"] = "k1"
    return store


def _save_keys(store: dict) -> None:
    KEYS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = KEYS_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(temp, 0o600)
    os.replace(temp, KEYS_FILE)
    active = active_key(store)
    set_env_value(ROOT / ".env", "DEEPSEEK_API_KEY", active["key"] if active else "")
    set_env_value(ROOT / ".env", "DEEPSEEK_BASE_URL", active["base_url"] if active else DEFAULT_BASE_URL)


def active_key(store: dict | None = None) -> dict | None:
    store = store or _load_keys()
    return next((k for k in store["keys"] if k["id"] == store.get("active")), None)


def keys_public() -> dict:
    store = _load_keys()
    return {
        "active": store.get("active"),
        "keys": [{"id": k["id"], "name": k["name"], "masked": _mask(k["key"]),
                  "base_url": k["base_url"]} for k in store["keys"]],
    }


def add_key(name: str, key: str, base_url: str = "") -> dict:
    key, name = key.strip(), (name.strip() or "DeepSeek")[:40]
    base_url = (base_url.strip() or DEFAULT_BASE_URL).rstrip("/")
    if len(key) < 12 or not key.startswith("sk-") or any(c.isspace() for c in key):
        raise ValueError("API Key 格式看起来不正确，应以 sk- 开头")
    if not base_url.startswith("https://"):
        raise ValueError("接口地址需要以 https:// 开头")
    store = _load_keys()
    for k in store["keys"]:
        if k["key"] == key:
            k.update(name=name, base_url=base_url)
            store["active"] = k["id"]
            break
    else:
        n = 1 + max([int(k["id"][1:]) for k in store["keys"] if k["id"][1:].isdigit()] or [0])
        store["keys"].append({"id": f"k{n}", "name": name, "key": key, "base_url": base_url})
        store["active"] = f"k{n}"
    _save_keys(store)
    return keys_public()


def activate_key(key_id: str) -> dict:
    store = _load_keys()
    if not any(k["id"] == key_id for k in store["keys"]):
        raise ValueError("找不到这个 API Key")
    store["active"] = key_id
    _save_keys(store)
    return keys_public()


def delete_key(key_id: str) -> dict:
    store = _load_keys()
    store["keys"] = [k for k in store["keys"] if k["id"] != key_id]
    if store.get("active") == key_id:
        store["active"] = store["keys"][0]["id"] if store["keys"] else None
    _save_keys(store)
    return keys_public()


def test_key() -> dict:
    """Ask the API for its model list with the active key: proves the key and network work."""
    key = active_key()
    if not key:
        return {"ok": False, "error": "还没有添加 API Key"}
    try:
        from openai import OpenAI
        client = OpenAI(api_key=key["key"], base_url=key["base_url"], timeout=8, max_retries=0)
        models = [m.id for m in client.models.list().data]
        return {"ok": True, "models": models[:8]}
    except Exception as exc:  # report, never raise: this is a status check
        text = str(exc)
        if "401" in text or "Authentication" in text or "invalid" in text.lower():
            text = "Key 无效或已过期"
        elif "timed out" in text.lower() or "connect" in text.lower():
            text = "连不上服务器，请检查网络"
        return {"ok": False, "error": text[:160]}


def build_command(payload: dict) -> tuple[list[str], Path, str]:
    source_url = str(payload.get("source_url") or "").strip()
    video_text = str(payload.get("video") or "").strip()
    if not source_url and not video_text:
        raise ValueError("请粘贴课程网址或选择本地视频")
    video = None
    if source_url:
        from .url_source import validate_public_url
        source_url = validate_public_url(source_url)
    else:
        video = Path(video_text).expanduser().resolve()
        if not video.is_file():
            raise ValueError(f"找不到视频：{video}")

    out_text = str(payload.get("out") or "").strip()
    if out_text:
        out = Path(out_text).expanduser().resolve()
    else:
        # Making a lesson again reuses its folder and cache; a new one goes into the library.
        known = [Path(p) for p in _history_paths()]
        out = (library.find_existing(known, video=video, url=source_url)
               or library.new_folder(video=video, title=str(payload.get("title") or "")))
        out = out.expanduser().resolve()
    fmt = str(payload.get("format") or "md")
    if fmt not in {"html", "md"}:
        raise ValueError("输出格式必须是 html 或 md")
    model = str(payload.get("model") or "turbo").strip()
    language = str(payload.get("lang") or "auto").strip()
    note_language = str(payload.get("note_lang") or "zh").strip()
    if note_language not in {"zh", "en"}:
        raise ValueError("笔记语言必须是中文或英文")
    backend = str(payload.get("backend") or "auto")
    if backend not in {"auto", "mlx", "faster"}:
        raise ValueError("无效的转写后端")

    if source_url:
        command = [
            python(), "-m", "v2n.url_source", source_url, "-o", str(out), "-f", fmt,
            "--model", model, "--lang", language, "--note-lang", note_language,
            "--backend", backend, "--profile", "auto",
        ]
    else:
        command = [
            python(), str(ROOT / "v2n.py"), str(video), "-o", str(out), "-f", fmt,
            "--model", model, "--lang", language, "--note-lang", note_language,
            "--backend", backend, "--profile", "auto",
        ]
    flags = {
        "no_vision": "--no-vision",
        "no_scenes": "--no-scenes",
        "no_llm": "--no-llm",
        "force": "--force",
        "reanalyze": "--reanalyze",
        "revisualize": "--revisualize",
        "no_review": "--no-review",
        "strict_review": "--strict-review",
        "no_proofread": "--no-proofread",
        "mindmap": "--mindmap",
    }
    for key, flag in flags.items():
        if payload.get(key):
            command.append(flag)
    try:
        quiz = int(payload.get("quiz", 5))
    except (TypeError, ValueError):
        quiz = 5
    command += ["--quiz", str(min(max(quiz, 0), 30))]
    if source_url and payload.get("prefer_subtitles", True):
        command.append("--prefer-subtitles")
    cue_library = str(payload.get("cue_library") or "").strip()
    if cue_library:
        cue_path = Path(cue_library).expanduser().resolve()
        if not cue_path.is_file():
            raise ValueError(f"找不到提示词库：{cue_path}")
        command.extend(["--cue-library", str(cue_path)])
    return command, out, fmt


def _job_env() -> dict:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    key = active_key()
    if key:  # the switcher wins over anything exported in the launching shell
        env["DEEPSEEK_API_KEY"], env["DEEPSEEK_BASE_URL"] = key["key"], key["base_url"]
    return env


class JobState:
    def __init__(self):
        self.lock = threading.RLock()
        self.process: subprocess.Popen | None = None
        self.status = "idle"
        self.progress = 0.0
        self.stage = "等待开始"
        self.logs: deque[str] = deque(maxlen=500)
        self.out: Path | None = None
        self.fmt = "md"
        self.started_at: str | None = None
        self.finished_at: str | None = None
        self.returncode: int | None = None

    def start(self, payload: dict) -> None:
        command, out, fmt = build_command(payload)
        with self.lock:
            if self.status in {"running", "stopping"}:
                raise ValueError("已有任务正在运行")
            self.status = "running"
            self.progress = 1.0
            # A URL job starts with a "◆" prelude (reading the page, downloading) at step 0.
            self.steps, self.step_index = 9, (0 if payload.get("source_url") else 1)
            self.stage = "正在读取网址" if payload.get("source_url") else "正在启动"
            self.logs.clear()
            self.out = out
            self.fmt = fmt
            self.started_at = _now()
            self.finished_at = None
            self.returncode = None
            try:
                self.process = subprocess.Popen(
                    command,
                    cwd=ROOT,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=_job_env(),
                    start_new_session=not WINDOWS,
                    **QUIET,
                )
            except Exception:
                self.status = "failed"
                self.stage = "启动失败"
                self.finished_at = _now()
                raise
        threading.Thread(target=self._read_process, daemon=True).start()

    def _read_process(self) -> None:
        assert self.process is not None and self.process.stdout is not None
        for raw in self.process.stdout:
            for line in re.split(r"[\r\n]+", raw):
                text = line.strip()
                if text:
                    self._append_log(text)
        returncode = self.process.wait()
        with self.lock:
            self.returncode = returncode
            self.finished_at = _now()
            if self.status == "stopping":
                self.status = "stopped"
                self.stage = "已停止"
            elif returncode == 0:
                self.status = "completed"
                self.progress = 100.0
                self.stage = "处理完成"
                title = self.out.name if self.out is not None else ""
                if self.out is not None:
                    try:
                        title = remember_lesson(self.out)["title"]
                    except (OSError, ValueError):
                        pass
                notify("笔记做好了", title or "可以打开课刻阅读了")
            else:
                self.status = "failed"
                self.stage = "处理失败"
                reason = next((line.lstrip("❌ ").strip() for line in reversed(self.logs) if "❌" in line), "")
                notify("笔记没有做完", reason or "打开课刻查看原因")

    def _append_log(self, text: str) -> None:
        with self.lock:
            self.logs.append(text)
            if text.startswith("Fetching") and "files" in text and self.step_index <= 1:
                # Whisper fetches its model here; the first time that is a 1.6 GB download.
                # A cached model shows 100% at once and the step name comes straight back.
                if "100%" in text:
                    self.stage = getattr(self, "step_title", self.stage)
                else:
                    self.stage = "正在准备语音识别模型（第一次会下载约 1.6 GB）"
                return
            prelude = re.match(r"\s*◆\s*(.+)", text)
            if prelude:
                self.step_index = 0
                self.stage = prelude.group(1).strip()
                return
            step = re.search(r"▶\s*(\d+)/(\d+)\s*(.+)", text)
            if step:
                index, total = int(step.group(1)), int(step.group(2))
                self.steps = total
                self.step_index = index
                self.progress = max(self.progress, (index - 1) / total * 100)
                self.stage = self.step_title = step.group(3)
            share = 100 / getattr(self, "steps", 9)
            base = (getattr(self, "step_index", 1) - 1) * share
            percent = re.search(r"(\d{1,3})%", text)
            if percent and getattr(self, "step_index", 1) == 0:  # download before step 1
                self.progress = max(self.progress, min(int(percent.group(1)), 100) / 100 * 8)
                self.stage = text.strip(" ·")
            elif percent and getattr(self, "step_index", 1) == 1:  # Whisper progress bar
                self.progress = max(self.progress, min(int(percent.group(1)), 100) / 100 * share)
            sub = re.search(r"[（(](\d+)/(\d+)[）)]", text)
            if sub and not step and getattr(self, "step_index", 1) >= 1:  # counters inside a step
                current, total = map(int, sub.groups())
                self.progress = max(self.progress, base + current / max(total, 1) * share)

    def stop(self) -> bool:
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                return False
            self.status = "stopping"
            self.stage = "正在停止"
            stop_tree(self.process)
            return True

    def snapshot(self) -> dict:
        with self.lock:
            out = self.out
            result_name = f"notes.{self.fmt}"
            result_exists = bool(out and (out / result_name).exists())
            usage = None
            if out and (out / "usage.json").exists():
                try:
                    data = json.loads((out / "usage.json").read_text(encoding="utf-8"))
                    usage = {
                        "latest": data.get("runs", [])[-1] if data.get("runs") else None,
                        "cumulative": data.get("cumulative_totals"),
                    }
                except (OSError, json.JSONDecodeError):
                    pass
            return {
                "status": self.status,
                "progress": round(self.progress, 1),
                "stage": self.stage,
                "step": getattr(self, "step_index", 0) if self.status != "idle" else 0,
                "steps": getattr(self, "steps", 9),
                "logs": list(self.logs),
                "out": str(out) if out else None,
                "format": self.fmt,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "returncode": self.returncode,
                "result_exists": result_exists,
                "result_url": f"/output/{result_name}" if result_exists else None,
                "usage": usage,
            }


STATE = JobState()


def allowed_hosts(port: int) -> set[str]:
    return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}


class Handler(BaseHTTPRequestHandler):
    server_version = "Video2Notes/1.0"

    def _origin_ok(self, post: bool) -> bool:
        """Block other websites from driving this server (CSRF / DNS rebinding).

        Host must be our loopback address; POSTs must be JSON (cross-site JSON needs a CORS
        preflight, which we never answer) and, if the browser sends Origin, it must be ours."""
        hosts = allowed_hosts(self.server.server_address[1])
        if self.headers.get("Host", "") not in hosts:
            return False
        if post:
            ctype = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if ctype != "application/json":
                return False
            origin = self.headers.get("Origin")
            if origin and origin not in {f"http://{h}" for h in hosts}:
                return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        if not self._origin_ok(post=False):
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/config":
            self._json({
                "platform": "mac" if MAC else "windows" if WINDOWS else "linux",
                "api_key_configured": active_key() is not None,
                "ffmpeg_available": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
                "url_video_available": importlib.util.find_spec("yt_dlp") is not None,
                "default_cue_library": str(ROOT / "v2n" / "visual_cues.json"),
            })
        elif path == "/api/keys":
            self._json(keys_public())
        elif path == "/api/status":
            self._json(STATE.snapshot())
        elif path == "/api/lessons":
            self._json({"lessons": list_lessons()})
        elif path == "/api/settings":
            self._json({"library": str(library.root()), "default_library": str(library.DEFAULT_LIBRARY)})
        elif path == "/api/estimate":
            query = parse_qs(parsed.query)
            try:
                seconds = float((query.get("seconds") or ["0"])[0])
            except ValueError:
                seconds = 0.0
            self._json(estimate_cost(seconds, strict=(query.get("strict") or ["0"])[0] == "1",
                                     no_llm=(query.get("no_llm") or ["0"])[0] == "1"))
        elif path.startswith("/api/lesson/"):
            lesson_path = path.removeprefix("/api/lesson/")
            index, separator, resource = lesson_path.partition("/")
            if not index.isdigit():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if separator and resource == "video":
                paths = _lesson_paths()
                if int(index) >= len(paths):
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                video = _lesson_video(Path(paths[int(index)]))
                if video is None:
                    self._json({"error": "没有找到这节课的原视频"}, HTTPStatus.NOT_FOUND)
                    return
                self._serve_video(video)
            elif not separator:
                try:
                    self._json({"lesson": lesson_detail(int(index))})
                except ValueError as exc:
                    self._json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
        elif path == "/api/study":
            raw = (parse_qs(parsed.query).get("lesson") or [""])[0]
            self._json(study_overview(int(raw) if raw.isdigit() else None))
        elif path == "/api/study/anki.txt":
            raw = (parse_qs(parsed.query).get("lesson") or [""])[0]
            try:
                self._send_bytes(anki_export(int(raw) if raw.isdigit() else None).encode("utf-8"),
                                 "text/plain; charset=utf-8")
            except ValueError as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        elif path == "/api/search":
            query = (parse_qs(parsed.query).get("q") or [""])[0][:100]
            self._json({"results": study.search(_open_lessons(), query)})
        elif path == "/api/source-info":
            try:
                from .url_source import inspect_source
                raw = (parse_qs(parsed.query).get("url") or [""])[0]
                self._json(inspect_source(raw))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                self._json({"error": f"网址读取失败：{exc}"}, HTTPStatus.BAD_REQUEST)
        elif path in {"/api/video-meta", "/api/video-preview"}:
            try:
                raw = (parse_qs(parsed.query).get("path") or [""])[0]
                video = _validated_video(raw)
                if path == "/api/video-meta":
                    self._json(video_meta(video))
                else:
                    self._send_bytes(video_preview(video), "image/jpeg",
                                     cache="private, max-age=300")
            except (ValueError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
                self._json({"error": f"视频预览失败：{exc}"}, HTTPStatus.BAD_REQUEST)
        elif path.startswith("/output/"):
            self._serve_output(unquote(path[len("/output/"):]))
        elif path.startswith("/lesson/"):
            # /lesson/<n>/<file>: a file from the n-th remembered lesson
            index, _, rest = path[len("/lesson/"):].partition("/")
            paths = _lesson_paths()
            if not index.isdigit() or int(index) >= len(paths):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._serve_from(Path(paths[int(index)]), unquote(rest))
        else:
            relative = "index.html" if path == "/" else unquote(path.lstrip("/"))
            self._serve_static(relative)

    def do_POST(self) -> None:  # noqa: N802
        if not self._origin_ok(post=True):
            self._json({"error": "拒绝来自其他网页的请求"}, HTTPStatus.FORBIDDEN)
            return
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
            if path == "/api/run":
                STATE.start(payload)
                self._json({"ok": True, "status": STATE.snapshot()}, HTTPStatus.ACCEPTED)
            elif path == "/api/lessons":
                self._json({"ok": True, "lesson": remember_lesson(Path(str(payload.get("out") or "")))})
            elif path == "/api/lessons/rename":
                self._json({"ok": True, "lesson": rename_lesson(int(payload.get("index", -1)),
                                                                str(payload.get("title") or ""))})
            elif path == "/api/lessons/remove":
                self._json({"ok": True, **remove_lesson(int(payload.get("index", -1)),
                                                        bool(payload.get("trash")))})
            elif path == "/api/settings":
                raw = str(payload.get("library") or "").strip()
                if raw:
                    folder = Path(raw).expanduser()
                    if not folder.is_absolute():
                        raise ValueError("请填完整的文件夹路径")
                    library.save_settings(library=str(folder))
                else:
                    library.save_settings(library="")
                self._json({"ok": True, "library": str(library.root())})
            elif path == "/api/study/grade":
                cid = str(payload.get("id") or "")
                if cid not in {c["id"] for c in study_overview()["cards"]}:
                    raise ValueError("没有找到这道题，可能笔记重新生成过")
                with STUDY_LOCK:
                    study.grade(STUDY, cid, bool(payload.get("remembered")))
                self._json({"ok": True})
            elif path == "/api/stop":
                self._json({"ok": STATE.stop()})
            elif path == "/api/key":  # kept for older pages: add + activate
                self._json({"ok": True, **add_key("DeepSeek", str(payload.get("key") or ""))})
            elif path == "/api/keys":
                self._json({"ok": True, **add_key(str(payload.get("name") or ""),
                                                  str(payload.get("key") or ""),
                                                  str(payload.get("base_url") or ""))})
            elif path == "/api/keys/activate":
                self._json({"ok": True, **activate_key(str(payload.get("id") or ""))})
            elif path == "/api/keys/delete":
                self._json({"ok": True, **delete_key(str(payload.get("id") or ""))})
            elif path == "/api/keys/test":
                self._json(test_key())
            else:
                self._json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:  # Keep the local server alive and return a useful message.
            self._json({"error": f"服务器错误：{exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 64 * 1024:
            raise ValueError("请求内容过大")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("请求必须是 JSON 对象")
        return data

    def _serve_static(self, relative: str) -> None:
        target = (WEB_ROOT / relative).resolve()
        if WEB_ROOT.resolve() not in target.parents or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self._send_file(target)

    def _serve_output(self, relative: str) -> None:
        if STATE.out is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self._serve_from(STATE.out, relative)

    def _serve_from(self, folder: Path, relative: str) -> None:
        root = folder.resolve()
        target = (root / relative).resolve()
        if root not in target.parents or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self._send_file(target)

    def _send_file(self, path: Path) -> None:
        content = path.read_bytes()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self._send_bytes(content, f"{mime}; charset=utf-8" if mime.startswith("text/") else mime)

    def _serve_video(self, path: Path) -> None:
        """Stream a local lesson video with byte ranges so seeking works in WKWebView."""
        size = path.stat().st_size
        start, end = 0, size - 1
        status = HTTPStatus.OK
        range_header = self.headers.get("Range", "")
        if range_header:
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", range_header.strip())
            if not match:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else size - 1
            if start >= size or start > end:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            end = min(end, size - 1)
            status = HTTPStatus.PARTIAL_CONTENT
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "video/mp4")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, max-age=300")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with path.open("rb") as stream:
            stream.seek(start)
            remaining = length
            try:
                while remaining:
                    chunk = stream.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _send_bytes(self, content: bytes, mime: str, cache: str = "no-store") -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(content)

    def _json(self, data: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
        content = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, fmt: str, *args) -> None:
        return


def make_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("只允许监听本机地址")
    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    utf8_output()
    parser = argparse.ArgumentParser(description="Video2Notes 本地操作页面")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    server = make_server(args.host, args.port)
    url = f"http://{args.host}:{args.port}"
    print(f"Video2Notes 控制台：{url}")
    print("按 Ctrl+C 停止服务")
    if not args.no_open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
