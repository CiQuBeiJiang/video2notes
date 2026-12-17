#!/bin/bash
# 一键安装（macOS / Linux）：检查 Python 和 FFmpeg，装好依赖，并在 Mac 上生成双击启动的 App。
set -euo pipefail
cd "$(dirname "$0")"

PY=""
for c in python3.11 python3.12 python3.13 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "❌ 需要 Python 3.10 到 3.13。Mac 可以运行：brew install python@3.11"; exit 1
fi
echo "▶ 使用 $("$PY" --version)"

if ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
  if command -v brew >/dev/null; then
    read -r -p "没有找到 FFmpeg，现在用 Homebrew 安装吗？[Y/n] " yes
    case "$yes" in [nN]*) echo "❌ 处理视频需要 FFmpeg，装好后再运行一次"; exit 1;; esac
    brew install ffmpeg
  else
    echo "❌ 没有找到 FFmpeg，请先安装，再运行一次"; exit 1
  fi
fi

echo "▶ 安装依赖（第一次要几分钟）"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
.venv/bin/python -c "import webview, cv2, scenedetect, openai, yt_dlp, dotenv"

if [ "$(uname)" = Darwin ]; then
  scripts/make_app.sh >/dev/null
  echo "✅ 装好了。双击 dist/课刻.app 就能打开，也可以拖到程序坞。"
  echo "   项目文件夹移动之后，要再运行一次 scripts/make_app.sh"
else
  echo "✅ 装好了。运行：.venv/bin/python app.py"
fi
