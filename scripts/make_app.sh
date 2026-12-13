#!/bin/bash
# Build a double-clickable Video2Notes.app that launches the desktop window from this checkout.
# Usage: scripts/make_app.sh [destination folder]   (default: ./dist)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$ROOT/dist}"
APP="$DEST/Video2Notes.app"

[ -x "$ROOT/.venv/bin/python" ] || { echo "找不到 $ROOT/.venv，请先按 README 安装依赖"; exit 1; }
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cat > "$APP/Contents/MacOS/Video2Notes" <<SH
#!/bin/bash
cd "$ROOT"
exec "$ROOT/.venv/bin/python" "$ROOT/app.py" >>"\$HOME/Library/Logs/Video2Notes.log" 2>&1
SH
chmod +x "$APP/Contents/MacOS/Video2Notes"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Video2Notes</string>
  <key>CFBundleDisplayName</key><string>Video2Notes</string>
  <key>CFBundleIdentifier</key><string>local.video2notes</string>
  <key>CFBundleExecutable</key><string>Video2Notes</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

echo "已生成：$APP"
echo "可以把它拖到「应用程序」或 Dock。项目文件夹移动后需要重新运行本脚本。"
