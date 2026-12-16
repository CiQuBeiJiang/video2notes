"""DeepSeek vision pass: choose a representative frame and write a grounded caption."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

from . import media

if TYPE_CHECKING:
    from .usage import UsageTracker


SYSTEM = """你是课程笔记的视觉编辑。请从候选截图中选择最适合放进笔记的一张：
优先选择与本节主题相关、能帮助理解的课件、图表、公式、代码或现场示范；避开明显模糊、过渡动画和无关画面。
caption 只能描述截图中确实可见的内容，不要根据课程文字虚构动作。只输出 JSON。"""


def candidate_times(section: dict, cuts: list[float], visual_cues: list[dict] | None = None,
                    max_images: int = 5) -> list[float]:
    """Return evenly distributed candidate times, preferring nearby scene starts."""
    start, end = float(section["start"]), float(section["end"])
    last = max(start, end - 0.5)
    span = max(last - start, 0.0)
    proposed = min(max(float(section.get("figure", {}).get("time", start + span / 2)), start), last)
    section_cues = sorted(
        (c for c in (visual_cues or []) if start <= float(c["time"]) <= end),
        key=lambda c: (-int(c.get("weight", 1)), float(c["time"])),
    )
    # Spoken cues point just after the phrase itself and should not be moved to a scene cut.
    targets = [(float(c["time"]), False) for c in section_cues[:3]]
    targets += [(proposed, True)] + [(start + span * q, True) for q in (0.2, 0.4, 0.6, 0.8)]
    scene_times = [min(max(float(c) + 1.0, start), last) for c in cuts if start <= float(c) <= end]

    chosen: list[float] = []
    for target, prefer_scene in targets:
        near = min(scene_times, key=lambda t: abs(t - target)) if scene_times else None
        value = near if prefer_scene and near is not None and abs(near - target) <= 5.0 else target
        if any(abs(value - old) < 1.5 for old in chosen):
            value = target
        if not any(abs(value - old) < 1.5 for old in chosen):
            chosen.append(value)
        if len(chosen) >= max_images:
            break
    if not chosen:
        chosen = [start]
    return sorted(round(t, 2) for t in chosen)


def _data_url(path: Path) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a < 0 or b <= a:
            raise
        return json.loads(text[a:b + 1])


def _choose(client, model: str, section: dict, frames: list[tuple[float, Path]], cues: list[dict],
            usage: UsageTracker | None = None, section_index: int | None = None,
            note_language: str = "zh") -> dict:
    points = "；".join(p["text"] if isinstance(p, dict) else str(p)
                      for p in section.get("points", [])[:4]) or "无"
    cue_text = "；".join(f"{media.fmt_ts(c['time'])}「{c['text']}」" for c in cues) or "无"
    content: list[dict] = [{
        "type": "text",
        "text": (f"小节：{section.get('title', '')}\n核心内容：{points}\n视觉提示语：{cue_text}\n"
                 f"共有 {len(frames)} 张候选图。请返回："
                 + ('{"choice": candidate number, "caption": "one concise, objective English caption"}'
                    if note_language == "en" else
                    '{"choice": 候选图编号, "caption": "一句简洁、客观的中文画面说明"}')),
    }]
    for i, (timestamp, path) in enumerate(frames, 1):
        content.extend([
            {"type": "text", "text": f"候选图 {i}（{media.fmt_ts(timestamp)}）："},
            {"type": "image_url", "image_url": {"url": _data_url(path), "detail": "low"}},
        ])
    kwargs = dict(
        model=model,
        temperature=0.1,
        max_tokens=400,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
    )
    last_error = None
    for attempt in range(1, 4):
        try:
            response = client.chat.completions.create(response_format={"type": "json_object"}, **kwargs)
        except Exception as exc:  # Some OpenAI-compatible endpoints reject response_format.
            if "response_format" not in str(exc) and "json" not in str(exc).lower():
                raise
            response = client.chat.completions.create(**kwargs)
        if usage is not None:
            usage.record_response("vision", model, response, attempt=attempt,
                                  image_inputs=len(frames),
                                  context={"section": section_index + 1 if section_index is not None else None})
        try:
            return _parse_json(response.choices[0].message.content or "")
        except json.JSONDecodeError as exc:
            last_error = exc
            if attempt == 3:
                break
            print(f"  · 视觉模型未返回合法 JSON，自动重试（{attempt}/2）…")
            kwargs["temperature"] = 0.0
            kwargs["messages"][0]["content"] = SYSTEM + "\n必须返回非空、严格合法的 JSON 对象。"
    raise last_error


def analyze_sections(video: Path, notes: dict, cuts: list[float], cache_dir: Path,
                     visual_cues: list[dict] | None = None,
                     only_sections: set[int] | None = None,
                     usage: UsageTracker | None = None, note_language: str = "zh") -> list[dict]:
    """Analyze candidate frames for every section. Failed sections keep their original figure."""
    from openai import OpenAI

    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("缺少 DEEPSEEK_API_KEY")
    client = OpenAI(api_key=key, base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
    model = os.getenv("DEEPSEEK_VISION_MODEL", "deepseek-flash")
    cache_dir.mkdir(parents=True, exist_ok=True)
    results = []

    for section_index, section in enumerate(notes.get("sections", [])):
        if only_sections is not None and section_index not in only_sections:
            continue
        try:
            section_cues = [c for c in (visual_cues or [])
                            if section["start"] <= float(c["time"]) <= section["end"]]
            times = candidate_times(section, cuts, section_cues)
            frames = []
            for candidate_index, timestamp in enumerate(times, 1):
                path = cache_dir / f"s{section_index + 1:02d}_c{candidate_index}_{int(timestamp)}s.jpg"
                media.grab_frame(video, timestamp, path, width=768)
                frames.append((timestamp, path))
            print(f"  · {model} 看图选帧（{section_index + 1}/{len(notes['sections'])}）…")
            data = _choose(client, model, section, frames, section_cues, usage, section_index,
                           note_language)
            choice = int(data.get("choice", 0))
            if not 1 <= choice <= len(frames):
                raise ValueError(f"无效候选图编号：{choice}")
            caption = str(data.get("caption", "")).strip()
            if not caption:
                raise ValueError("视觉模型没有返回画面说明")
            results.append({"section": section_index, "time": frames[choice - 1][0],
                            "caption": caption, "model": model})
        except Exception as exc:  # A single bad response should not stop the whole video.
            print(f"  · 第 {section_index + 1} 节视觉选帧失败，沿用文字推断：{exc}")
    return results


def apply_results(notes: dict, results: list[dict]) -> None:
    """Apply cached vision selections to normalized notes in place."""
    sections = notes.get("sections", [])
    for result in results:
        try:
            section = sections[int(result["section"])]
            timestamp = float(result["time"])
            caption = str(result["caption"]).strip()
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        if section["start"] <= timestamp <= section["end"] and caption:
            section["figure"] = {"time": timestamp, "caption": caption, "source": "vision"}
