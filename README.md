# 课刻 · video2notes

把课程录像变成**能核对、能复习**的笔记。

丢进一段课程视频（或者贴一个公开网址），得到一份分章节的笔记：要点、易错、练习、关键画面、作业和自测题。每条要点都带时间戳，点一下就能回到老师说这句话的地方。

> **Beta**。目前只在 Apple 芯片的 Mac 上测试过，主要用声乐课打磨，其他课程能用但验证得少。AI 会出错，重要内容请点时间戳听原话。

## 和一般的视频总结有什么不同

- **每条要点都有出处。** 模型必须注明依据的是转写稿里的哪几句，程序再在本地核对这些句子是否存在、内容是否对得上，对不上的会标出来。
- **写完还会复核。** 另一次模型调用会对照转写稿挑错：没有依据的、说偏的、漏掉的。有疑问的地方只做标记，不会偷偷删改。
- **会处理听错的专业词。** 先用术语表提示，再单独校对一遍。同一处纠正在两节课里出现后会被记住，以后自动替换。
- **不同的课，侧重不同。** 声乐这类实践课会截取老师的示范音频；机器学习这类讲解课侧重公式、课件和图表。程序根据标题和内容自动判断。
- **作业和课堂练习分开列。** 只有老师明确布置的才算作业。

## 安装

需要：Apple 芯片的 Mac、Python 3.11、FFmpeg，以及一个 [DeepSeek API Key](https://platform.deepseek.com/)。

```bash
brew install ffmpeg
git clone https://github.com/CiQuBeiJiang/video2notes.git
cd video2notes
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

第一次转写会从 Hugging Face 下载 Whisper 模型，约 1.6 GB。

## 使用

### 桌面窗口（推荐）

```bash
.venv/bin/python app.py
```

点左下角的连接状态，填入 API Key，然后把视频拖进来，或者粘贴网址。做好的笔记可以直接在窗口里阅读。

想要一个能双击打开的图标，运行 `scripts/make_app.sh`，会生成 `dist/Video2Notes.app`。它只是本项目文件夹的启动器，移动文件夹后要重新生成。

### 命令行

命令行从 `.env` 读取 Key：

```bash
cp .env.example .env        # 然后填入 DEEPSEEK_API_KEY
.venv/bin/python v2n.py 第3课.mp4
```

常用选项：

| 选项 | 作用 |
|---|---|
| `-o 目录` | 输出位置，默认是视频旁边的 `<视频名>_notes/` |
| `-f html` | 输出网页版，示范音频可以直接播放（默认是 Markdown） |
| `--note-lang en` | 生成英文笔记 |
| `--lang zh` | 指定课程语言，默认自动识别 |
| `--mindmap` | 加一张思维导图 |
| `--strict-review` | 用更强的 Pro 模型复核，更贵 |
| `--no-vision` | 不上传截图 |
| `--no-llm` | 不调用 AI，只转写和分段，不需要 Key |
| `--reanalyze` | 重做笔记，保留转写 |

完整列表见 `.venv/bin/python v2n.py --help`。

从网址生成：

```bash
.venv/bin/python -m v2n.url_source "https://…" -o 输出目录 --prefer-subtitles
```

- **视频网页**：先下载到本机；加 `--prefer-subtitles` 时，有人工字幕就用字幕，没有再做语音识别。
- **文章网页**：提取正文后整理。文章笔记**没有**逐条核对，界面上会标明「未核对」。
- 需要登录、付费、有 DRM，或者靠脚本加载内容的页面不支持。

也可以用浏览器界面：`.venv/bin/python web.py`，只监听本机地址。

## 哪些数据会离开你的电脑

| 内容 | 去向 |
|---|---|
| 视频和音频 | 留在本机，语音识别也在本机完成 |
| 转写稿（或文章正文） | 发给 DeepSeek 整理 |
| 每节最多 5 张候选截图 | 发给 DeepSeek 选图；用 `--no-vision` 关闭 |
| API Key | 只存在本机的 `.env` 和 `user_data/`，两者都不进 git |

可以在 `.env` 里用 `DEEPSEEK_BASE_URL` 换成其他兼容 OpenAI 接口的服务，这时数据会发给那个服务。换服务没有充分测试过。

## 花费

实测一节 90 分钟的声乐课，使用严格审核约 ¥1.5，其中约 ¥1.2 是 Pro 模型的复核。默认复核用便宜模型，预计会低不少，但还没有单独实测过完整一节课。费用按 DeepSeek 谷时价格估算，价格可能变化；每次运行的实际用量写在输出目录的 `usage.json`。

调用结果会缓存，同一节课重跑时没有变化的部分不再花钱。

## 输出

| 文件 | 内容 |
|---|---|
| `notes.md` / `notes.html` | 笔记，可以放进 Obsidian 或 Typora |
| `assets/` | 关键画面和示范音频 |
| `transcript.txt` | 带时间戳的转写稿，保留校对前的原文 |
| `notes.json` | 结构化结果，包含每条的依据和标记 |
| `usage.json` | 每次运行的 Token 和费用 |
| `cache/` | 缓存，删掉后重跑会重新计费 |

## 工作流程

1. 本机用 Whisper 转写，标出听不清的句子
2. 校对专业术语
3. 检测镜头切换
4. 分段提取要点，每条注明依据
5. 为每节挑一张关键画面
6. 合并小节、分章、去重，写摘要、作业和自测题
7. 对照转写稿复核
8. 本地核对每条依据
9. 截图、剪示范音频，生成笔记

各类课程的侧重写在 `v2n/profiles/`，可以照着加自己的：`--profile 你的配置.json`。识别「看这里」「如图」这类提示语的词库在 `v2n/visual_cues.json`。

## 已知局限

- 只在 Apple 芯片的 Mac 上测试过。其他平台可以试试 `faster-whisper`，没有验证。
- 术语校对、复核和依据核对都可能漏报或误报。
- 笔记语言和课程语言不同时，本地的字面核对会跳过，只剩模型复核。
- 唱歌的部分常被识别成乱码，示范片段的起止可能差几秒。
- 每节只从几张候选里选图，不会逐帧看完整段视频。

## 使用须知

请只处理你有权使用的视频。下载在线内容时，请遵守对应网站的条款和版权规定；课程内容的笔记和截图，未经许可不要公开传播。

## 开发

```bash
.venv/bin/python -m unittest discover -s tests
```

## 相关项目

- [BiliNote](https://github.com/JefferyHcool/BiliNote)：支持多个平台的视频笔记工具，适合通用的视频总结。
- [lecture2notes](https://github.com/HHousen/lecture2notes)：面向有幻灯片的讲座。

## 许可证

[MIT](LICENSE)
