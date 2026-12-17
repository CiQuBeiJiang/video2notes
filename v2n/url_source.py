"""Import a public video page or article URL into the existing notes library."""
from __future__ import annotations

import argparse
import html
import ipaddress
import json
import os
import re
import socket
import subprocess
import time
from functools import lru_cache
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

from . import llm, prompts
from .osenv import QUIET, python, utf8_output
from .usage import UsageTracker


ROOT = Path(__file__).resolve().parent.parent
IMPORTS = ROOT / "user_data" / "imports"
NOTES = ROOT / "user_data" / "notes"
MAX_HTML_BYTES = 4 * 1024 * 1024


def validate_public_url(raw: str) -> str:
    """Accept only public HTTP(S) URLs; never let the local UI probe private services."""
    value = raw.strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("请输入完整的 http:// 或 https:// 网址")
    if parsed.username or parsed.password:
        raise ValueError("网址中不能包含账号或密码")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or 443)}
    except socket.gaierror as exc:
        raise ValueError("无法解析这个网址") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ValueError("只支持公开互联网网址")
    return value


class _ArticleParser(HTMLParser):
    SKIP = {"script", "style", "svg", "noscript", "template", "nav", "footer", "form"}
    BLOCKS = {"h1", "h2", "h3", "h4", "p", "li", "blockquote", "figcaption"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.title_depth = 0
        self.in_main = 0
        self.has_main = False
        self.current: list[str] | None = None
        self.current_tag = ""
        self.title: list[str] = []
        self.main_blocks: list[str] = []
        self.all_blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip += 1
        if self.skip:
            return
        if tag == "title":
            self.title_depth += 1
        if tag in {"article", "main"}:
            self.in_main += 1
            self.has_main = True
        if tag in self.BLOCKS:
            self.current, self.current_tag = [], tag

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self.SKIP and self.skip:
            self.skip -= 1
            return
        if self.skip:
            return
        if tag == "title" and self.title_depth:
            self.title_depth -= 1
        if tag in self.BLOCKS and self.current is not None:
            text = re.sub(r"\s+", " ", "".join(self.current)).strip()
            if len(text) >= 2:
                line = ("## " if self.current_tag.startswith("h") else "") + text
                self.all_blocks.append(line)
                if self.in_main:
                    self.main_blocks.append(line)
            self.current = None
        if tag in {"article", "main"} and self.in_main:
            self.in_main -= 1

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        if self.title_depth:
            self.title.append(data)
        if self.current is not None:
            self.current.append(data)

    def result(self) -> tuple[str, str]:
        title = re.sub(r"\s+", " ", "".join(self.title)).strip()
        blocks = self.main_blocks if len("\n".join(self.main_blocks)) >= 500 else self.all_blocks
        # Remove adjacent duplicate navigation/teaser lines without damaging repeated prose.
        cleaned: list[str] = []
        for line in blocks:
            if not cleaned or line != cleaned[-1]:
                cleaned.append(line)
        return title, "\n\n".join(cleaned)


def _fetch_html(url: str) -> tuple[str, str, str]:
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15",
        "Accept": "text/html,application/xhtml+xml",
    })
    try:
        response = urlopen(request, timeout=20)  # noqa: S310 - URL is validated above
    except HTTPError as exc:
        hint = "网站拒绝了自动读取" if exc.code in {401, 403, 429} else "网页打不开"
        raise ValueError(f"{hint}（HTTP {exc.code}）；可以把视频或文章保存到本地再导入") from exc
    except URLError as exc:
        raise ValueError(f"连不上这个网址：{exc.reason}") from exc
    with response:
        final_url = validate_public_url(response.geturl())
        content_type = response.headers.get_content_type()
        if content_type not in {"text/html", "application/xhtml+xml"}:
            raise ValueError("这个网址不是可读取的网页或公开视频")
        raw = response.read(MAX_HTML_BYTES + 1)
        if len(raw) > MAX_HTML_BYTES:
            raise ValueError("网页内容过大，暂时无法读取")
        charset = response.headers.get_content_charset() or "utf-8"
    try:
        source = raw.decode(charset, errors="replace")
    except LookupError:
        source = raw.decode("utf-8", errors="replace")
    parser = _ArticleParser()
    parser.feed(source)
    title, text = parser.result()
    if len(text) < 200:
        raise ValueError("没有从页面中读到足够的正文；登录或动态加载页面暂不支持")
    return final_url, title or urlparse(final_url).hostname or "网页文章", text


class _Quiet:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def _video_info(url: str) -> dict | None:
    try:
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadError
    except ImportError:
        return None
    options = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
               "logger": _Quiet()}  # "not a video" is the normal answer for an article page
    try:
        with YoutubeDL(options) as loader:
            data = loader.extract_info(url, download=False)
    except DownloadError:
        return None
    if not isinstance(data, dict) or not data.get("formats"):
        return None
    duration = float(data.get("duration") or 0)
    subtitle_languages = [str(key) for key in (data.get("subtitles") or {})
                          if key != "live_chat"]
    return {
        "kind": "video",
        "url": url,
        "title": str(data.get("title") or "在线视频"),
        "duration_seconds": duration,
        "duration": _fmt_time(duration),
        "thumbnail": str(data.get("thumbnail") or ""),
        "site": str(data.get("extractor_key") or data.get("extractor") or "视频网页"),
        "has_subtitles": bool(subtitle_languages),
        "subtitle_languages": subtitle_languages[:12],
    }


def _fmt_time(seconds: float) -> str:
    value = max(0, int(round(seconds)))
    hours, rest = divmod(value, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


@lru_cache(maxsize=32)
def inspect_source(raw: str) -> dict:
    url = validate_public_url(raw)
    video = _video_info(url)
    if video:
        return video
    final_url, title, text = _fetch_html(url)
    return {
        "kind": "article",
        "url": final_url,
        "title": title,
        "duration_seconds": 0,
        "duration": "",
        "thumbnail": "",
        "site": urlparse(final_url).hostname or "网页文章",
        "characters": len(text),
    }


def _slug(text: str, fallback: str = "web_source") -> str:
    value = re.sub(r"[^\w\u3400-\u9fff-]+", "-", text, flags=re.UNICODE).strip("-_")
    return (value[:72] or fallback).strip("-_")


def _language_preferences(language: str, detected: str = "") -> list[str]:
    value = (language or "auto").lower()
    if value == "auto":
        choices = [detected, "zh-Hans", "zh-CN", "zh", "en", "en-US", "en-GB"]
    elif value.startswith("zh"):
        choices = [language, "zh-Hans", "zh-CN", "zh", "zh-Hant"]
    elif value.startswith("en"):
        choices = [language, "en", "en-US", "en-GB"]
    else:
        choices = [language, value.split("-", 1)[0]]
    return list(dict.fromkeys(x for x in choices if x))


def _pick_manual_subtitle(data: dict, language: str) -> str | None:
    available = [str(key) for key in (data.get("subtitles") or {}) if key != "live_chat"]
    if not available:
        return None
    lower = {key.lower(): key for key in available}
    for preferred in _language_preferences(language, str(data.get("language") or "")):
        if preferred.lower() in lower:
            return lower[preferred.lower()]
        base = preferred.lower().split("-", 1)[0]
        match = next((key for key in available if key.lower().split("-", 1)[0] == base), None)
        if match:
            return match
    return None


def _download_manual_subtitle(url: str, folder: Path, stem: str, language: str) -> tuple[Path | None, str]:
    """Subtitles are a shortcut, never a requirement: if the site refuses them, use Whisper."""
    try:
        return _fetch_manual_subtitle(url, folder, stem, language)
    except Exception as exc:  # yt-dlp raises many site-specific errors (429 is common here)
        print(f"  · 网页字幕下载失败，改用语音识别（{type(exc).__name__}）", flush=True)
        return None, ""


def _fetch_manual_subtitle(url: str, folder: Path, stem: str, language: str) -> tuple[Path | None, str]:
    """Download one human-provided subtitle track; automatic captions still use Whisper."""
    from yt_dlp import YoutubeDL

    probe = {"quiet": True, "no_warnings": True, "skip_download": True,
             "noplaylist": True, "logger": _Quiet()}
    with YoutubeDL(probe) as loader:
        data = loader.extract_info(url, download=False)
    subtitle_language = _pick_manual_subtitle(data or {}, language)
    if not subtitle_language:
        return None, ""
    options = {
        **probe,
        "writesubtitles": True,
        "writeautomaticsub": False,
        "subtitleslangs": [subtitle_language],
        "subtitlesformat": "vtt",
        "outtmpl": str(folder / f"{stem}.%(ext)s"),
        "overwrites": False,
    }
    with YoutubeDL(options) as loader:
        loader.extract_info(url, download=True)
    matches = sorted(folder.glob(f"{stem}.{subtitle_language}*.vtt"), key=lambda p: p.stat().st_mtime,
                     reverse=True)
    return (matches[0] if matches else None), subtitle_language


_VTT_TIME = re.compile(
    r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+"
    r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})"
)


def _vtt_seconds(parts: tuple[str | None, ...]) -> float:
    hours, minutes, seconds, millis = parts
    return int(hours or 0) * 3600 + int(minutes or 0) * 60 + int(seconds or 0) + int(millis or 0) / 1000


def subtitle_segments(path: Path) -> list[dict]:
    """Turn WebVTT cues into sentence-sized transcript segments used by the normal pipeline."""
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    cues: list[dict] = []
    index = 0
    while index < len(lines):
        match = _VTT_TIME.search(lines[index])
        if not match:
            index += 1
            continue
        start = _vtt_seconds(match.groups()[:4])
        end = _vtt_seconds(match.groups()[4:])
        index += 1
        text_lines = []
        while index < len(lines) and lines[index].strip():
            text_lines.append(lines[index].strip())
            index += 1
        text = " ".join(text_lines)
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
        text = re.sub(r"\s+", " ", text).strip()
        if text and (not cues or text != cues[-1]["text"]):
            cues.append({"start": start, "end": end, "text": text})
        index += 1

    merged: list[dict] = []
    current: dict | None = None
    for cue in cues:
        if current is None:
            current = dict(cue)
            continue
        join = "" if re.search(r"[\u3400-\u9fff]$", current["text"]) and re.match(r"^[\u3400-\u9fff]", cue["text"]) else " "
        current["text"] += join + cue["text"]
        current["end"] = cue["end"]
        if re.search(r"[。！？.!?][\"'”’）)]?$", current["text"]) or \
                current["end"] - current["start"] >= 12 or len(current["text"]) >= 100:
            merged.append(current)
            current = None
    if current:
        merged.append(current)
    return [{"id": i, "start": round(item["start"], 2), "end": round(item["end"], 2),
             "text": item["text"], "conf": 1.0, "no_speech": 0.0, "suspect": ""}
            for i, item in enumerate(merged)]


TRANSIENT = re.compile(r"HTTP Error (403|429|502|503)|timed out", re.I)


def _download_video(url: str, title: str, *, language: str = "auto",
                    prefer_subtitles: bool = True) -> tuple[Path, Path | None, str]:
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        raise ValueError("缺少网址导入组件，请重新安装 requirements.txt") from exc
    key = sha256(url.encode()).hexdigest()[:12]
    folder = IMPORTS / key
    folder.mkdir(parents=True, exist_ok=True)
    stem = _slug(title, "online-video")
    existing = next((p for p in folder.glob(f"{stem}.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}), None)
    if existing:
        print(f"  · 使用已下载的视频：{existing.name}", flush=True)
        subtitle = None
        subtitle_language = ""
        if prefer_subtitles:
            subtitle, subtitle_language = _download_manual_subtitle(url, folder, stem, language)
        return existing, subtitle, subtitle_language

    last_percent = -10

    def progress(data: dict) -> None:
        nonlocal last_percent
        if data.get("status") != "downloading":
            return
        total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
        downloaded = data.get("downloaded_bytes") or 0
        if total:
            percent = int(downloaded / total * 100)
            if percent >= last_percent + 10:
                last_percent = percent
                print(f"  · 下载课程视频 {min(percent, 100)}%", flush=True)

    options = {
        "format": "bv*[height<=1080]+ba/b[height<=1080]/b",
        "outtmpl": str(folder / f"{stem}.%(ext)s"),
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [progress],
    }
    for attempt in range(3):
        try:
            with YoutubeDL(options) as loader:
                data = loader.extract_info(url, download=True)
                prepared = Path(loader.prepare_filename(data))
            break
        except Exception as exc:  # yt-dlp has site-specific exception subclasses
            # YouTube sometimes answers 403 to one download link and not the next; a fresh
            # extraction usually works. Anything else (login, paywall) won't change on retry.
            # Match the status, not any "503" in a video id or URL.
            transient = bool(TRANSIENT.search(str(exc)))
            if transient and attempt < 2:
                print(f"  · 下载被拒绝，{3 * (attempt + 1)} 秒后重试（{attempt + 1}/2）", flush=True)
                time.sleep(3 * (attempt + 1))
                continue
            if transient:
                # A 403 that survives three tries is usually a login, age or region limit.
                raise ValueError("视频网站拒绝下载。如果过几分钟再试还是不行，多半是这个视频需要登录、"
                                 "有年龄或地区限制，暂时没法导入") from exc
            raise ValueError("无法下载这个视频；登录、付费或加密课程暂不支持") from exc
    candidates = [prepared.with_suffix(".mp4"), prepared, *folder.glob(f"{stem}.*")]
    video = next((p for p in candidates if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}), None)
    if video is None:
        raise ValueError("视频下载完成，但没有找到可处理的媒体文件")
    subtitle = None
    subtitle_language = ""
    if prefer_subtitles:
        subtitle, subtitle_language = _download_manual_subtitle(url, folder, stem, language)
    return video.resolve(), subtitle, subtitle_language


ARTICLE_TASK = """请只依据下面网页正文，整理成适合连续阅读的学习笔记。不要补充原文没有的事实。
输出严格 JSON：
{
  "title": "简短标题",
  "one_liner": "一句话总结",
  "summary_points": ["3-6 条全局重点"],
  "sections": [{"title": "小节标题", "points": ["具体重点"], "cautions": ["限制、争议或易误解之处"], "actions": ["原文明示的行动或练习"]}],
  "quiz": [{"q": "自测题", "a": "答案"}]
}
要求：小节跟随文章脉络，通常 3-10 节；points 每节 2-6 条；没有 cautions/actions 就给空数组；不要编造。
{quiz_rule}
{language_instruction}

网页标题：{title}
网页地址：{url}
正文：
{text}
"""


def _article_prompt(title: str, url: str, text: str, note_language: str = "zh", quiz: int = 5) -> str:
    # str.format would trip over the JSON braces in the template, so fill the slots by name.
    return (ARTICLE_TASK.replace("{title}", title).replace("{url}", url).replace("{text}", text)
            .replace("{language_instruction}", prompts.output_language(note_language))
            .replace("{quiz_rule}", prompts.quiz_rule(quiz)))


def _article_notes(url: str, title: str, text: str, out: Path, *, no_llm: bool, force: bool,
                   note_language: str = "zh", quiz: int = 5) -> dict:
    usage = UsageTracker(out / "usage.json", {"source_url": url, "source_type": "article",
                                               "output": str(out), "note_language": note_language})
    try:
        if no_llm:
            paragraphs = [p.strip("# ") for p in text.split("\n\n") if len(p.strip("# ")) >= 20]
            chunks = [paragraphs[i:i + 4] for i in range(0, len(paragraphs), 4)][:10]
            data = {
                "title": title,
                "one_liner": ("Extracted page text (AI disabled)" if note_language == "en"
                               else "网页正文摘录（未调用 AI）"),
                "summary_points": paragraphs[:5],
                "sections": [{"title": ((f"Content {i + 1}") if note_language == "en" else f"内容 {i + 1}"),
                              "points": part, "cautions": [], "actions": []}
                             for i, part in enumerate(chunks)],
                "quiz": [],
            }
        else:
            cl = llm.client()
            model = llm.pick_model(cl)
            clipped = text[:80000]
            data = llm.call_json(
                cl, model,
                [{"role": "system", "content": "你擅长忠实整理网页资料，只输出 JSON。"},
                 {"role": "user", "content": _article_prompt(title, url, clipped, note_language, quiz)}],
                cache_dir=out / "cache" / "llm", force=force, usage=usage,
                stage="article_summary", max_tokens=12000,
            )
        notes = _normalize_article(data, title, url, note_language)
        notes["quiz"] = notes["quiz"][:max(quiz, 0)]
        (out / "notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "source.txt").write_text(text, encoding="utf-8")
        usage.finish("completed")
        return notes
    except Exception:
        usage.finish("failed")
        raise


def _normalize_article(data: dict, fallback_title: str, url: str,
                       note_language: str = "zh") -> dict:
    sections = []
    for raw in data.get("sections") or []:
        if not isinstance(raw, dict):
            continue
        points = [{"text": str(x).strip(), "ev": [], "flags": []}
                  for x in raw.get("points") or [] if str(x).strip()]
        cautions = [{"text": str(x).strip(), "ev": [], "flags": []}
                    for x in raw.get("cautions") or [] if str(x).strip()]
        actions = [{"text": str(x).strip(), "ev": [], "flags": []}
                   for x in raw.get("actions") or [] if str(x).strip()]
        if not (points or cautions or actions):
            continue
        sections.append({
            "title": str(raw.get("title") or ("Untitled section" if note_language == "en" else "未命名小节")),
            "start": 0.0, "end": 0.0,
            "points": points, "mistakes": cautions, "exercises": actions,
            "demos": [], "figure": {"time": 0.0, "caption": ""},
        })
    if not sections:
        raise ValueError("模型没有生成可用的文章笔记")
    quiz = [{"q": str(q.get("q") or ""), "a": str(q.get("a") or ""), "flags": []}
            for q in data.get("quiz") or [] if isinstance(q, dict) and q.get("q")]
    return {
        "source_type": "article", "source_url": url, "note_language": note_language,
        "title": str(data.get("title") or fallback_title),
        "one_liner": str(data.get("one_liner") or ""),
        "summary": "",
        "summary_points": [str(x) for x in data.get("summary_points") or [] if x],
        "sections": sections,
        "chapters": [{"title": ("Article outline" if note_language == "en" else "文章脉络"),
                      "sections": list(range(len(sections)))}],
        "homework": [], "practice": [], "quiz": quiz,
    }


def _write_article_markdown(notes: dict, out: Path) -> None:
    english = notes.get("note_language") == "en"
    lines = [f"# {notes['title']}", "", f"> {notes['one_liner']}", "",
             f"{'Source' if english else '来源'}：[{notes['source_url']}]({notes['source_url']})", "",
             "## " + ("Summary" if english else "摘要"), ""]
    lines += [f"- {point}" for point in notes.get("summary_points") or []]
    for section in notes["sections"]:
        lines += ["", f"## {section['title']}", ""]
        for key, label in (("points", ""), ("mistakes", "注意："), ("exercises", "行动：")):
            lines += [f"- {label}{item['text']}" for item in section[key]]
    if notes.get("quiz"):
        lines += ["", "## 自测题", ""]
        for i, q in enumerate(notes["quiz"], 1):
            lines += [f"{i}. {q['q']}", f"   - {'Answer' if english else '答案'}：{q['a']}"]
    out.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def _write_article_html(notes: dict, out: Path) -> None:
    e = html.escape
    english = notes.get("note_language") == "en"
    sections = []
    for section in notes["sections"]:
        items = "".join(f"<li>{e(item['text'])}</li>" for item in section["points"])
        cautions = "".join(f"<li>{e(item['text'])}</li>" for item in section["mistakes"])
        actions = "".join(f"<li>{e(item['text'])}</li>" for item in section["exercises"])
        extra = (f"<h3>{'Cautions' if english else '注意'}</h3><ul>{cautions}</ul>" if cautions else "") + (f"<h3>{'Actions' if english else '行动'}</h3><ul>{actions}</ul>" if actions else "")
        sections.append(f"<section><h2>{e(section['title'])}</h2><ul>{items}</ul>{extra}</section>")
    summary = "".join(f"<li>{e(x)}</li>" for x in notes.get("summary_points") or [])
    document = f"""<!doctype html><html lang=\"{'en' if english else 'zh-CN'}\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width\"><title>{e(notes['title'])}</title><style>body{{max-width:840px;margin:48px auto;padding:0 24px;font:17px/1.8 -apple-system,BlinkMacSystemFont,sans-serif;color:#1d1d1f}}h1{{font-size:36px;line-height:1.2}}h2{{margin-top:42px;border-bottom:1px solid #ddd;padding-bottom:8px}}blockquote{{color:#666}}a{{color:#5e4ee5}}li{{margin:.45em 0}}@media(prefers-color-scheme:dark){{body{{background:#1c1c1e;color:#f5f5f7}}h2{{border-color:#444}}blockquote{{color:#aaa}}}}</style><h1>{e(notes['title'])}</h1><blockquote>{e(notes['one_liner'])}</blockquote><p>{'Source' if english else '来源'}：<a href=\"{e(notes['source_url'])}\">{e(notes['source_url'])}</a></p><section><h2>{'Summary' if english else '摘要'}</h2><ul>{summary}</ul></section>{''.join(sections)}</html>"""
    out.write_text(document, encoding="utf-8")


def _forward_video(url: str, info: dict, out: Path, args) -> int:
    print("◆ 下载课程视频", flush=True)
    video, subtitle, subtitle_language = _download_video(
        url, info["title"], language=args.lang, prefer_subtitles=args.prefer_subtitles)
    command = [python(), str(ROOT / "v2n.py"), str(video), "-o", str(out), "-f", args.format,
               "--model", args.model, "--lang", args.lang, "--note-lang", args.note_lang,
               "--backend", args.backend, "--profile", args.profile, "--quiz", str(args.quiz)]
    if subtitle:
        transcript_path = out / "cache" / "web_subtitles.json"
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        transcript_path.write_text(json.dumps(subtitle_segments(subtitle), ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        command += ["--transcript-json", str(transcript_path)]
        print(f"  · 使用网页人工字幕：{subtitle_language}", flush=True)
    else:
        print("  · 没有合适的人工字幕，将使用 Whisper 识别语音", flush=True)
    for enabled, flag in (
        (args.no_vision, "--no-vision"), (args.no_scenes, "--no-scenes"),
        (args.no_llm, "--no-llm"), (args.force, "--force"),
        (args.reanalyze, "--reanalyze"), (args.revisualize, "--revisualize"),
        (args.no_review, "--no-review"), (args.strict_review, "--strict-review"),
        (args.no_proofread, "--no-proofread"), (args.mindmap, "--mindmap"),
    ):
        if enabled:
            command.append(flag)
    if args.cue_library:
        command += ["--cue-library", args.cue_library]
    result = subprocess.run(command, cwd=ROOT, env={**os.environ, "PYTHONUTF8": "1"}, check=False, **QUIET)
    if result.returncode == 0:
        path = out / "notes.json"
        notes = json.loads(path.read_text(encoding="utf-8"))
        notes.update(source_type="video_url", source_url=url, source_site=info.get("site", ""))
        path.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "source.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    parser = argparse.ArgumentParser(description="从公开网址生成笔记")
    parser.add_argument("url")
    parser.add_argument("-o", "--out", type=Path, required=True)
    parser.add_argument("-f", "--format", choices=["md", "html"], default="md")
    parser.add_argument("--model", default="turbo")
    parser.add_argument("--lang", default="auto")
    parser.add_argument("--note-lang", default="zh", choices=["zh", "en"])
    parser.add_argument("--backend", default="auto")
    parser.add_argument("--profile", default="auto")
    for flag in ("no-vision", "no-scenes", "no-llm", "force", "reanalyze", "revisualize",
                 "no-review", "strict-review", "no-proofread", "mindmap"):
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("--cue-library")
    parser.add_argument("--quiz", type=int, default=5)
    parser.add_argument("--prefer-subtitles", action="store_true")
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except ValueError as exc:  # a readable reason in the app's log instead of a traceback
        print(f"❌ {exc}", flush=True)
        return 1


def _run(args) -> int:
    load_dotenv(ROOT / ".env")
    url = validate_public_url(args.url)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    # "◆" lines are a prelude before the numbered steps: a video URL then hands over to
    # v2n.py, whose own "▶ n/9" steps drive the progress bar; an article has 4 steps of its own.
    print("◆ 读取网址来源", flush=True)
    info = inspect_source(url)
    print(f"来源：{info['title']}（{info['kind']}）", flush=True)
    if info["kind"] == "video":
        return _forward_video(url, info, out, args)
    print("▶ 1/4 读取网页", flush=True)
    final_url, title, text = _fetch_html(url)
    print(f"▶ 2/4 提取正文（{len(text)} 字）", flush=True)
    print("▶ 3/4 整理笔记", flush=True)
    notes = _article_notes(final_url, title, text, out, no_llm=args.no_llm, force=args.force,
                           note_language=args.note_lang, quiz=args.quiz)
    print("▶ 4/4 生成笔记文件", flush=True)
    if args.format == "html":
        _write_article_html(notes, out / "notes.html")
    else:
        _write_article_markdown(notes, out / "notes.md")
    (out / "source.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ 完成\n   {out / ('notes.' + args.format)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
