"""Step 3: review the notes against the transcript — one call per transcript chunk, not per item.

The reply lists only problems, so it is short. Problems become flags (and optional suggested
wording) shown next to the item; nothing is deleted automatically. Missed key points are added
and marked as added by the review.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from . import llm, prompts
from .analyze import ITEM_KINDS, iter_items

if TYPE_CHECKING:
    from .usage import UsageTracker

TYPES = {
    "unsupported": "原文里找不到这个说法",
    "distorted": "和老师原意有出入",
    "contradiction": "与常见教学说法矛盾，建议向老师确认",
    "misheard": "可能是转写听错导致的",
}

TASK = """任务：你是审稿人。下面是根据上面转写稿写成的笔记条目（编号 | 依据句号 | 内容）。请逐条核对，只报告有问题的条目：
- unsupported：转写稿里找不到依据，像是编造的；
- distorted：有依据，但意思被说偏、说反或夸大了；
- contradiction：说法本身与主流{label}教学明显矛盾。重点看：{focus}；
- misheard：问题看起来来自转写错误（依据句带 `?` 或有明显同音错字），而不是老师讲错。
课后练习和自测题也要核对：加了老师没说过的次数、时长、方法，也算 unsupported。
另外列出这段课里老师明确强调、但笔记完全漏掉的重要内容（最多 3 条）。
{language_instruction}

原则：拿不准就不要报；不要挑措辞、风格的毛病；没有问题就返回空数组。
输出：
{{
  "issues": [{{"id": "条目编号", "type": "unsupported|distorted|contradiction|misheard", "note": "一句话说明", "suggest": "建议改成的说法（可选）"}}],
  "missing": [{{"section": 小节序号, "kind": "points|mistakes|exercises", "text": "漏掉的内容", "ev": [句号]}}]
}}

笔记条目：
{items}"""


def review(notes: dict, segs: list[dict], prof: dict, *, cl, model: str,
           cache_dir: Path | None = None, force: bool = False,
           usage: UsageTracker | None = None, note_language: str = "zh") -> dict:
    report = {"model": model, "issues": [], "added": 0}
    parts = prompts.chunks(segs)
    for i, part in enumerate(parts, 1):
        lo, hi = part[0]["start"], part[-1]["end"]
        rows, reach = [], hi
        for si, s in enumerate(notes["sections"], 1):
            if not (lo - 1 <= s["start"] <= hi):  # each section is reviewed with the chunk it starts in
                continue
            reach = max(reach, s["end"])
            rows.append(f"小节 {si}：{s['title']}")
            for kind in ITEM_KINDS:
                for it in s[kind]:
                    ev = ",".join(str(x) for x in it["ev"]) or "无"
                    rows.append(f"  {it['id']} | #{ev} | {it['text']}")
        if i == len(parts) and len(parts) > 1 and (notes.get("homework") or notes.get("practice")
                                                   or notes.get("quiz")):
            # The lesson-wide lists draw on the whole lesson but only the last chunk is above, so
            # give the reviewer every note item as their reference instead of the missing transcript.
            rows.append("（下面的课后作业、练习和自测题汇总自全课，上面转写稿只是最后一段；请对照这份全课笔记核对，"
                        "笔记和转写稿里都没有的内容才算 unsupported）")
            for si, s in enumerate(notes["sections"], 1):
                rows.append(f"  全课笔记·小节 {si}：" + "；".join(it["text"] for kind in ITEM_KINDS for it in s[kind]))
        if i == len(parts):  # the lesson-wide review list goes with the last chunk
            for p in notes.get("homework") or []:
                rows.append(f"  {p['id']} | 课后作业 | {p['text']}")
            for p in notes.get("practice") or []:
                rows.append(f"  {p['id']} | 课堂练习 | {p['text']}")
            for q in notes.get("quiz") or []:
                rows.append(f"  {q['id']} | 自测题 | {q['q']} 答：{q['a']}")
        if not rows:
            continue
        task = TASK.format(label=prof["label"], focus=prof.get("review_focus", "专业说法是否正确"),
                           items="\n".join(rows),
                           language_instruction=prompts.output_language(note_language))
        # A section that runs past this chunk: append the rest of its transcript after the shared
        # prefix (so the cache still hits) instead of flagging its later items as unsupported.
        extra = [x for x in segs if hi < x["start"] <= reach]
        if extra:
            task += "\n\n转写稿（续，上面的小节延伸到这里）：\n" + "\n".join(prompts.line(x) for x in extra)
        print(f"  · 调用 {model} 审核（{i}/{len(parts)}）…")
        data = llm.call_json(cl, model, prompts.messages(prof, part, task), cache_dir=cache_dir,
                             force=force, usage=usage, stage="review",
                             context={"part": i, "parts": len(parts)}, temperature=0.1,
                             max_tokens=12000)  # Pro models think before answering
        apply(notes, data, segs, report)
    return report


def apply(notes: dict, data: dict, segs: list[dict], report: dict) -> None:
    items = {it["id"]: it for _s, _k, it in iter_items(notes) if "id" in it}
    extra = (notes.get("homework") or []) + (notes.get("practice") or []) + (notes.get("quiz") or [])
    items.update({x["id"]: x for x in extra if isinstance(x, dict) and "id" in x})
    for issue in data.get("issues") or []:
        it = items.get(str(issue.get("id")))
        kind = str(issue.get("type"))
        if it is None or kind not in TYPES:
            continue
        note = str(issue.get("note") or TYPES[kind]).strip()
        flag = {"type": f"review_{kind}", "note": f"{TYPES[kind]}：{note}" if note != TYPES[kind] else note}
        if issue.get("suggest"):
            flag["suggest"] = str(issue["suggest"]).strip()
        it["flags"].append(flag)
        report["issues"].append({"id": it["id"], "type": kind, "note": note})

    by_id = {s["id"]: s for s in segs}
    for miss in data.get("missing") or []:
        try:
            si = int(miss["section"])
            sec = notes["sections"][si - 1]
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if si < 1:
            continue
        kind = miss.get("kind") if miss.get("kind") in ITEM_KINDS else "points"
        text = str(miss.get("text") or "").strip()
        ev = [int(x) for x in miss.get("ev") or [] if str(x).isdigit() and int(x) in by_id]
        if not text:
            continue
        sec[kind].append({"id": f"s{si}.r{report['added'] + 1}", "text": text, "ev": ev,
                          "flags": [{"type": "review_added", "note": "审核补充：初稿漏掉的内容"}]})
        report["added"] += 1
