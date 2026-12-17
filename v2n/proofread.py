"""Fix mis-heard technical terms in the transcript, keeping a traceable original → fixed record.

1. Free, local: apply the profile's known_fixes and the user's learned fixes.
2. One cheap LLM call per chunk: the model returns only term-level corrections
   (`{"fixes": [{"id": 41, "from": "软额", "to": "软腭"}]}`), never rewritten sentences.
3. A correction needed in two different lessons joins the learned list and is then fixed locally.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from . import llm, profile, prompts

if TYPE_CHECKING:
    from .usage import UsageTracker

TASK = """任务：只校对专业术语的同音/近音识别错误，例如「软额→软腭」「纯颤音→唇颤音」「怂肩→耸肩」。
参考术语表：{glossary}
规则：
- 只改明显听错的词，from 必须是该句原文中一字不差的片段，to 是改正后的词；不改语气词、不润色、不改写句子。
- 不确定就不要改。没有要改的就返回空数组。
输出：{{"fixes": [{{"id": 句号, "from": "原文片段", "to": "改正"}}]}}"""


def _apply(seg: dict, wrong: str, right: str, source: str) -> bool:
    if not wrong or wrong == right or wrong not in seg["text"]:
        return False
    seg.setdefault("raw", seg["text"])
    seg["text"] = seg["text"].replace(wrong, right)
    seg.setdefault("fixes", []).append({"from": wrong, "to": right, "by": source})
    return True


def apply_local(segs: list[dict], prof: dict) -> int:
    # Learned fixes become local rules only after the model made the same correction twice.
    learned = {k: v["to"] for k, v in profile.load_learned(prof).items()
               if isinstance(v, dict) and len(v.get("lessons", [])) >= 2}
    table = {**prof.get("known_fixes", {}), **learned}
    n = 0
    for seg in segs:
        for wrong, right in table.items():
            n += _apply(seg, wrong, right, "词表")
    return n


def proofread(segs: list[dict], prof: dict, *, cl=None, model: str | None = None,
              cache_dir: Path | None = None, force: bool = False,
              usage: UsageTracker | None = None, lesson: str | None = None) -> dict:
    """Mutates segs in place. Returns a report {local, llm, learned, fixes:[...]}."""
    local = apply_local(segs, prof)
    report = {"local": local, "llm": 0, "learned": [], "fixes": []}
    if cl is None:
        return report
    by_id = {s["id"]: s for s in segs}
    task = TASK.format(glossary="、".join(prof["glossary"]))
    parts = prompts.chunks(segs)
    seen = Counter()
    for i, part in enumerate(parts, 1):
        print(f"  · 术语校对（{i}/{len(parts)}）…")
        data = llm.call_json(cl, model, prompts.messages(prof, part, task), cache_dir=cache_dir,
                             force=force, usage=usage, stage="proofread",
                             context={"part": i, "parts": len(parts)}, temperature=0.0,
                             max_tokens=8000)
        for f in data.get("fixes") or []:
            try:
                seg = by_id[int(f["id"])]
                wrong, right = str(f["from"]).strip(), str(f["to"]).strip()
            except (KeyError, TypeError, ValueError):
                continue
            # Guard against rewrites: corrections must be short, term-sized edits.
            if not wrong or len(wrong) > 8 or len(right) > 8 or seg.get("sung"):  # lyrics aren't terms
                continue
            if _apply(seg, wrong, right, "模型"):
                report["llm"] += 1
                report["fixes"].append({"id": seg["id"], "from": wrong, "to": right})
                seen[(wrong, right)] += 1
    if lesson:
        # Remember which lessons needed each correction; once it shows up in two different
        # lessons it is applied locally for free (re-running the same lesson doesn't count).
        learned = profile.load_learned(prof)
        for wrong, right in seen:
            entry = learned.get(wrong)
            lessons = entry.get("lessons", []) if isinstance(entry, dict) and entry.get("to") == right else []
            if lesson not in lessons:
                lessons.append(lesson)
            learned[wrong] = {"to": right, "lessons": lessons}
            if len(lessons) >= 2:
                report["learned"].append(f"{wrong}→{right}")
        profile.save_learned(prof, learned)
    return report
