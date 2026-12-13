#!/usr/bin/env python3
"""Video2Notes desktop window: the local control panel in a native macOS window (pywebview).

    .venv/bin/python app.py
"""
from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

import webview

from v2n.webapp import STATE, make_server

VIDEO_TYPES = ("视频文件 (*.mp4;*.mov;*.m4v;*.mkv;*.avi;*.webm)", "所有文件 (*.*)")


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
    api.window = webview.create_window("Video2Notes · 声乐课视频整理台", base, js_api=api,
                                       width=1280, height=860, min_size=(900, 640))

    def on_closed():
        STATE.stop()  # don't leave a transcription running after the window is gone
        server.shutdown()

    api.window.events.closed += on_closed
    webview.start()


if __name__ == "__main__":
    main()
