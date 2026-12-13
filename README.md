# video2notes · 声乐课视频 → 图文笔记

把一节录好的声乐课视频，自动整理成带截图、时间段、知识点和示范音频的学习笔记。

```
python v2n.py lesson.mp4
```

输出（默认在视频旁边的 `lesson_notes/`）：

| 文件 | 内容 |
|---|---|
| `notes.md`（默认） | 每节：「01 小节标题」、「原视频 mm:ss–mm:ss」、关键帧截图 + 说明、核心知识点、常见错误、练习、示范音频链接；图片和音频用相对路径，可放进 Obsidian / Typora |
| `notes.html`（`-f html`） | 同样内容的深色网页版，**示范音频可直接点击播放** |
| `assets/frames/` | 每节一张关键帧（jpg） |
| `assets/audio/` | 示范片段（m4a） |
| `transcript.txt` | 带时间戳的完整转写稿 |
| `usage.json` | 每次运行的 API 调用、重试、缓存、Token 与峰谷费用估算 |
| `notes.json`、`cache/` | 结构化结果与缓存（转写、镜头、LLM 分析）。改了提示词库后请加 `--reanalyze`，总分析缓存不会自动失效 |

## 流程

1. **FFmpeg** 提取 16 kHz 单声道音频
2. **mlx-whisper**（Apple Silicon 加速，默认 `large-v3-turbo`）转写中文，按标点切成带精确时间戳的短句；非 Mac 自动改用 faster-whisper
3. **PySceneDetect** 找镜头切换点，作为候选截图时刻
4. **DeepSeek**（OpenAI 兼容接口）读转写稿，划分小节、提炼知识点 / 常见错误 / 练习，标出值得反复听的示范片段
5. 每节截取最多 5 张候选图，交给 **DeepSeek Vision** 选择最清楚、最相关的一张，并根据真实画面生成说明；失败时自动退回文字推断
6. FFmpeg 输出最终截图、切音频，Python 生成 Markdown 或 HTML

## 安装（macOS / Apple Silicon）

```bash
brew install ffmpeg            # 已装可跳过
cd video2notes
uv venv .venv --python 3.11    # 或 python3 -m venv .venv
uv pip install -r requirements.txt   # 或 .venv/bin/pip install -r requirements.txt
cp .env.example .env           # 然后在 .env 里填 DEEPSEEK_API_KEY
```

`.env` 已在 `.gitignore` 中，不会被提交。第一次转写会从 Hugging Face 下载 Whisper 模型（turbo 约 1.6 GB）。

## 桌面窗口（推荐）

```bash
cd video2notes
.venv/bin/python app.py          # 直接打开独立窗口
scripts/make_app.sh              # 或生成可双击的 dist/Video2Notes.app，拖进「应用程序」/ Dock
```

独立的原生 macOS 窗口（pywebview / WKWebView），不需要浏览器：可以用「选择…」按钮挑视频、输出目录和提示词库；
完成后「打开结果」会在新窗口里打开 HTML 笔记（音频可播放），Markdown 则用系统默认编辑器打开；「在 Finder 中显示」定位输出文件。
关闭窗口会同时停止正在运行的任务。`.app` 的运行日志在 `~/Library/Logs/Video2Notes.log`。项目文件夹移动后需重新运行 `make_app.sh`。

## 浏览器版本地页面

```bash
.venv/bin/python web.py
```

浏览器会打开 `http://127.0.0.1:8765`。服务只接受来自本机地址、JSON 格式的请求，其他网页无法操控它。粘贴本机视频路径后，可以选择输出格式、Whisper 模型、
视觉选帧和缓存重跑选项，并实时查看处理日志、Token 与费用。页面只监听本机地址，视频不会上传到页面；
开启视觉选帧时，候选截图仍会发送给 `.env` 中配置的模型服务。

如果不希望自动打开浏览器，可运行 `.venv/bin/python web.py --no-open`。

## 用法

```bash
.venv/bin/python v2n.py ~/Movies/第3课.mp4
.venv/bin/python v2n.py 第3课.mp4 -o ~/Desktop/第3课笔记
.venv/bin/python v2n.py 第3课.mp4 -f html         # 输出 HTML 而不是 Markdown
.venv/bin/python v2n.py 第3课.mp4 --reanalyze     # 只重跑 LLM 分析（转写走缓存，省时间）
.venv/bin/python v2n.py 第3课.mp4 --revisualize   # 只重跑视觉选帧
.venv/bin/python v2n.py 第3课.mp4 --no-vision     # 不上传候选截图，使用文字推断的画面时刻
.venv/bin/python v2n.py 第3课.mp4 --no-llm        # 没有 key 时测试整条流程（按 3 分钟分段）
.venv/bin/python v2n.py 第3课.mp4 --model small   # 更快但准确率低：tiny/small/medium/large-v3/turbo
.venv/bin/python v2n.py 第3课.mp4 --no-scenes     # 跳过镜头检测（长视频更快）
.venv/bin/python v2n.py 第3课.mp4 --cue-library my_cues.json  # 使用自定义视觉提示词库
.venv/bin/python v2n.py 第3课.mp4 --force         # 忽略所有缓存
```

可选环境变量（写在 `.env`）：`DEEPSEEK_MODEL`（文字分析模型，不填则自动选择）、`DEEPSEEK_VISION_MODEL`（默认 `deepseek-flash`）、`DEEPSEEK_BASE_URL`（换成任何 OpenAI 兼容服务）。

每次运行都会把 API 返回的真实 `usage` 追加到输出目录的 `usage.json`。其中包括文字分析、整课摘要、
视觉选帧、格式错误重试、图片输入数和本地缓存命中；费用同时按 DeepSeek Flash 的峰时与谷时价格快照估算。
如果接口没有返回 `usage`，对应调用仍会记录，但 Token 会显示为 0。

视觉提示词库位于 `v2n/visual_cues.json`。它会识别“如图 / 看这里 / 注意看 / 口型 / 我示范”等表达，
优先截取提示语结束后的画面，并把原句一同交给视觉模型。可直接编辑默认词库，也可用 `--cue-library` 指向自定义 JSON。

## 已知局限（v1）

- 视觉模型从每节最多 5 张候选图中选择，不会逐帧观看整段视频；固定机位的课程截图差别可能仍然不大。
- 开启视觉选帧时，候选截图会通过 API 上传给所配置的模型服务；敏感课程请使用 `--no-vision`。
- 示范片段的起止点依赖转写时间戳，可能前后偏几秒；唱歌部分 Whisper 有时识别成乱码或空白，LLM 会据此判断是演唱段。
- 长课程会按约 1.2 万字分块分析并独立缓存，再合并结果；分块交界处的小节仍可能被切开。
- 处理速度参考：M4 上 turbo 模型转写约为实时的 1/10–1/20（1 小时课约 3–6 分钟）。

## 相关开源项目

- [BiliNote](https://github.com/JefferyHcool/BiliNote)：功能完整的「视频 → Markdown 笔记」Web 应用，支持本地视频、MLX-Whisper、DeepSeek 和截图，适合通用课程；但它面向讲解类视频，不切示范音频、不针对声乐。
- [slidoc](https://github.com/shyenx/slidoc)、[cue-kit](https://pypi.org/project/cue-kit/)：以幻灯片检测为核心的讲座笔记工具，声乐课没有幻灯片，不太适用。

本项目刻意保持为一个几百行的单机脚本，方便按声乐课的需求改 prompt 和版式（见 `v2n/analyze.py`、`v2n/render.py`）。
