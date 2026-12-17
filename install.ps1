# 一键安装（Windows）：在项目文件夹里右键「在终端中打开」，然后运行
#   powershell -ExecutionPolicy Bypass -File install.ps1
param([switch]$Yes)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Ask($question) {
  if ($Yes) { return $true }
  return (Read-Host "$question [Y/n]") -notmatch "^[nN]"
}
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") + ";" + $env:Path
}
function Find-Python {
  # 微软商店的占位 python.exe 运行会报错，所以每个候选都真的跑一下
  foreach ($c in @(@("py", "-3.11"), @("py", "-3.12"), @("py", "-3.13"), @("python"))) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $rest = @($c | Select-Object -Skip 1)
    try {
      $exe = & $c[0] @rest -c "import sys; print(sys.executable if (3,10) <= sys.version_info[:2] <= (3,13) else '')" 2>$null
      if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
    } catch { }
  }
  return $null
}

$python = Find-Python
if (-not $python) {
  if (-not (Ask "没有找到 Python 3.10 到 3.13，现在用 winget 安装 Python 3.11 吗？")) { exit 1 }
  winget install --id Python.Python.3.11 -e --accept-source-agreements --accept-package-agreements
  Refresh-Path
  $python = Find-Python
  if (-not $python) { Write-Host "Python 装好后需要重新打开终端，再运行一次本脚本"; exit 1 }
}
Write-Host "▶ 使用 $python"

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  if (-not (Ask "没有找到 FFmpeg，现在用 winget 安装吗？")) { exit 1 }
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
  Refresh-Path
  if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Write-Host "FFmpeg 装好后需要重新打开终端，再运行一次本脚本"; exit 1 }
}

Write-Host "▶ 安装依赖（第一次要几分钟）"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $python -m venv .venv; if ($LASTEXITCODE) { exit 1 } }
$venv = ".venv\Scripts\python.exe"
& $venv -m pip install --quiet --upgrade pip
if ($LASTEXITCODE) { exit 1 }
& $venv -m pip install --quiet -r requirements.txt
if ($LASTEXITCODE) { exit 1 }
& $venv -c "import webview, cv2, scenedetect, openai, yt_dlp, dotenv, faster_whisper"
if ($LASTEXITCODE) { exit 1 }
Write-Host "✅ 装好了。双击 start-windows.bat 就能打开课刻。"
