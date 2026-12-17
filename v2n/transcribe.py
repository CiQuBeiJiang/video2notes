"""Timestamped transcription. Prefers mlx-whisper (Apple Silicon), falls back to faster-whisper."""
from __future__ import annotations

import math
import platform
import re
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
               backend: str = "auto", prompt: str | None = None) -> list[dict]:
    """Return [{start, end, text, conf, no_speech}] in seconds.

    `prompt` (profile context + glossary) biases Whisper towards the course's terms. Note that
    Whisper only applies it to the first 30 s window when condition_on_previous_text is off,
    which is why proofread.py corrects terms afterwards."""
    backend = _pick_backend(backend)
    language_code = None if not language or language.lower() == "auto" else language
    if prompt is None:
        prompt = PROMPT_ZH if language_code and language_code.startswith("zh") else None
    print(f"  · 转写后端: {backend}, 模型: {model}, 语言: {language_code or '自动识别'}")

    if backend == "mlx":
        import mlx_whisper
        repo = MLX_MODELS.get(model, model)
        res = mlx_whisper.transcribe(
            str(wav), path_or_hf_repo=repo, language=language_code,
            initial_prompt=prompt, condition_on_previous_text=False,
            word_timestamps=True, verbose=False,  # shows a progress bar
            hallucination_silence_threshold=2.0,  # skip text invented over long silences/music
        )
        segs = res["segments"]
    else:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise SystemExit("未安装转写后端：pip install mlx-whisper（Apple Silicon）或 faster-whisper") from e
        fw_model = "large-v3-turbo" if model == "turbo" else model

        def run(device: str) -> list:
            wm = WhisperModel(fw_model, device=device, compute_type="int8")
            it, info = wm.transcribe(str(wav), language=language_code, initial_prompt=prompt,
                                     vad_filter=True, condition_on_previous_text=False,
                                     word_timestamps=True)
            done, shown = [], -5
            for s in it:  # decoding happens here, so this is also where a broken GPU setup fails
                done.append(s)
                percent = int(min(s.end / max(info.duration, 1), 1) * 100)
                if percent >= shown + 5:
                    shown = percent
                    print(f"  · 语音识别 {percent}%", flush=True)
            return done

        try:
            found = run("auto")
        except (RuntimeError, OSError) as e:  # an NVIDIA card without the CUDA libraries installed
            print(f"  · 显卡用不了，改用处理器识别（{str(e)[:80]}）", flush=True)
            found = run("cpu")
        segs = [{"start": s.start, "end": s.end, "text": s.text,
                 "avg_logprob": s.avg_logprob, "no_speech_prob": s.no_speech_prob,
                 "words": [{"start": w.start, "end": w.end, "word": w.word,
                            "probability": w.probability} for w in (s.words or [])]}
                for s in found]

    out = []
    for s in _split_sentences(segs):
        text = s["text"].strip()
        if text:
            out.append({"start": round(float(s["start"]), 2),
                        "end": round(float(s["end"]), 2), "text": text,
                        "conf": round(float(s.get("conf", 1.0)), 3),
                        "no_speech": round(float(s.get("no_speech_prob") or 0.0), 3)})
    return mark_suspects(out)


# Phrases Whisper is known to invent over music/silence (from video-site subtitles in its training data).
HALLUCINATIONS = ("谢谢观看", "谢谢大家观看", "感谢观看", "请不吝点赞", "点赞订阅", "订阅", "打赏",
                  "字幕由", "字幕组", "中文字幕", "明镜与点点", "Amara", "下集再见")


def mark_suspects(segs: list[dict], min_conf: float = 0.55) -> list[dict]:
    """Assign sentence ids and flag lines that are probably mis-transcribed.

    Works on old caches too (lines without conf/no_speech are only checked for hallucinations
    and repetition)."""
    prev, repeat = None, 0
    for i, s in enumerate(segs):
        s["id"] = i
        reasons = []
        if s.get("conf", 1.0) < min_conf:
            reasons.append("低置信度")
        if s.get("no_speech", 0.0) > 0.6 and s.get("conf", 1.0) < 0.8:  # faster-whisper scores whole 30 s windows
            reasons.append("可能是音乐/静音")
        if any(h in s["text"] for h in HALLUCINATIONS):
            reasons.append("疑似幻觉")
        repeat = repeat + 1 if s["text"] == prev else 0
        prev = s["text"]
        if repeat >= 2:
            reasons.append("重复")
        s["suspect"] = "、".join(reasons)
    return segs


_PUNCT = "，。！？；,.!?;"


def _split_sentences(segs: list[dict], max_len: int = 40) -> list[dict]:
    """Whisper segments can span ~30 s; split them at punctuation using word timestamps
    so every line in the transcript carries a precise time."""
    out = []
    for s in segs:
        words = s.get("words") or []
        if not words:
            conf = math.exp(float(s.get("avg_logprob") or 0.0))  # ≈ mean token probability
            out.append({**s, "conf": conf})
            continue
        meta = {"no_speech_prob": s.get("no_speech_prob")}
        cur, start, probs = "", None, []
        limit = max_len if re.search(r"[\u3040-\u9fff]", s.get("text") or "") else max_len * 3  # Latin words are longer
        for w in words:
            if start is None:
                start = w["start"]
            cur += w["word"]
            probs.append(float(w.get("probability", 1.0)))
            if (w["word"].strip() and w["word"].strip()[-1] in _PUNCT and len(cur.strip()) >= 6) \
                    or len(cur.strip()) >= limit:
                out.append({"start": start, "end": w["end"], "text": cur,
                            "conf": sum(probs) / len(probs), **meta})
                cur, start, probs = "", None, []
        if cur.strip():
            out.append({"start": start, "end": words[-1]["end"], "text": cur,
                        "conf": sum(probs) / len(probs) if probs else 1.0, **meta})
    return out
