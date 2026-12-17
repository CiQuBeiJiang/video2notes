"""Step 1 of the notes: extract sections and evidence-linked items from the transcript, per chunk."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from . import llm, prompts
from .media import fmt_ts

if TYPE_CHECKING:
    from .usage import UsageTracker

ITEM_KINDS = ("points", "mistakes", "exercises")

TASK = """任务：把上面这段转写整理成小节，每条内容都要注明依据的句号。
{ctx}
镜头切换点（秒）：{scenes}
转写中检测到的视觉提示语（选择 figure 时优先参考）：
{cues}
{singing}
输出 JSON：
{{
  "title": "整节课的标题（简短）",
  "summary": "2-4 句话概括这段内容",
  "sections": [
    {{
      "title": "小节标题（不要带序号），如『吸气不耸肩』",
      "start": 秒数, "end": 秒数,
      "points": [{{"text": "{points}：一句完整、具体可操作的话", "ev": [句号, ...]}}],
      "mistakes": [{{"text": "{mistakes}（老师讲了纠正方法才写纠正方法）", "ev": [句号]}}],
      "exercises": [{{"text": "{exercises}：具体到音阶、字或句", "ev": [句号]}}],
      "demos": [{{"start": 秒数, "end": 秒数, "desc": "谁在示范什么，对/错示范"}}],
      "figure": {{"time": 秒数, "caption": "这一时刻画面应该在展示什么"}}
    }}
  ]
}}
要求：
- 小节按教学内容划分：{granularity}时间范围覆盖讲解与练习，不重叠、按时间顺序。同一个结论反复讲的几段要合成一节。
- 每节 points 最多 5 条，只留最重要的，不要把同一个意思换个说法再写一遍。
- mistakes 只写老师明确指出的错误（说了「不要…」「错误的是…」或做了错误示范），不要自己推测；
  exercises 只写老师实际带着做或布置的练习。没有就给空数组，不要写「本节没有练习」之类的占位话。
- ev 必须是上面转写稿里真实存在的句号（# 后的数字），填老师说出这条内容的那几句，通常 1-3 句。找不到依据的内容不要写。
- 依据句带 `?`（可能转写错误）时，按你理解的原意写，但仍然填这些句号。
- demos：{demo_hint}；没有就空数组。
- figure：每节选 1 个{figure_hint}，优先选在镜头切换点附近。
- 只写老师说过的内容：不要替老师补充要求、原因、纠正方法或练习细节（例如老师只说「从低音往上走」，就不要加「保持气流均匀」）。
- {language_instruction}
- 去掉口头禅，忠于老师原意。"""


def extract(segs: list[dict], prof: dict, scenes: list[float], duration: float, *,
            cl, model: str, visual_cues: list[dict] | None = None, singing: list[dict] | None = None,
            cache_dir: Path | None = None, force: bool = False,
            usage: UsageTracker | None = None, note_language: str = "zh") -> dict:
    parts = prompts.chunks(segs)
    sections, summaries, title = [], [], ""
    for i, part in enumerate(parts, 1):
        lo, hi = part[0]["start"], part[-1]["end"]
        sc = [t for t in scenes if lo - 5 <= t <= hi + 5]
        cues = [c for c in (visual_cues or []) if lo <= c["time"] <= hi]
        cue_text = "\n".join(f"[{c['time']:.1f}] {c['text']}（命中：{c['phrase']}）" for c in cues) or "无"
        minutes = max((hi - lo) / 60, 1)
        target = max(1, round(minutes / 7))
        granularity = (f"这段约 {minutes:.0f} 分钟，划分为约 {target} 个小节（每节一般 5-10 分钟，"
                       f"短于 3 分钟的内容并入相邻小节）。")
        ctx = (f"视频总时长 {duration:.0f} 秒（{fmt_ts(duration)}）。"
               + (f"这是第 {i}/{len(parts)} 段，覆盖 {lo:.0f}-{hi:.0f} 秒，只整理这一段。" if len(parts) > 1 else ""))
        audio_demos = bool(prof.get("media", {}).get("audio_demos"))
        demo_hint = (prof.get("demo_hint", "值得反复看/听的示范片段") if audio_demos else
                     "必须为空数组；这类讲解课通过时间戳和关键画面回看，不单独截取音频")
        sung = [f"{r['start']:.0f}-{r['end']:.0f}" for r in (singing or []) if lo <= r["start"] <= hi]
        sung_text = (f"\n按音高检测到有人在唱或拖长音的时间段（秒），选 demos 时优先参考，起止要把整段包进去；"
                     f"有的没有转写文字：\n{'、'.join(sung)}\n") if sung and audio_demos else ""
        task = TASK.format(ctx=ctx, singing=sung_text, scenes=sc or "无", cues=cue_text, granularity=granularity,
                           demo_hint=demo_hint,
                           figure_hint=prof.get("figure_hint", "最有代表性的画面"),
                           language_instruction=prompts.output_language(note_language),
                           **prof["sections"])
        print(f"  · 调用 {model} 提取（{i}/{len(parts)}）…")
        data = llm.call_json(cl, model, prompts.messages(prof, part, task), cache_dir=cache_dir,
                             force=force, usage=usage, stage="analysis",
                             context={"part": i, "parts": len(parts)},
                             max_tokens=32000)  # a cut-off reply is paid for and then redone
        title = title or data.get("title", "")
        if data.get("summary"):
            summaries.append(data["summary"])
        sections.extend(data.get("sections") or [])
    notes = normalize({"title": title, "summary": " ".join(summaries), "sections": sections}, duration)
    if not prof.get("media", {}).get("audio_demos"):
        for section in notes["sections"]:
            section["demos"] = []
    return notes


def _items(raw) -> list[dict]:
    out = []
    for it in raw or []:
        if isinstance(it, str):  # old caches / fallback: plain strings without evidence
            it = {"text": it, "ev": []}
        if not isinstance(it, dict) or not str(it.get("text", "")).strip():
            continue
        ev = []
        for x in it.get("ev") or []:
            try:
                ev.append(int(x))
            except (TypeError, ValueError):
                continue
        out.append({"text": str(it["text"]).strip(), "ev": ev, "flags": list(it.get("flags") or [])})
    return out


def normalize(data: dict, duration: float) -> dict:
    """Clamp times, sort, fill missing fields so later stages can trust the structure."""
    clamp = lambda x, d=0.0: max(0.0, min(float(x if x is not None else d), duration))  # noqa: E731
    secs = []
    for s in data.get("sections", []):
        try:
            start, end = clamp(s.get("start")), clamp(s.get("end"), duration)
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        demos = []
        for d in s.get("demos") or []:
            try:
                ds, de = clamp(d["start"]), clamp(d["end"])
            except (KeyError, TypeError, ValueError):
                continue
            if de - ds >= 1:
                demos.append({"start": ds, "end": min(de, ds + 60), "desc": d.get("desc", "")})
        fig = s.get("figure") or {}
        try:
            ft = clamp(fig.get("time"), (start + end) / 2)
        except (TypeError, ValueError):
            ft = (start + end) / 2
        if not start <= ft <= end:
            ft = (start + end) / 2
        sec = {"title": s.get("title") or "未命名小节", "start": start, "end": end,
               "demos": demos, "figure": {"time": ft, "caption": fig.get("caption", "")}}
        for kind in ITEM_KINDS:
            sec[kind] = _items(s.get(kind))
        secs.append(sec)
    secs.sort(key=lambda s: s["start"])
    out = {"title": data.get("title") or "课程笔记", "summary": data.get("summary", ""), "sections": secs}
    for key in ("one_liner", "summary_points", "chapters", "homework", "practice", "quiz", "review", "quality"):
        if key in data:
            out[key] = data[key]
    return out


def assign_ids(notes: dict) -> None:
    """Stable item ids like s3.p2 / s3.m1 / s3.e1, used by organize and review."""
    letter = {"points": "p", "mistakes": "m", "exercises": "e"}
    for si, s in enumerate(notes["sections"], 1):
        for kind in ITEM_KINDS:
            for j, it in enumerate(s[kind], 1):
                it["id"] = f"s{si}.{letter[kind]}{j}"


def iter_items(notes: dict):
    for s in notes["sections"]:
        for kind in ITEM_KINDS:
            for it in s[kind]:
                yield s, kind, it


def fallback(segs: list[dict], duration: float, window: float = 180.0) -> dict:
    """--no-llm: fixed-length sections with transcript excerpts (for testing without a key)."""
    secs, t, n = [], 0.0, 1
    while t < duration:
        end = min(t + window, duration)
        part = [s for s in segs if t <= s["start"] < end]
        text = "".join(s["text"] for s in part)
        secs.append({
            "title": f"片段 {n}", "start": t, "end": end,
            "points": [{"text": text[:300] + ("…" if len(text) > 300 else ""),
                        "ev": [s["id"] for s in part[:3] if "id" in s]}] if text else [],
            "mistakes": [], "exercises": [], "demos": [],
            "figure": {"time": (t + end) / 2, "caption": "（未分析模式：取片段中点画面）"},
        })
        t, n = end, n + 1
    return normalize({"title": "课程笔记（未经 LLM 分析）", "summary": "", "sections": secs}, duration)
