"""Course-type profiles (v2n/profiles/*.json) plus the per-user list of learned transcription fixes."""
from __future__ import annotations

import json
from pathlib import Path

PROFILE_DIR = Path(__file__).with_name("profiles")
USER_DIR = Path(__file__).resolve().parent.parent / "user_data"


def load(name: str = "vocal") -> dict:
    path = Path(name) if name.endswith(".json") else PROFILE_DIR / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"找不到 profile：{path}")
    prof = json.loads(path.read_text(encoding="utf-8"))
    prof.setdefault("glossary", [])
    prof.setdefault("known_fixes", {})
    prof.setdefault("sections", {"points": "核心知识点", "mistakes": "常见错误", "exercises": "练习"})
    return prof


def whisper_prompt(prof: dict) -> str:
    """Whisper only reads ~200 tokens of prompt: context sentence + the most important terms."""
    terms = "、".join(prof["glossary"][:40])
    return f"{prof.get('whisper_prompt', '')}术语：{terms}。"


def learned_path(prof: dict) -> Path:
    return USER_DIR / f"learned_fixes_{prof['name']}.json"


def load_learned(prof: dict) -> dict:
    path = learned_path(prof)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def save_learned(prof: dict, learned: dict) -> None:
    path = learned_path(prof)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(learned, ensure_ascii=False, indent=1), encoding="utf-8")
