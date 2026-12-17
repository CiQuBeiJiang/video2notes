"""Free, local check that every note item is backed by the transcript sentences it cites."""
from __future__ import annotations

import re

from .analyze import iter_items

_STRIP = re.compile(r"[\s，。！？；：、“”‘’「」『』（）()《》,.!?;:'\"\-—…·]+")
_EAST_ASIAN = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_LATIN = re.compile(r"[A-Za-z]")


def _bigrams(text: str) -> set[str]:
    t = _STRIP.sub("", text)
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) > 1 else ({t} if t else set())


def overlap(item: str, source: str) -> float:
    """Share of the item's character bigrams that also occur in the cited sentences.
    Paraphrases still share key terms, so a very low score means the citation doesn't fit."""
    a, b = _bigrams(item), _bigrams(source)
    return len(a & b) / len(a) if a else 0.0


def _dominant_script(text: str) -> str | None:
    """Return the dominant writing system when it is clear enough to compare safely."""
    east_asian = len(_EAST_ASIAN.findall(text))
    latin = len(_LATIN.findall(text))
    total = east_asian + latin
    if total < 4:
        return None
    if east_asian / total >= 0.65:
        return "east_asian"
    if latin / total >= 0.65:
        return "latin"
    return None


def cross_language(item: str, source: str) -> bool:
    """True when a lexical overlap score would compare different writing systems."""
    item_script = _dominant_script(item)
    source_script = _dominant_script(source)
    return bool(item_script and source_script and item_script != source_script)


def flag(it: dict, kind: str, note: str) -> None:
    if not any(f["type"] == kind for f in it["flags"]):
        it["flags"].append({"type": kind, "note": note})


def check(notes: dict, segs: list[dict], min_overlap: float = 0.12, slack: float = 30.0) -> dict:
    """Attach flags in place; return counts for the quality report."""
    by_id = {s["id"]: s for s in segs}
    stats = {"items": 0, "no_evidence": 0, "weak_evidence": 0, "low_confidence": 0,
             "cross_language_skipped": 0}
    for sec, _kind, it in iter_items(notes):
        stats["items"] += 1
        ev = [by_id[i] for i in it["ev"] if i in by_id]
        it["ev"] = [s["id"] for s in ev]
        if not ev:
            flag(it, "no_evidence", "未找到原文依据")
            stats["no_evidence"] += 1
            continue
        it["at"] = ev[0]["start"]
        it["quote"] = " ".join(s["text"] for s in ev)[:160]
        # A review fix of a misheard word no longer matches the (still misheard) transcript;
        # judge the citation by what the item said before the fix.
        said = next((f["fixed_from"] for f in it["flags"] if f.get("fixed_from")), it["text"])
        outside = all(s["end"] < sec["start"] - slack or s["start"] > sec["end"] + slack for s in ev)
        translated = cross_language(said, it["quote"])
        if translated:
            stats["cross_language_skipped"] += 1
        if outside or (not translated and overlap(said, it["quote"]) < min_overlap):
            flag(it, "weak_evidence", "引用的原句和这条内容对不上")
            stats["weak_evidence"] += 1
        bad = [s for s in ev if s.get("suspect")]
        if bad:
            flag(it, "low_confidence", f"依据句转写可能有误（{bad[0]['suspect']}）")
            stats["low_confidence"] += 1
    return stats
