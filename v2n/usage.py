"""Persistent per-run API usage accounting for text and vision calls."""
from __future__ import annotations

import atexit
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PRICING_CNY_PER_MILLION = {
    "source": "DeepSeek pricing snapshot 2026-12-13 (flash); pro converted from USD list price at ~7.1",
    "off_peak": {"cache_hit_input": 0.02, "cache_miss_input": 1.0, "output": 4.0},
    "peak": {"cache_hit_input": 0.04, "cache_miss_input": 2.0, "output": 8.0},
    "models": {
        "pro": {
            "off_peak": {"cache_hit_input": 0.16, "cache_miss_input": 4.7, "output": 14.1},
            "peak": {"cache_hit_input": 0.31, "cache_miss_input": 9.4, "output": 28.1},
        },
    },
}


def _prices(model: str, band: str) -> dict:
    for key, table in PRICING_CNY_PER_MILLION["models"].items():
        if key in (model or ""):
            return table[band]
    return PRICING_CNY_PER_MILLION[band]


def _call_cost(call: dict) -> dict:
    out = {}
    for band in ("off_peak", "peak"):
        p = _prices(call.get("model", ""), band)
        out[band] = (call.get("cache_hit_input_tokens", 0) * p["cache_hit_input"]
                     + call.get("cache_miss_input_tokens", 0) * p["cache_miss_input"]
                     + call.get("completion_tokens", 0) * p["output"]) / 1_000_000
    return out


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _mapping(value: Any) -> dict:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return {key: getattr(value, key) for key in dir(value)
            if not key.startswith("_") and not callable(getattr(value, key, None))}


def _empty_totals() -> dict:
    return {
        "api_calls": 0,
        "retries": 0,
        "local_cache_hits": 0,
        "image_inputs": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cache_hit_input_tokens": 0,
        "cache_miss_input_tokens": 0,
        "estimated_cost_cny": {"off_peak": 0.0, "peak": 0.0},
    }


class UsageTracker:
    """Append one run to usage.json and save after every event."""

    def __init__(self, path: Path, metadata: dict | None = None):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()
        self.run = {
            "id": uuid.uuid4().hex[:12],
            "started_at": _now(),
            "finished_at": None,
            "status": "running",
            "metadata": metadata or {},
            "calls": [],
            "cache_events": [],
            "totals": _empty_totals(),
        }
        self.data["runs"].append(self.run)
        self._save()
        atexit.register(self._finish_if_running)

    def _load(self) -> dict:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data.get("runs"), list):
                    data.setdefault("version", 1)
                    data.setdefault("pricing_cny_per_million_tokens", PRICING_CNY_PER_MILLION)
                    return data
            except (OSError, json.JSONDecodeError):
                pass
        return {
            "version": 1,
            "pricing_cny_per_million_tokens": PRICING_CNY_PER_MILLION,
            "runs": [],
            "cumulative_totals": _empty_totals(),
        }

    def record_response(self, stage: str, model: str, response: Any, *,
                        attempt: int = 1, image_inputs: int = 0,
                        context: dict | None = None) -> None:
        raw_usage = _mapping(getattr(response, "usage", None))
        prompt = int(raw_usage.get("prompt_tokens") or 0)
        completion = int(raw_usage.get("completion_tokens") or 0)
        total = int(raw_usage.get("total_tokens") or prompt + completion)
        details = _mapping(raw_usage.get("prompt_tokens_details"))
        cache_hit = int(raw_usage.get("prompt_cache_hit_tokens")
                        or details.get("cached_tokens") or 0)
        cache_miss_value = raw_usage.get("prompt_cache_miss_tokens")
        cache_miss = int(cache_miss_value) if cache_miss_value is not None else max(prompt - cache_hit, 0)
        choices = getattr(response, "choices", None) or []
        finish_reason = getattr(choices[0], "finish_reason", None) if choices else None
        self.run["calls"].append({
            "timestamp": _now(),
            "stage": stage,
            "model": model,
            "attempt": attempt,
            "is_retry": attempt > 1,
            "image_inputs": image_inputs,
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": total,
            "cache_hit_input_tokens": cache_hit,
            "cache_miss_input_tokens": cache_miss,
            "finish_reason": finish_reason,
            "context": context or {},
        })
        self._recompute()
        self._save()

    def record_cache(self, stage: str, name: str) -> None:
        self.run["cache_events"].append({"timestamp": _now(), "stage": stage, "name": name})
        self._recompute()
        self._save()

    def finish(self, status: str = "completed") -> None:
        if self.run["status"] != "running":
            return
        self.run["status"] = status
        self.run["finished_at"] = _now()
        self._recompute()
        self._save()

    def _finish_if_running(self) -> None:
        if self.run["status"] == "running":
            self.finish("interrupted")

    def _recompute(self) -> None:
        totals = _empty_totals()
        calls = self.run["calls"]
        totals["api_calls"] = len(calls)
        totals["retries"] = sum(bool(call["is_retry"]) for call in calls)
        totals["local_cache_hits"] = len(self.run["cache_events"])
        for call in calls:
            for key in ("image_inputs", "prompt_tokens", "completion_tokens", "total_tokens",
                        "cache_hit_input_tokens", "cache_miss_input_tokens"):
                totals[key] += int(call.get(key) or 0)
        costs = [_call_cost(c) for c in calls]
        totals["estimated_cost_cny"] = {b: round(sum(c[b] for c in costs), 6) for b in ("off_peak", "peak")}
        self.run["totals"] = totals

        cumulative = _empty_totals()
        for run in self.data["runs"]:
            current = run.get("totals", {})
            for key in ("api_calls", "retries", "local_cache_hits", "image_inputs", "prompt_tokens",
                        "completion_tokens", "total_tokens", "cache_hit_input_tokens",
                        "cache_miss_input_tokens"):
                cumulative[key] += int(current.get(key) or 0)
        cumulative["estimated_cost_cny"] = {
            b: round(sum(float(r.get("totals", {}).get("estimated_cost_cny", {}).get(b, 0))
                         for r in self.data["runs"]), 6) for b in ("off_peak", "peak")}
        self.data["cumulative_totals"] = cumulative

    def _save(self) -> None:
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.path)
