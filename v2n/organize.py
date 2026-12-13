"""Step 2: one call over the extracted items (no transcript, so it is cheap) that groups sections
into chapters, drops cross-section duplicates and writes the summary, practice list and quiz."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from . import llm
from .analyze import ITEM_KINDS, iter_items
from .media import fmt_ts

if TYPE_CHECKING:
    from .usage import UsageTracker

TASK = """下面是一节{label}笔记的初稿（按时间顺序的小节和条目，条目前是编号）。请做结构整理，只输出 JSON：
{{
  "title": "整节课标题（简短，如『气息支撑与共鸣』）",
  "one_liner": "一句话总结这节课",
  "summary": ["本课摘要，3-5 条，每条一句话，抓全局重点"],
  "chapters": [{{"title": "一、按主题归类的章名", "sections": [小节序号, ...]}}],
  "drop": ["与其他条目重复、应删除的条目编号"],
  "practice": ["课后练习清单，每条具体到怎么练、练多久或几遍"],
  "quiz": [{{"q": "自测题", "a": "答案（一两句）"}}]
}}
要求：
- chapters：每个小节序号恰好出现一次，章内小节按时间顺序。小节不超过 3 个时只分 1 章；小节较多时分 2-4 章，
  每章至少 2 个小节。章名是比小节更大的主题，不要和某个小节同名。
- drop 只删除意思重复的条目（保留表述更好的那条），不要删除不重复的内容；没有就空数组。
- practice 3-6 条，quiz 3-5 题，只能使用初稿里已有的内容：初稿没写的次数、时长、拍数、动作、方法一律不要加。
  老师没说练几遍，就不要写数字。

初稿：
{draft}"""


def _draft(notes: dict) -> str:
    lines = []
    for si, s in enumerate(notes["sections"], 1):
        lines.append(f"小节 {si}：{s['title']}（{fmt_ts(s['start'])}–{fmt_ts(s['end'])}）")
        for kind in ITEM_KINDS:
            for it in s[kind]:
                lines.append(f"  {it['id']} {it['text']}")
    return "\n".join(lines)


def organize(notes: dict, prof: dict, *, cl, model: str, cache_dir: Path | None = None,
             force: bool = False, usage: UsageTracker | None = None) -> dict:
    messages = [{"role": "system", "content": f"你是一位{prof['role']}，擅长把课堂笔记整理得层次清楚。只输出 JSON。"},
                {"role": "user", "content": TASK.format(label=prof["label"], draft=_draft(notes))}]
    print(f"  · 调用 {model} 整理结构…")
    data = llm.call_json(cl, model, messages, cache_dir=cache_dir, force=force, usage=usage,
                         stage="organize", max_tokens=4000)
    apply(notes, data)
    return data


def apply(notes: dict, data: dict) -> None:
    n = len(notes["sections"])
    # Chapters: keep valid, unseen section numbers; put any section the model forgot into the
    # chapter whose sections are nearest in time, so nothing silently disappears.
    chapters, seen = [], set()
    for ch in data.get("chapters") or []:
        idx = []
        for x in ch.get("sections") or []:
            try:
                k = int(x) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= k < n and k not in seen:
                idx.append(k)
                seen.add(k)
        if idx:
            chapters.append({"title": str(ch.get("title") or "").strip() or "未命名章节", "sections": sorted(idx)})
    for k in range(n):
        if k in seen:
            continue
        if not chapters:
            chapters.append({"title": "课程内容", "sections": []})
        best = min(chapters, key=lambda c: min((abs(j - k) for j in c["sections"]), default=n))
        best["sections"] = sorted(best["sections"] + [k])
    chapters.sort(key=lambda c: c["sections"][0] if c["sections"] else n)
    notes["chapters"] = chapters

    drop = {str(x) for x in data.get("drop") or []}
    total = sum(1 for _ in iter_items(notes))
    if len(drop) <= total // 2:  # a reply that wants to delete half the notes is ignored
        for s in notes["sections"]:
            for kind in ITEM_KINDS:
                s[kind] = [it for it in s[kind] if it.get("id") not in drop]

    if data.get("title"):
        notes["title"] = str(data["title"])
    notes["one_liner"] = str(data.get("one_liner") or "")
    notes["summary_points"] = [str(x) for x in data.get("summary") or [] if x]
    notes["practice"] = [{"id": f"practice.{i}", "text": str(x), "flags": []}
                         for i, x in enumerate((x for x in data.get("practice") or [] if x), 1)]
    notes["quiz"] = [{"id": f"quiz.{i}", "q": str(q.get("q", "")), "a": str(q.get("a", "")), "flags": []}
                     for i, q in enumerate((q for q in data.get("quiz") or []
                                            if isinstance(q, dict) and q.get("q")), 1)]


def default_structure(notes: dict) -> None:
    """--no-llm: one chapter, no summary/quiz."""
    notes["chapters"] = [{"title": "课程内容", "sections": list(range(len(notes["sections"])))}]
    notes.setdefault("one_liner", "")
    notes.setdefault("summary_points", [])
    notes.setdefault("practice", [])
    notes.setdefault("quiz", [])
