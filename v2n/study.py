"""Spaced review of the quiz questions, and search, across every remembered lesson.

A question moves up one box each time it is remembered and comes back after a longer gap;
forgetting it sends it back to the first box and keeps it due until it is answered right.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date, timedelta
from pathlib import Path

INTERVALS = (1, 3, 7, 14, 30, 60)  # days until the next review, by box
ITEM_LABELS = {"points": "要点", "mistakes": "易错", "exercises": "练习"}


def card_id(out: Path | str, question: str) -> str:
    return hashlib.sha1(f"{out}\n{question}".encode()).hexdigest()[:16]


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def cards(lessons: list[tuple[Path, dict]], store: dict, today: date | None = None) -> list[dict]:
    """Every quiz question with its state: wrong (forgot last time), due, new or later."""
    now = (today or date.today()).isoformat()
    out = []
    for index, (folder, notes) in enumerate(lessons):
        for q in notes.get("quiz") or []:
            if not isinstance(q, dict) or not q.get("q"):
                continue
            cid = card_id(folder, str(q["q"]))
            seen = store.get(cid)
            state = ("new" if not seen else "wrong" if seen.get("last") == "wrong"
                     else "due" if seen.get("due", "") <= now else "later")
            out.append({"id": cid, "lesson": index, "lesson_title": str(notes.get("title") or folder.name),
                        "q": str(q["q"]), "a": str(q.get("a") or ""), "state": state,
                        "due": (seen or {}).get("due", ""), "right": (seen or {}).get("right", 0),
                        "wrong": (seen or {}).get("wrong", 0),
                        "doubtful": bool(q.get("flags"))})
    order = {"wrong": 0, "due": 1, "new": 2, "later": 3}
    return sorted(out, key=lambda c: (order[c["state"]], c["due"]))


def move(path: Path, old_out: Path | str, new_out: Path | str, questions: list[str]) -> int:
    """A renamed lesson folder keeps its review history (card ids include the folder)."""
    store = load(path)
    moved = 0
    for q in questions:
        old, new = card_id(old_out, q), card_id(new_out, q)
        if old in store and new not in store:
            store[new] = store.pop(old)
            moved += 1
    if moved:
        _save(path, store)
    return moved


def grade(path: Path, cid: str, remembered: bool, today: date | None = None) -> dict:
    now = today or date.today()
    store = load(path)
    c = store.get(cid) or {"box": 0, "right": 0, "wrong": 0}
    if remembered:
        c["due"] = (now + timedelta(days=INTERVALS[min(c["box"], len(INTERVALS) - 1)])).isoformat()
        c["box"] = min(c["box"] + 1, len(INTERVALS) - 1)
        c["right"] += 1
    else:
        c["due"], c["box"] = now.isoformat(), 0
        c["wrong"] += 1
    c["last"] = "right" if remembered else "wrong"
    store[cid] = c
    _save(path, store)
    return c


def anki_text(chosen: list[dict]) -> str:
    """Tab-separated notes with the header lines Anki's own File → Import understands."""
    def field(text: str) -> str:
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
        return text.replace("\t", " ").replace("\r", "").replace("\n", "<br>")

    head = ["#separator:tab", "#html:true", "#notetype:Basic", "#deck column:3"]
    rows = []
    for c in chosen:
        deck = "课刻::" + " ".join(c["lesson_title"].replace("::", " ").split())
        rows.append("\t".join([field(c["q"]), field(c["a"]), field(deck)]))
    return "\n".join(head + rows) + "\n"


def _transcript(folder: Path) -> list[dict]:
    for name in ("transcript_fixed.json", "transcript.json"):
        try:
            data = json.loads((folder / "cache" / name).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, list):
            return [s for s in data if isinstance(s, dict)]
    return []


def search(lessons: list[tuple[Path, dict]], query: str, spoken_limit: int = 8) -> list[dict]:
    """Lessons whose notes or transcript contain every word of the query, with the places."""
    words = query.lower().split()
    if not words:
        return []

    def hit(text) -> bool:
        low = str(text or "").lower()
        return all(w in low for w in words)

    results = []
    for index, (folder, notes) in enumerate(lessons):
        found = []
        for si, sec in enumerate(notes.get("sections") or []):
            title = str(sec.get("title") or "")
            if hit(title):
                found.append({"kind": "小节", "section": si, "where": title, "text": title,
                              "at": float(sec.get("start") or 0)})
            for kind, label in ITEM_LABELS.items():
                for it in sec.get(kind) or []:
                    text = it.get("text") if isinstance(it, dict) else it
                    if hit(text):
                        at = it.get("at") if isinstance(it, dict) else None
                        found.append({"kind": label, "section": si, "where": title, "text": str(text),
                                      "at": float(at if at is not None else sec.get("start") or 0)})
        spoken = [{"kind": "原话", "section": None, "where": "", "text": str(s["text"]),
                   "at": float(s.get("start") or 0)} for s in _transcript(folder) if hit(s.get("text"))]
        if found or spoken:
            results.append({"lesson": index, "title": str(notes.get("title") or folder.name),
                            "article": notes.get("source_type") == "article",
                            "hits": found, "spoken": spoken[:spoken_limit], "spoken_total": len(spoken)})
    return sorted(results, key=lambda r: -(len(r["hits"]) * 3 + r["spoken_total"]))
