"""Course-type profiles (v2n/profiles/*.json) plus the per-user list of learned transcription fixes."""
from __future__ import annotations

import json
from pathlib import Path

PROFILE_DIR = Path(__file__).with_name("profiles")
USER_DIR = Path(__file__).resolve().parent.parent / "user_data"

VOCAL_TERMS = (
    "声乐", "唱歌", "歌唱", "发声", "声带", "共鸣", "喉位", "音阶", "练声",
    "气息支撑", "软腭", "母音", "换声区",
    "voice lesson", "singing", "singer", "vocal", "chest voice", "head voice",
    "breath support", "diaphragmatic breath", "resonance",
)
MACHINE_LEARNING_TERMS = (
    "机器学习", "线性回归", "逻辑回归", "梯度下降", "神经网络", "训练集", "损失函数",
    "machine learning", "linear regression", "logistic regression", "gradient descent",
    "neural network", "training set", "loss function", "least squares", "hyperplane",
    "classification", "clustering", "supervised learning", "unsupervised learning",
)


def detect(source_name: str, segs: list[dict] | None = None) -> str:
    """Infer a lightweight internal profile; this is not exposed as a user-facing category."""
    title = source_name.lower()
    transcript = " ".join(str(s.get("text") or "") for s in (segs or [])).lower()

    def score(terms: tuple[str, ...]) -> int:
        return sum(4 * title.count(term) + transcript.count(term) for term in terms)

    vocal = score(VOCAL_TERMS)
    machine_learning = score(MACHINE_LEARNING_TERMS)
    if vocal >= 2 and vocal > machine_learning:
        return "vocal"
    if machine_learning >= 2 and machine_learning > vocal:
        return "machine_learning"
    return "general"


def load(name: str = "general") -> dict:
    path = Path(name) if name.endswith(".json") else PROFILE_DIR / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"找不到 profile：{path}")
    prof = json.loads(path.read_text(encoding="utf-8"))
    prof.setdefault("glossary", [])
    prof.setdefault("known_fixes", {})
    prof.setdefault("sections", {"points": "核心知识点", "mistakes": "常见错误", "exercises": "练习"})
    prof.setdefault("media", {"audio_demos": False})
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
