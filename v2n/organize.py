"""Step 2: one call over the extracted items (no transcript, so it is cheap) that merges small
same-topic sections, groups sections into chapters (following the slides when the screenshots
show them), drops cross-section duplicates and writes the summary, homework, practice and quiz."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from . import llm, prompts
from .analyze import ITEM_KINDS, assign_ids, iter_items
from .media import fmt_ts

if TYPE_CHECKING:
    from .usage import UsageTracker

TASK = """下面是一节{label}笔记的初稿（按时间顺序的小节和条目，条目前是编号；「画面」是该节截图的描述，可能包含课件上的文字）。
请做结构整理，只输出 JSON：
{{
  "title": "整节课标题（简短，如『气息支撑与共鸣』）",
  "one_liner": "一句话总结这节课",
  "summary": ["本课摘要，3-5 条，每条一句话，抓全局最重要的结论"],
  "merge": [{{"sections": [相邻的小节序号, ...], "title": "合并后的小节标题"}}],
  "chapters": [{{"title": "章名", "sections": [小节序号, ...]}}],
  "drop": ["与其他条目重复、应删除的条目编号"],
  "homework": ["老师明确布置的课后作业"],
  "practice": ["课上带着做过、值得回家重复的练习"],
  "quiz": [{{"q": "自测题", "a": "答案（一两句）"}}]
}}
要求：
- merge：把相邻、讲同一个主题或反复讲同一结论的小节合并（尤其是短于 3 分钟的），目标是全课约 {target} 个小节；不需要合并就空数组。
- chapters 用原始小节序号，每个序号恰好出现一次，章内按时间顺序。如果「画面」里出现了课件目录或各部分标题，
  优先按课件的结构分章、沿用课件的章名。小节不超过 3 个时只分 1 章；否则分 2-5 章，章名是比小节更大的主题。
- drop 只删除意思重复的条目（保留表述更好的那条），不要删除不重复的内容；没有就空数组。
- homework 只写老师明确说「课后/回去/作业」要做的；practice 写课上做过的练习或体验；两者都可以为空，不要重复。
- {quiz_rule}所有内容只能来自初稿：初稿没写的次数、时长、拍数、动作、方法一律不要加，老师没说练几遍就不要写数字。
- {language_instruction}

初稿：
{draft}"""


def _draft(notes: dict) -> str:
    lines = []
    for si, s in enumerate(notes["sections"], 1):
        lines.append(f"小节 {si}：{s['title']}（{fmt_ts(s['start'])}–{fmt_ts(s['end'])}）")
        cap = s.get("figure", {}).get("caption")
        if cap:
            lines.append(f"  画面：{cap}")
        for kind in ITEM_KINDS:
            for it in s[kind]:
                lines.append(f"  {it['id']} {it['text']}")
    return "\n".join(lines)


def organize(notes: dict, prof: dict, *, cl, model: str, cache_dir: Path | None = None,
             force: bool = False, usage: UsageTracker | None = None,
             note_language: str = "zh", quiz: int = 5) -> dict:
    duration = notes["sections"][-1]["end"] - notes["sections"][0]["start"] if notes["sections"] else 0
    target = max(1, round(duration / 60 / 7))
    messages = [{"role": "system", "content": f"你是一位{prof['role']}，擅长把课堂笔记整理得层次清楚、精炼。只输出 JSON。"},
                {"role": "user", "content": TASK.format(
                    label=prof["label"], target=target, draft=_draft(notes),
                    language_instruction=prompts.output_language(note_language),
                    quiz_rule=prompts.quiz_rule(quiz))}]
    print(f"  · 调用 {model} 整理结构…")
    data = llm.call_json(cl, model, messages, cache_dir=cache_dir, force=force, usage=usage,
                         stage="organize", max_tokens=12000)
    apply(notes, data)
    notes["quiz"] = notes["quiz"][:max(quiz, 0)]
    return data


def _merge_groups(data: dict, n: int) -> list[dict]:
    """Valid merge groups: ≥2 consecutive 0-based indices, not overlapping earlier groups."""
    groups, used = [], set()
    for g in data.get("merge") or []:
        try:
            idx = sorted({int(x) - 1 for x in g.get("sections") or []})
        except (TypeError, ValueError, AttributeError):
            continue
        if len(idx) < 2 or idx[0] < 0 or idx[-1] >= n or idx != list(range(idx[0], idx[-1] + 1)):
            continue
        if used & set(idx):
            continue
        used |= set(idx)
        groups.append({"idx": idx, "title": str(g.get("title") or "").strip()})
    return groups


def apply(notes: dict, data: dict) -> None:
    secs = notes["sections"]
    n = len(secs)

    # 1. Drop duplicate items (ids refer to the draft). A reply that wants half the notes gone is ignored.
    drop = {str(x) for x in data.get("drop") or []}
    total = sum(1 for _ in iter_items(notes))
    if len(drop) <= total // 2:
        for s in secs:
            for kind in ITEM_KINDS:
                s[kind] = [it for it in s[kind] if it.get("id") not in drop]

    # 2. Merge adjacent sections; remember where each original section went.
    groups = {g["idx"][0]: g for g in _merge_groups(data, n)}
    new, where, k = [], {}, 0
    while k < n:
        g = groups.get(k)
        if g:
            parts = [secs[j] for j in g["idx"]]
            merged = dict(parts[0])
            merged["title"] = g["title"] or parts[0]["title"]
            merged["start"], merged["end"] = parts[0]["start"], parts[-1]["end"]
            for kind in ITEM_KINDS:
                merged[kind] = [it for p in parts for it in p[kind]]
            merged["demos"] = [d for p in parts for d in p.get("demos", [])]
            merged["merged_from"] = [p["title"] for p in parts]
            for j in g["idx"]:
                where[j] = len(new)
            new.append(merged)
            k = g["idx"][-1] + 1
        else:
            where[k] = len(new)
            new.append(secs[k])
            k += 1
    notes["sections"] = new
    assign_ids(notes)  # review refers to the final layout
    m = len(new)

    # 3. Chapters (given in original numbering): map through the merge, keep each section once,
    #    and put any section the model forgot into the chapter nearest in time.
    chapters, seen = [], set()
    for ch in data.get("chapters") or []:
        idx = []
        for x in ch.get("sections") or []:
            try:
                j = where.get(int(x) - 1)
            except (TypeError, ValueError):
                continue
            if j is not None and j not in seen:
                idx.append(j)
                seen.add(j)
        if idx:
            chapters.append({"title": str(ch.get("title") or "").strip() or "未命名章节", "sections": sorted(idx)})
    for j in range(m):
        if j in seen:
            continue
        if not chapters:
            chapters.append({"title": "课程内容", "sections": []})
        best = min(chapters, key=lambda c: min((abs(i - j) for i in c["sections"]), default=m))
        best["sections"] = sorted(best["sections"] + [j])
    chapters.sort(key=lambda c: c["sections"][0] if c["sections"] else m)
    notes["chapters"] = chapters

    if data.get("title"):
        notes["title"] = str(data["title"])
    notes["one_liner"] = str(data.get("one_liner") or "")
    notes["summary_points"] = [str(x) for x in data.get("summary") or [] if x]

    def _list(key: str) -> list[dict]:
        vals = [x for x in data.get(key) or [] if x]
        return [{"id": f"{key}.{i}", "text": str(x), "flags": []} for i, x in enumerate(vals, 1)]

    notes["homework"] = _list("homework")
    notes["practice"] = _list("practice")
    notes["quiz"] = [{"id": f"quiz.{i}", "q": str(q.get("q", "")), "a": str(q.get("a", "")), "flags": []}
                     for i, q in enumerate((q for q in data.get("quiz") or []
                                            if isinstance(q, dict) and q.get("q")), 1)]


def default_structure(notes: dict) -> None:
    """--no-llm: one chapter, no summary/quiz."""
    notes["chapters"] = [{"title": "课程内容", "sections": list(range(len(notes["sections"])))}]
    notes.setdefault("one_liner", "")
    for key in ("summary_points", "homework", "practice", "quiz"):
        notes.setdefault(key, [])
