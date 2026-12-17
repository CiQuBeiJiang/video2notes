"""Shared LLM plumbing: client, model choice, JSON parsing and a content-addressed call cache.

Every text call goes through `call_json`. Its cache key is a hash of (model, messages), so a
cached answer is reused only when the exact same prompt is sent again: changing the transcript,
the profile or a prompt automatically invalidates it, and `force=True` bypasses it.
"""
from __future__ import annotations

import json
import os
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .usage import UsageTracker


def client():
    from openai import OpenAI
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise SystemExit("缺少 DEEPSEEK_API_KEY：请复制 .env.example 为 .env 并填入 key，或用 --no-llm 跳过分析")
    return OpenAI(api_key=key, base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
                  timeout=300, max_retries=2)  # the default waits 10 minutes per try on a stuck call


def _models(cl) -> list[str]:
    try:
        return [m.id for m in cl.models.list().data]
    except Exception:  # noqa: BLE001
        return []


def pick_model(cl) -> str:
    """DEEPSEEK_MODEL if set; else ask the API which models exist (names changed in 2026)."""
    if os.getenv("DEEPSEEK_MODEL"):
        return os.environ["DEEPSEEK_MODEL"]
    ids = _models(cl)
    for pref in ("deepseek-flash", "flash", "deepseek-chat", "v4", ""):
        for i in ids:
            if pref in i and "reason" not in i:
                return i
    return ids[0] if ids else "deepseek-flash"


def pick_review_model(cl, default: str, strict: bool = False) -> str:
    """Normal review uses the analysis model (cheap). Strict review uses a stronger model when
    the API offers one, so the notes are not graded by the model that wrote them.
    DEEPSEEK_REVIEW_MODEL (a model id, or 'same') overrides both."""
    env = os.getenv("DEEPSEEK_REVIEW_MODEL", "").strip()
    if env and env != "auto":
        return default if env == "same" else env
    if not strict:
        return default
    ids = _models(cl)
    for i in ids:
        if "pro" in i and "reason" not in i:
            return i
    return default


def parse_json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a < 0 or b <= a:
            raise
        return json.loads(text[a:b + 1])


def call(cl, model: str, messages: list[dict], usage: UsageTracker | None = None,
         stage: str = "analysis", context: dict | None = None,
         temperature: float = 0.3, max_tokens: int = 8000) -> dict:
    """One JSON call with up to two retries when the reply is not valid JSON."""
    kw = dict(model=model, temperature=temperature, max_tokens=max_tokens,
              messages=[dict(m) for m in messages])
    last_error = None
    for attempt in range(1, 4):
        try:
            resp = cl.chat.completions.create(response_format={"type": "json_object"}, **kw)
        except Exception as e:  # noqa: BLE001  some models reject response_format
            if "response_format" not in str(e) and "json" not in str(e).lower():
                raise
            resp = cl.chat.completions.create(**kw)
        if usage is not None:
            usage.record_response(stage, model, resp, attempt=attempt, context=context)
        try:
            return parse_json(resp.choices[0].message.content)
        except json.JSONDecodeError as e:
            last_error = e
            if attempt == 3:
                break
            if getattr(resp.choices[0], "finish_reason", None) == "length":
                kw["max_tokens"] = min(kw["max_tokens"] * 2, 32000)
                print(f"  · 回复被截断，加大输出上限到 {kw['max_tokens']} 重试（{attempt}/2）…")
                continue
            print(f"  · 返回的 JSON 格式无效，自动重试（{attempt}/2）…")
            kw["temperature"] = 0.0
            kw["messages"][-1]["content"] = (messages[-1]["content"]
                                             + "\n\n重要：请重新生成，并确保输出是完整、严格合法的 JSON。")
    raise last_error


def call_json(cl, model: str, messages: list[dict], *, cache_dir: Path | None = None,
              force: bool = False, usage: UsageTracker | None = None, stage: str = "analysis",
              context: dict | None = None, **kw) -> dict:
    path = None
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        key = sha256(json.dumps([model, messages], ensure_ascii=False).encode()).hexdigest()[:16]
        path = cache_dir / f"{stage}_{key}.json"
        if path.exists() and not force:
            if usage is not None:
                usage.record_cache(stage, path.name)
            return json.loads(path.read_text(encoding="utf-8"))
    data = call(cl, model, messages, usage, stage, context, **kw)
    if path is not None:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data
