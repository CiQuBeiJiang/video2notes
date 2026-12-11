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
| `notes.json`、`cache/` | 结构化结果与缓存（转写、镜头、LLM 分析） |

## 流程

1. **FFmpeg** 提取 16 kHz 单声道音频
2. **mlx-whisper**（Apple Silicon 加速，默认 `large-v3-turbo`）转写中文，按标点切成带精确时间戳的短句；非 Mac 自动改用 faster-whisper
3. **PySceneDetect** 找镜头切换点，作为候选截图时刻
4. **DeepSeek**（OpenAI 兼容接口）读转写稿，划分小节、提炼知识点 / 常见错误 / 练习，标出值得反复听的示范片段和每节的代表画面时刻（DeepSeek 没有视觉能力，截图说明是根据上下文推断的）
5. FFmpeg 截图、切音频，Python 生成 Markdown 或 HTML

## 安装（macOS / Apple Silicon）

```bash
brew install ffmpeg            # 已装可跳过
cd video2notes
uv venv .venv --python 3.11    # 或 python3 -m venv .venv
uv pip install -r requirements.txt   # 或 .venv/bin/pip install -r requirements.txt
cp .env.example .env           # 然后在 .env 里填 DEEPSEEK_API_KEY
```

`.env` 已在 `.gitignore` 中，不会被提交。第一次转写会从 Hugging Face 下载 Whisper 模型（turbo 约 1.6 GB）。

## 用法

```bash
.venv/bin/python v2n.py ~/Movies/第3课.mp4
.venv/bin/python v2n.py 第3课.mp4 -o ~/Desktop/第3课笔记
.venv/bin/python v2n.py 第3课.mp4 -f html         # 输出 HTML 而不是 Markdown
.venv/bin/python v2n.py 第3课.mp4 --reanalyze     # 只重跑 LLM 分析（转写走缓存，省时间）
.venv/bin/python v2n.py 第3课.mp4 --no-llm        # 没有 key 时测试整条流程（按 3 分钟分段）
.venv/bin/python v2n.py 第3课.mp4 --model small   # 更快但准确率低：tiny/small/medium/large-v3/turbo
.venv/bin/python v2n.py 第3课.mp4 --no-scenes     # 跳过镜头检测（长视频更快）
.venv/bin/python v2n.py 第3课.mp4 --force         # 忽略所有缓存
```

可选环境变量（写在 `.env`）：`DEEPSEEK_MODEL`（不填则自动从 API 的模型列表里选）、`DEEPSEEK_BASE_URL`（换成任何 OpenAI 兼容服务）。

## 已知局限（v1）

- 截图时刻和说明由 LLM 根据讲解内容推断，没有用视觉模型看画面；固定机位的课截图差别可能不大。
- 示范片段的起止点依赖转写时间戳，可能前后偏几秒；唱歌部分 Whisper 有时识别成乱码或空白，LLM 会据此判断是演唱段。
- 超长课程（转写超过约 3 万字）会分段分析再拼接，段与段交界处的小节可能被切开。
- 处理速度参考：M4 上 turbo 模型转写约为实时的 1/10–1/20（1 小时课约 3–6 分钟）。

## 相关开源项目

- [BiliNote](https://github.com/JefferyHcool/BiliNote)：功能完整的「视频 → Markdown 笔记」Web 应用，支持本地视频、MLX-Whisper、DeepSeek 和截图，适合通用课程；但它面向讲解类视频，不切示范音频、不针对声乐。
- [slidoc](https://github.com/shyenx/slidoc)、[cue-kit](https://pypi.org/project/cue-kit/)：以幻灯片检测为核心的讲座笔记工具，声乐课没有幻灯片，不太适用。

本项目刻意保持为一个几百行的单机脚本，方便按声乐课的需求改 prompt 和版式（见 `v2n/analyze.py`、`v2n/render.py`）。
