"""Timestamped transcription. Prefers mlx-whisper (Apple Silicon), falls back to faster-whisper."""
from __future__ import annotations

import platform
from pathlib import Path

PROMPT_ZH = "以下是一节声乐课的录音，老师用普通话讲解发声、气息、共鸣和咬字。"

MLX_MODELS = {
    "tiny": "mlx-community/whisper-tiny",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "turbo": "mlx-community/whisper-large-v3-turbo",
}


def _pick_backend(backend: str) -> str:
    if backend != "auto":
        return backend
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        try:
            import mlx_whisper  # noqa: F401
            return "mlx"
        except ImportError:
            pass
    return "faster"


def transcribe(wav: Path, model: str = "turbo", language: str = "zh",
               backend: str = "auto") -> list[dict]:
    """Return [{start, end, text}] in seconds."""
    backend = _pick_backend(backend)
    prompt = PROMPT_ZH if language.startswith("zh") else None
    print(f"  · 转写后端: {backend}, 模型: {model}")

    if backend == "mlx":
        import mlx_whisper
        repo = MLX_MODELS.get(model, model)
        res = mlx_whisper.transcribe(
            str(wav), path_or_hf_repo=repo, language=language,
            initial_prompt=prompt, condition_on_previous_text=False,
            word_timestamps=True, verbose=False,  # shows a progress bar
        )
        segs = res["segments"]
    else:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise SystemExit("未安装转写后端：pip install mlx-whisper（Apple Silicon）或 faster-whisper") from e
        fw_model = "large-v3-turbo" if model == "turbo" else model
        wm = WhisperModel(fw_model, device="auto", compute_type="int8")
        it, _ = wm.transcribe(str(wav), language=language, initial_prompt=prompt,
                              vad_filter=True, condition_on_previous_text=False,
                              word_timestamps=True)
        segs = [{"start": s.start, "end": s.end, "text": s.text,
                 "words": [{"start": w.start, "end": w.end, "word": w.word} for w in (s.words or [])]}
                for s in it]

    out = []
    for s in _split_sentences(segs):
        text = s["text"].strip()
        if text:
            out.append({"start": round(float(s["start"]), 2),
                        "end": round(float(s["end"]), 2), "text": text})
    return out


_PUNCT = "，。！？；,.!?;"


def _split_sentences(segs: list[dict], max_len: int = 40) -> list[dict]:
    """Whisper segments can span ~30 s; split them at punctuation using word timestamps
    so every line in the transcript carries a precise time."""
    out = []
    for s in segs:
        words = s.get("words") or []
        if not words:
            out.append(s)
            continue
        cur, start = "", None
        for w in words:
            if start is None:
                start = w["start"]
            cur += w["word"]
            if (w["word"].strip() and w["word"].strip()[-1] in _PUNCT and len(cur.strip()) >= 6) \
                    or len(cur.strip()) >= max_len:
                out.append({"start": start, "end": w["end"], "text": cur})
                cur, start = "", None
        if cur.strip():
            out.append({"start": start, "end": words[-1]["end"], "text": cur})
    return out
