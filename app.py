#!/usr/bin/env python3
"""Video2Notes desktop window: the local control panel in a native macOS window (pywebview).

    .venv/bin/python app.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path

import webview

from v2n.webapp import STATE, anki_export, list_lessons, make_server, remember_lesson

VIDEO_TYPES = ("视频文件 (*.mp4;*.mov;*.m4v;*.mkv;*.avi;*.webm)", "所有文件 (*.*)")
APP_NAME = "课刻"


class Api:
    """Native helpers exposed to the page as window.pywebview.api.*"""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.window: webview.Window | None = None

    def pick_video(self) -> str | None:
        paths = self.window.create_file_dialog(webview.FileDialog.OPEN, file_types=VIDEO_TYPES)
        return paths[0] if paths else None

    def pick_folder(self) -> str | None:
        paths = self.window.create_file_dialog(webview.FileDialog.FOLDER)
        return paths[0] if paths else None

    def pick_json(self) -> str | None:
        paths = self.window.create_file_dialog(webview.FileDialog.OPEN,
                                               file_types=("JSON (*.json)",))
        return paths[0] if paths else None

    def open_result(self) -> bool:
        """HTML notes open in their own app window (audio plays there); Markdown in the default editor."""
        out = STATE.out
        if out is None:
            return False
        result = out / f"notes.{STATE.fmt}"
        if not result.exists():
            return False
        if STATE.fmt == "html":
            webview.create_window(f"笔记 · {out.name}", f"{self.base_url}/output/notes.html",
                                  width=960, height=900)
        else:
            _open(result)
        return True

    def add_lesson(self) -> dict | None:
        """Pick an existing *_notes folder and add it to the sidebar."""
        paths = self.window.create_file_dialog(webview.FileDialog.FOLDER)
        if not paths:
            return None
        try:
            return remember_lesson(Path(paths[0]))
        except ValueError as exc:
            return {"error": str(exc)}

    def save_anki(self, lesson: int | None = None) -> dict:
        """Save the quiz questions as a text file Anki can import."""
        try:
            text = anki_export(lesson)
        except ValueError as exc:
            return {"error": str(exc)}
        picked = self.window.create_file_dialog(webview.FileDialog.SAVE, save_filename="课刻自测题.txt")
        if not picked:
            return {"cancelled": True}
        path = Path(picked if isinstance(picked, str) else picked[0])
        path.write_text(text, encoding="utf-8")
        return {"path": str(path)}

    def open_lesson(self, index: int, fmt: str = "") -> bool:
        lessons = list_lessons()
        if not 0 <= index < len(lessons):
            return False
        lesson = lessons[index]
        fmt = fmt if fmt in lesson["formats"] else (lesson["formats"] or ["md"])[0]
        if fmt == "html":
            webview.create_window(lesson["title"], f"{self.base_url}/lesson/{index}/notes.html",
                                  width=960, height=900)
        else:
            _open(Path(lesson["out"]) / f"notes.{fmt}")
        return True

    def reveal_lesson(self, index: int) -> bool:
        lessons = list_lessons()
        if not 0 <= index < len(lessons):
            return False
        subprocess.run(["open", str(lessons[index]["out"])], check=False)
        return True

    def open_video(self, index: int, seconds: float = 0) -> bool:
        lessons = list_lessons()
        if not 0 <= index < len(lessons) or not lessons[index].get("video_available"):
            return False
        start = max(0.0, float(seconds or 0))
        webview.create_window(
            f"{lessons[index]['title']} · {APP_NAME}",
            f"{self.base_url}/player.html?lesson={index}&t={start:.2f}",
            width=520,
            height=340,
            min_size=(360, 240),
            on_top=True,
        )
        return True

    def set_title(self, title: str) -> None:
        self.window.set_title(APP_NAME)

    def reveal_output(self) -> bool:
        out = STATE.out
        if out is None or not out.exists():
            return False
        target = out / f"notes.{STATE.fmt}"
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", str(target if target.exists() else out)], check=False)
        else:
            _open(out)
        return True


def _open(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    elif sys.platform.startswith("win"):
        import os
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


def main() -> None:
    server = make_server("127.0.0.1", 0)  # any free port
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    api = Api(base)
    api.window = webview.create_window(APP_NAME, base, js_api=api, width=1040, height=720,
                                       min_size=(820, 560), vibrancy=True, transparent=True)

    def after_start():
        # Runs on its own thread once the GUI loop is up; doing this inside a `loaded` handler
        # stalls pywebview's JS bridge.
        api.window.events.loaded.wait()
        _accept_drops(api.window)

    def on_closed():
        STATE.stop()  # don't leave a transcription running after the window is gone
        server.shutdown()

    api.window.events.closed += on_closed
    webview.start(after_start)


def _accept_drops(window) -> None:
    """Dropping a video anywhere on the window fills in its full path."""
    try:
        from webview.dom import DOMEventHandler
    except ImportError:
        return

    def on_drop(e):
        files = (e.get("dataTransfer") or {}).get("files") or []
        path = files[0].get("pywebviewFullPath") if files else None
        if path:
            window.evaluate_js(f"window.setVideo && window.setVideo({json.dumps(path)})")

    try:
        window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
    except Exception:  # Drag and drop is a convenience; the 选择… button still works.
        pass


if __name__ == "__main__":
    main()
