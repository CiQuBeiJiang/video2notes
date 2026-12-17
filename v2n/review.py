"""Step 3: review the notes against the transcript — one call per transcript chunk, not per item.

The reply lists only problems, so it is short. Problems become flags listed in the review log.
Where the notes misreport the teacher (distorted, misheard) the item is rewritten with the
reviewer's version, keeping the old wording in the flag (`fixed_from`); the summary, homework,
practice and quiz written from the old wording are then brought in line (`propagate`). Where the
teacher said something wrong (contradiction) the item keeps the teacher's words plus a suggestion.
Missed key points are added and marked as added by the review.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from . import llm, prompts
from .analyze import ITEM_KINDS, iter_items

if TYPE_CHECKING:
    from .usage import UsageTracker

SAME_ITEM, SAME_SOURCE = 0.5, 0.45  # tuned with scripts/eval_review.py

TYPES = {
    "unsupported": "原文里找不到这个说法",
    "distorted": "和老师原意有出入",
    "contradiction": "与常见教学说法矛盾，建议向老师确认",
    "misheard": "可能是转写听错导致的",
}

TASK = """任务：你是审稿人。下面是根据上面转写稿写成的笔记条目（编号 | 依据句号 | 内容）。请逐条核对，只报告有问题的条目：
- unsupported：转写稿里找不到依据，像是编造的；
- distorted：有依据，但笔记和转写稿说的不一样：说偏、说反、夸大、数字或名词不对；
- contradiction：笔记如实记下了老师的话，但老师这句话本身与主流{label}教学明显矛盾（老师可能讲错或口误）。重点看：{focus}。笔记和转写稿对不上时用 distorted，不要用 contradiction；
- misheard：问题看起来来自转写错误（依据句带 `?` 或有明显同音错字），而不是老师讲错。
课后练习和自测题也要核对：加了老师没说过的次数、时长、方法，也算 unsupported。
另外列出这段课里老师明确强调、但笔记完全漏掉的重要内容（最多 3 条）。列之前先对照全部条目和「其他小节的笔记」：换个说法写过的、已有条目的补充细节、写错了的（应该报在 issues 里），都不算漏掉；客套话和课程预告也不算。
{language_instruction}

原则：拿不准就不要报；不要挑措辞、风格的毛病；没有问题就返回空数组。
输出：
{{
  "issues": [{{"id": "条目编号", "type": "unsupported|distorted|contradiction|misheard", "note": "一句话说明", "suggest": "改好后的整条内容，能直接替换原文（unsupported 可以不给）"}}],
  "missing": [{{"section": 小节序号, "kind": "points|mistakes|exercises", "text": "漏掉的内容", "ev": [句号], "nearest": "意思最接近的已有条目编号", "new": "比那条多出的关键信息；没有就不要列这一条"}}]
}}

笔记条目：
{items}"""


def section_parts(notes: dict, parts: list[list[dict]]) -> list[int]:
    """The transcript chunk each section is reviewed with: the last one that starts before it.
    Speech often begins seconds after 0:00 and chunks have pauses between them, so a section may
    start outside every chunk; it must still land in one, or it would silently go unreviewed."""
    starts = [p[0]["start"] for p in parts]
    return [max([i for i, t in enumerate(starts) if t <= s["start"] + 1], default=0)
            for s in notes["sections"]]


def review(notes: dict, segs: list[dict], prof: dict, *, cl, model: str,
           cache_dir: Path | None = None, force: bool = False,
           usage: UsageTracker | None = None, note_language: str = "zh") -> dict:
    report = {"model": model, "issues": [], "added": 0}
    parts = prompts.chunks(segs)
    owner = section_parts(notes, parts)
    for i, part in enumerate(parts, 1):
        hi = part[-1]["end"]
        rows, reach = [], hi
        for si, s in enumerate(notes["sections"], 1):
            if owner[si - 1] != i - 1:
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
        elif len(parts) > 1 and rows:
            rows.append("（下面是其他小节的笔记，不用审核，只用来判断哪些内容已经写过）")
            rows += [f"  其他小节 {si}：" + "；".join(it["text"] for kind in ITEM_KINDS for it in s[kind])
                     for si, s in enumerate(notes["sections"], 1) if owner[si - 1] != i - 1]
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


def _terms(text: str) -> set[str]:
    """Chinese character pairs, plus whole words and numbers for Latin text."""
    cjk = re.sub(r"[^\u3400-\u9fff]+", " ", text)
    pairs = {run[i:i + 2] for run in cjk.split() for i in range(len(run) - 1)}
    return pairs | {w for w in re.findall(r"[a-z]{4,}|\d+", text.lower())}


def _covered(text: str, by: str) -> float:
    terms = _terms(text)
    return len(terms & _terms(by)) / len(terms) if terms else 0.0


def already_noted(text: str, ev: list[int], notes: dict) -> bool:
    """Is this "missing" point in the notes already, in other words? Either most of its wording
    is in one item, or the items citing the same sentences together cover much of it."""
    items = [it for _s, _k, it in iter_items(notes)]
    if any(_covered(text, it["text"]) >= SAME_ITEM for it in items):
        return True
    near = [it["text"] for it in items if set(ev) & set(it["ev"])]
    return bool(near) and _covered(text, "。".join(near)) >= SAME_SOURCE


# "把“没式”改为“没事”" is an instruction; "把考虑天数增加到 28 天后……" is a sentence.
INSTRUCTION = re.compile(r"^(改为|改成|删除|change |replace |delete |should be|use )"
                         r"|^(把|将).{0,30}(改为|改成|换成|替换为|删掉|删除)"
                         r"|^(it )?should (say|read|be)", re.I)


def _grams(text: str) -> set[str]:
    text = re.sub(r"\s+", "", text.lower())
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def fixable(kind: str, old: str, new: str, said: str = "") -> bool:
    """Replace the item's text with the reviewer's version? Only where the notes misreport the
    teacher (not where the teacher is wrong), and only when it is a whole rewritten item,
    not an instruction ("把 A 改为 B") or a fragment that would drop the rest of the item.
    `said` is what the teacher said around the item: a number in the new wording must come from
    there or from the old wording, so a made-up "每天练 30 分钟" can't get in."""
    if kind not in ("distorted", "misheard") or not new or new == old or INSTRUCTION.match(new):
        return False
    # A correction fixes a word or a direction; it doesn't drop half the item or turn it into
    # something else, and it keeps much of the wording.
    if _numbers(new) - _numbers(old) - _numbers(said):
        return False
    a = _grams(old)
    kept = len(a & _grams(new)) / len(a) if a else 0
    return 0.6 * len(old) <= len(new) <= 2 * len(old) + 20 and kept >= 0.35


def apply(notes: dict, data: dict, segs: list[dict], report: dict) -> None:
    items = {it["id"]: it for _s, _k, it in iter_items(notes) if "id" in it}
    in_sections = set(items)
    by_id = {s["id"]: s for s in segs}
    extra = (notes.get("homework") or []) + (notes.get("practice") or []) + (notes.get("quiz") or [])
    items.update({x["id"]: x for x in extra if isinstance(x, dict) and "id" in x})
    for issue in data.get("issues") or []:
        it = items.get(str(issue.get("id")))
        kind = str(issue.get("type"))
        if it is None or kind not in TYPES:
            continue
        note = str(issue.get("note") or TYPES[kind]).strip()
        flag = {"type": f"review_{kind}", "note": f"{TYPES[kind]}：{note}" if note != TYPES[kind] else note}
        suggest = str(issue.get("suggest") or "").strip()
        near = [s["text"] for s in segs if it.get("ev") and any(
            abs(s["start"] - by_id[e]["start"]) <= 90 for e in it["ev"] if e in by_id)]
        if it["id"] in in_sections and fixable(kind, it["text"], suggest, " ".join(near)):
            # A wrong sentence left in the notes gets learned, even with a warning at the end, so
            # take the reviewer's version (right in all 20 planted cases) and keep the old one.
            # A contradiction is what the teacher really said: that stays, with the suggestion.
            first = next((f["fixed_from"] for f in it["flags"] if f.get("fixed_from")), it["text"])
            flag["fixed_from"] = first  # a second fix still shows what the notes first said
            report.setdefault("fixes", []).append({"id": it["id"], "old": it["text"], "new": suggest})
            it["text"] = suggest
            report["fixed"] = report.get("fixed", 0) + 1
        elif suggest:
            flag["suggest"] = suggest
        it["flags"].append(flag)
        report["issues"].append({"id": it["id"], "type": kind, "note": note})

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
        if not str(miss.get("new", "-")).strip() or already_noted(text, ev, notes):
            report["duplicates"] = report.get("duplicates", 0) + 1
            continue
        sec[kind].append({"id": f"s{si}.r{report['added'] + 1}", "text": text, "ev": ev,
                          "flags": [{"type": "review_added", "note": "审核补充：初稿漏掉的内容"}]})
        report["added"] += 1


DERIVED_TASK = """下面几条笔记要点已经按老师原话改正（旧 → 新）。课程摘要、作业、练习和自测题是根据旧写法生成的，
请找出其中仍然沿用旧错误的条目，按改正后的意思改写；没沿用错误的不要动，也不要加新内容。
{language_instruction}
只输出 JSON：{{"updates": [{{"id": "条目编号", "text": "改好后的完整内容（自测题写答案）"}}]}}

改正：
{fixes}

条目：
{derived}"""


def _derived(notes: dict) -> dict[str, tuple[dict | list, object]]:
    """Everything written from the items: id → (container, key) so it can be replaced in place."""
    out: dict[str, tuple] = {}
    if notes.get("one_liner"):
        out["one_liner"] = (notes, "one_liner")
    for i, _p in enumerate(notes.get("summary_points") or []):
        out[f"summary.{i + 1}"] = (notes["summary_points"], i)
    for key in ("homework", "practice"):
        for x in notes.get(key) or []:
            if isinstance(x, dict) and x.get("id"):
                out[x["id"]] = (x, "text")
    for q in notes.get("quiz") or []:
        if isinstance(q, dict) and q.get("id"):
            out[q["id"]] = (q, "a")
    return out


def propagate(notes: dict, report: dict, *, cl, model: str, cache_dir: Path | None = None,
              force: bool = False, usage: UsageTracker | None = None, note_language: str = "zh") -> int:
    """After items were corrected, fix the summary, homework, practice and quiz answers that still
    repeat the old mistake. One short call, only when something was corrected."""
    fixes = report.get("fixes") or []
    targets = _derived(notes)
    if not fixes or not targets:
        return 0
    rows = []
    for key, (box, slot) in targets.items():
        text = box[slot]
        if key.startswith("quiz."):
            q = next(x for x in notes["quiz"] if x.get("id") == key)
            text = f"问：{q.get('q', '')} 答：{q.get('a', '')}"
        rows.append(f"  {key} | {text}")
    messages = [{"role": "system", "content": "你负责让课程笔记前后一致。只输出 JSON。"},
                {"role": "user", "content": DERIVED_TASK.format(
                    language_instruction=prompts.output_language(note_language),
                    fixes="\n".join(f"  {f['id']}：{f['old']} → {f['new']}" for f in fixes),
                    derived="\n".join(rows))}]
    data = llm.call_json(cl, model, messages, cache_dir=cache_dir, force=force, usage=usage,
                         stage="review_derived", max_tokens=4000)
    changed = 0
    for up in data.get("updates") or []:
        key, new = str(up.get("id")), str(up.get("text") or "").strip()
        if key not in targets:
            continue
        box, slot = targets[key]
        old = str(box[slot])
        if not new or new == old or len(new) > 1.5 * len(old) + 30:
            continue
        box[slot] = new
        if isinstance(box, dict):
            box.setdefault("flags", []).append({"type": "review_distorted", "fixed_from": old,
                                                "note": "随改正后的要点一起改"})
        report.setdefault("derived_fixed", []).append({"id": key, "old": old, "new": new})
        changed += 1
    return changed
