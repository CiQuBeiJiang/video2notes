# video2notes · 声乐课视频 → 图文笔记

把公开视频、网页文章或本地课程视频，自动整理成可连续阅读的重点笔记。视频笔记带截图、时间段、知识点和示范音频；文章笔记保留原始网址与正文快照。

```
python v2n.py lesson.mp4
```

桌面版首页可以直接粘贴公开网址：

- 公共视频页或视频直链：先下载到本机；有人工字幕时优先保留字幕和时间戳，没有时再用 Whisper，然后复用视觉选帧、审核与导图流程。
- 普通网页文章：提取正文后生成摘要、分节重点、注意事项、行动建议和自测题。
- 登录、付费、DRM 加密或只在浏览器脚本中加载的页面暂不支持；本地视频仍可拖入作为备用入口。

输出（默认在视频旁边的 `lesson_notes/`）：

| 文件 | 内容 |
|---|---|
| `notes.md`（默认） | 每节：「01 小节标题」、「原视频 mm:ss–mm:ss」、关键帧截图 + 说明、核心知识点、常见错误、练习、示范音频链接；图片和音频用相对路径，可放进 Obsidian / Typora |
| `notes.html`（`-f html`） | 同样内容的深色网页版，**示范音频可直接点击播放** |
| `assets/frames/` | 每节一张关键帧（jpg） |
| `assets/audio/` | 示范片段（m4a） |
| `transcript.txt` | 带时间戳和句号的转写稿（校对后；`?` 表示可疑句，括号里是校对前原文） |
| `usage.json` | 每次运行的 API 调用、重试、缓存、Token 与峰谷费用估算 |
| `notes.json`、`cache/` | 结构化结果（含每条的依据句号、标记和质量统计）与缓存 |

## 流程

1. **转写**：FFmpeg 提取音频，mlx-whisper（Apple Silicon，默认 `large-v3-turbo`）转写；提示词里带上 profile 的术语表。每句记录置信度，低置信度、疑似音乐/静音、典型幻觉（如「谢谢观看」）和重复句会被标为「可疑」
2. **术语校对**：先用本地词表免费替换（profile 自带 + 自动学会的），再让模型只纠正听错的专业词，输出「原文 → 改正」对照（保留原文，见 `transcript.txt`）。同一纠正在两节不同的课里出现后，会进入 `user_data/` 下的易错词表，以后本地直接替换
3. **镜头检测**：PySceneDetect 找候选截图时刻
4. **提取**：按块调用 DeepSeek，划分小节，每条知识点 / 易错 / 练习都必须注明依据的句号
5. **整理**：对整课一次调用（只看要点、不看转写，很便宜）：合并相邻同主题的短小节（约每 7 分钟一节）、分章（有课件目录时按课件分）、删除跨小节重复、写一句话总结、本课摘要、老师布置的作业、课堂练习和自测题
6. **审核**：每块转写一次调用（不是每条一次），只输出有问题的条目：无依据、说偏、与主流教学矛盾、可能是转写听错，以及漏掉的重点。问题只作为 🔍 提示显示在条目下面，**不会自动删除内容**
7. **证据校验（本地、免费）**：检查每条引用的句子是否存在、内容是否对得上、是否依赖可疑转写
8. **视觉选帧**：每节最多 5 张候选图交给 DeepSeek Vision 选最合适的一张并写说明
9. 截图、切示范音频，生成 Markdown 或 HTML

（视觉选帧实际在「提取」之后、「整理」之前运行：截图说明里读到的课件文字会交给整理步骤，用来按课件目录分章。）

### 笔记结构

一句话总结 → 本课摘要 → 思维导图（`--mindmap`，Mermaid，Typora / Obsidian / HTML 可直接显示）→ 目录 →
「一、章」→「1.1 节」（时间范围、截图、要点、⚠ 易错、🎯 练习、🔊 示范）→ 课后复习（练习清单 + 自测题）→ 质量检查。

每条内容后面的〔mm:ss〕是老师说这句话的时间。HTML 版里点时间戳会在右下角小窗播放原视频的那一刻，悬停可看原句。
🔍 标记只是提示：拿不准时回看原视频，以老师原声为准。

### 成本与缓存

- 所有文字模型调用都按「模型 + 完整 prompt」的哈希缓存在 `cache/llm/`：转写、profile 或 prompt 一变就自动重算，不变就不花钱；`--reanalyze` 强制重做。
- 分析和审核的 prompt 开头（系统提示 + 转写稿）一字不差，两者用同一模型时，审核那次的转写部分按 DeepSeek 缓存命中价计费。
- 审核默认用和生成笔记相同的便宜模型，几乎不花钱。勾选「严格审核」（命令行 `--strict-review`）会改用更强的 Pro 模型复核，避免「自己审自己」，一节 90 分钟的课约多花 ¥1。在 `.env` 里设 `DEEPSEEK_REVIEW_MODEL=<模型名>` 可固定审核模型。
- 每次运行的真实用量写在 `usage.json`。

### 内容侧重

用户不需要先选课程类型。程序会根据标题和转写内容自动判断笔记应偏重什么：声乐等实践课保留值得反复听的声音示范与动作画面；机器学习等讲解课偏重文字、公式、课件和图表，不额外截取意义不大的音频。内部策略集中在 `v2n/profiles/`，高级用户仍可用 `--profile 名字` 手动覆盖。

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
.venv/bin/python v2n.py 第3课.mp4 --mindmap       # 加思维导图
.venv/bin/python v2n.py 第3课.mp4 --no-review     # 不审核
.venv/bin/python v2n.py 第3课.mp4 --no-proofread  # 不用模型校对术语（本地词表仍生效）
.venv/bin/python v2n.py 第3课.mp4 --reanalyze     # 重做校对/提取/整理/审核（转写走缓存）
.venv/bin/python v2n.py 第3课.mp4 --revisualize   # 只重跑视觉选帧
.venv/bin/python v2n.py 第3课.mp4 --no-vision     # 不上传候选截图，使用文字推断的画面时刻
.venv/bin/python v2n.py 第3课.mp4 --no-llm        # 没有 key 时测试整条流程（按 3 分钟分段）
.venv/bin/python v2n.py 第3课.mp4 --model small   # 更快但准确率低：tiny/small/medium/large-v3/turbo
.venv/bin/python v2n.py 第3课.mp4 --lang auto     # 自动识别语言（默认；中英混讲推荐）
.venv/bin/python v2n.py lesson.mp4 --note-lang en # 生成英文笔记（默认 zh 中文）
.venv/bin/python v2n.py lesson.mp4 --profile machine_learning # 可选：手动覆盖自动判断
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
- 长课程会按约 1.2 万字分块提取和审核，再由整理步骤统一分章；分块交界处的小节仍可能被切开。
- Whisper 的术语提示只作用于开头 30 秒左右（这是 Whisper 的机制），后面的专业词靠术语校对兜底。
- 证据校验用字面重合度判断，老师换了说法时可能误报「对不上」；审核模型也可能误报，所以两者都只提示不删除。
- 处理速度参考：M4 上 turbo 模型转写约为实时的 1/10–1/20（1 小时课约 3–6 分钟）。

## 相关开源项目

- [BiliNote](https://github.com/JefferyHcool/BiliNote)：功能完整的「视频 → Markdown 笔记」Web 应用，支持本地视频、MLX-Whisper、DeepSeek 和截图，适合通用课程；但它面向讲解类视频，不切示范音频、不针对声乐。
- [slidoc](https://github.com/shyenx/slidoc)、[cue-kit](https://pypi.org/project/cue-kit/)：以幻灯片检测为核心的讲座笔记工具，声乐课没有幻灯片，不太适用。

本项目刻意保持为一个几百行的单机脚本，方便按声乐课的需求改 prompt 和版式（见 `v2n/analyze.py`、`v2n/render.py`）。
