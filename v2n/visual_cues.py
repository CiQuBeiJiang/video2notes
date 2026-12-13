"""Find transcript phrases that indicate visually important moments."""
from __future__ import annotations

import json
from pathlib import Path


DEFAULT_LIBRARY = Path(__file__).with_name("visual_cues.json")


def load_library(path: Path | None = None) -> dict:
    source = path or DEFAULT_LIBRARY
    return json.loads(source.read_text(encoding="utf-8"))


def find_cues(segs: list[dict], library_path: Path | None = None) -> list[dict]:
    """Return one weighted visual cue per matching transcript segment."""
    library = load_library(library_path)
    hits = []
    for seg in segs:
        text = str(seg.get("text", ""))
        matches = []
        for group, config in library.items():
            weight = int(config.get("weight", 1))
            for phrase in config.get("phrases", []):
                if phrase and phrase in text:
                    matches.append((weight, group, phrase))
        if not matches:
            continue
        weight, group, phrase = max(matches, key=lambda item: (item[0], len(item[2])))
        start, end = float(seg.get("start", 0)), float(seg.get("end", 0))
        hits.append({
            "time": round(end + 0.5, 2),
            "start": start,
            "end": end,
            "group": group,
            "weight": weight,
            "phrase": phrase,
            "text": text,
        })
    return hits
