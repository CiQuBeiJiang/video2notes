"""Dependency-free local web UI for launching and monitoring Video2Notes."""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import signal
import shutil
import subprocess
import sys
import threading
import webbrowser
from collections import deque
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse


ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = ROOT / "web"
HISTORY = ROOT / "user_data" / "history.json"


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
    fmts = [f for f in ("html", "md") if (out / f"notes.{f}").is_file()]
    return {
        "out": str(out),
        "title": str(notes.get("title") or out.name.removesuffix("_notes")),
        "one_liner": str(notes.get("one_liner") or ""),
        "sections": len(notes.get("sections") or []),
        "chapters": len(notes.get("chapters") or []),
        "formats": fmts,
        "updated": datetime.fromtimestamp(notes_json.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
    }


def _history_paths() -> list[str]:
    try:
        data = json.loads(HISTORY.read_text(encoding="utf-8"))
        return [str(p) for p in data if isinstance(p, str)]
    except (OSError, json.JSONDecodeError):
        return []


def remember_lesson(out: Path) -> dict:
    info = _lesson_info(out.expanduser().resolve())
    if info is None:
        raise ValueError("这个文件夹里没有生成好的笔记（找不到 notes.json）")
    paths = [p for p in _history_paths() if p != info["out"]]
    paths.insert(0, info["out"])
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(paths, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


def list_lessons() -> list[dict]:
    lessons = [_lesson_info(Path(p)) for p in _history_paths()]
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


def api_key_configured() -> bool:
    path = ROOT / ".env"
    if not path.exists():
        return False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("DEEPSEEK_API_KEY="):
            value = line.split("=", 1)[1].strip()
            return bool(value and value != "sk-xxxxxxxx")
    return False


def build_command(payload: dict) -> tuple[list[str], Path, str]:
    video_text = str(payload.get("video") or "").strip()
    if not video_text:
        raise ValueError("请填写视频文件路径")
    video = Path(video_text).expanduser().resolve()
    if not video.is_file():
        raise ValueError(f"找不到视频：{video}")

    out_text = str(payload.get("out") or "").strip()
    out = Path(out_text).expanduser().resolve() if out_text \
        else video.with_name(f"{video.stem}_notes")
    fmt = str(payload.get("format") or "md")
    if fmt not in {"html", "md"}:
        raise ValueError("输出格式必须是 html 或 md")
    model = str(payload.get("model") or "turbo").strip()
    language = str(payload.get("lang") or "zh").strip()
    backend = str(payload.get("backend") or "auto")
    if backend not in {"auto", "mlx", "faster"}:
        raise ValueError("无效的转写后端")

    command = [
        sys.executable, str(ROOT / "v2n.py"), str(video), "-o", str(out), "-f", fmt,
        "--model", model, "--lang", language, "--backend", backend,
    ]
    flags = {
        "no_vision": "--no-vision",
        "no_scenes": "--no-scenes",
        "no_llm": "--no-llm",
        "force": "--force",
        "reanalyze": "--reanalyze",
        "revisualize": "--revisualize",
        "no_review": "--no-review",
        "no_proofread": "--no-proofread",
        "mindmap": "--mindmap",
    }
    for key, flag in flags.items():
        if payload.get(key):
            command.append(flag)
    cue_library = str(payload.get("cue_library") or "").strip()
    if cue_library:
        cue_path = Path(cue_library).expanduser().resolve()
        if not cue_path.is_file():
            raise ValueError(f"找不到提示词库：{cue_path}")
        command.extend(["--cue-library", str(cue_path)])
    return command, out, fmt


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
            if self.process is not None and self.process.poll() is None:
                raise ValueError("已有任务正在运行")
            self.status = "running"
            self.progress = 1.0
            self.steps, self.step_index = 9, 1
            self.stage = "正在启动"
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
                    bufsize=1,
                    env=os.environ.copy(),
                    start_new_session=os.name != "nt",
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
                if self.out is not None:
                    try:
                        remember_lesson(self.out)
                    except (OSError, ValueError):
                        pass
            else:
                self.status = "failed"
                self.stage = "处理失败"

    def _append_log(self, text: str) -> None:
        with self.lock:
            self.logs.append(text)
            step = re.search(r"▶\s*(\d+)/(\d+)\s*(.+)", text)
            if step:
                index, total = int(step.group(1)), int(step.group(2))
                self.steps = total
                self.step_index = index
                self.progress = max(self.progress, (index - 1) / total * 100)
                self.stage = step.group(3)
            share = 100 / getattr(self, "steps", 9)
            base = (getattr(self, "step_index", 1) - 1) * share
            percent = re.search(r"(\d{1,3})%", text)
            if percent and getattr(self, "step_index", 1) == 1:  # Whisper progress bar
                self.progress = max(self.progress, min(int(percent.group(1)), 100) / 100 * share)
            sub = re.search(r"[（(](\d+)/(\d+)[）)]", text)
            if sub and not step:  # chunk / section counters inside the current step
                current, total = map(int, sub.groups())
                self.progress = max(self.progress, base + current / max(total, 1) * share)

    def stop(self) -> bool:
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                return False
            self.status = "stopping"
            self.stage = "正在停止"
            if os.name != "nt":
                os.killpg(os.getpgid(self.process.pid), signal.SIGTERM)
            else:
                self.process.terminate()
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
        path = urlparse(self.path).path
        if path == "/api/config":
            self._json({
                "api_key_configured": api_key_configured(),
                "ffmpeg_available": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
                "default_cue_library": str(ROOT / "v2n" / "visual_cues.json"),
            })
        elif path == "/api/status":
            self._json(STATE.snapshot())
        elif path == "/api/lessons":
            self._json({"lessons": list_lessons()})
        elif path.startswith("/output/"):
            self._serve_output(unquote(path[len("/output/"):]))
        elif path.startswith("/lesson/"):
            # /lesson/<n>/<file>: a file from the n-th remembered lesson
            index, _, rest = path[len("/lesson/"):].partition("/")
            paths = _history_paths()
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
            elif path == "/api/stop":
                self._json({"ok": STATE.stop()})
            elif path == "/api/key":
                key = str(payload.get("key") or "").strip()
                if len(key) < 12 or not key.startswith("sk-"):
                    raise ValueError("API Key 格式看起来不正确")
                set_env_value(ROOT / ".env", "DEEPSEEK_API_KEY", key)
                self._json({"ok": True, "api_key_configured": True})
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
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") else mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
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
