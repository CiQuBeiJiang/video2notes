"""LLM analysis (DeepSeek, OpenAI-compatible): transcript -> structured lesson notes."""
from __future__ import annotations

import json
import os

from .media import fmt_ts

SYSTEM = """你是一位专业的声乐老师兼笔记整理助手。你会收到一节声乐课录像的带时间戳转写稿（时间单位为秒），
可能有识别错误（同音字、断句错误），请结合声乐专业知识理解原意。
请把课程整理成结构化学习笔记，只输出 JSON，不要输出其他内容。"""

SCHEMA = """输出 JSON 格式：
{
  "title": "整节课的标题（简短）",
  "summary": "2-4 句话概括本节课",
  "sections": [
    {
      "title": "小节标题（不要带序号），如『气息支撑的基本原理』或『常见错误：下巴紧张』",
      "start": 秒数, "end": 秒数,
      "points": ["核心知识点，每条一句完整的话，具体可操作"],
      "mistakes": ["本节提到或示范的常见错误及纠正方法（没有就给空数组）"],
      "exercises": ["老师布置或带练的练习（如音阶、唇颤音、具体字/句），没有就空数组"],
      "demos": [{"start": 秒数, "end": 秒数, "desc": "这段是谁在唱/示范什么，对/错示范"}],
      "figure": {"time": 秒数, "caption": "这一时刻画面应该在展示什么（根据上下文推断，如老师示范口型、手势、学生站姿）"}
    }
  ]
}
要求：
- 小节按教学内容划分，通常每节 2-8 分钟；时间范围要覆盖讲解与练习，彼此不重叠、按时间顺序。
- demos：标出值得反复听的示范/演唱片段（老师示范、学生对比练习、正误对比），每段 3-40 秒，
  转写中通常表现为歌词、哼唱、"啊/咪/嘛"等练声字、或文字很少的空档；没有就空数组。
- figure：每节选 1 个最能体现动作/姿势/口型的时刻，优先选在给出的"镜头切换点"附近；不确定也要给一个代表性时刻。
- 知识点用简体中文，去掉口头禅，忠于老师原意，不要编造课上没讲的内容。"""


def _client():
    from openai import OpenAI
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise SystemExit("缺少 DEEPSEEK_API_KEY：请复制 .env.example 为 .env 并填入 key，或用 --no-llm 跳过分析")
    return OpenAI(api_key=key, base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))


def _fmt_transcript(segs: list[dict]) -> str:
    return "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in segs)


def _chunks(segs: list[dict], max_chars: int) -> list[list[dict]]:
    out, cur, n = [], [], 0
    for s in segs:
        line = len(s["text"]) + 16
        if cur and n + line > max_chars:
            out.append(cur)
            cur, n = [], 0
        cur.append(s)
        n += line
    if cur:
        out.append(cur)
    return out


def _pick_model(client) -> str:
    """DEEPSEEK_MODEL if set; else ask the API which models exist (names changed in 2026)."""
    if os.getenv("DEEPSEEK_MODEL"):
        return os.environ["DEEPSEEK_MODEL"]
    try:
        ids = [m.id for m in client.models.list().data]
    except Exception:  # noqa: BLE001
        return "deepseek-chat"
    for pref in ("deepseek-chat", "flash", "v4", ""):
        for i in ids:
            if pref in i and "reason" not in i:
                return i
    return ids[0] if ids else "deepseek-chat"


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        return json.loads(text[a:b + 1])


def _call(client, model: str, user: str) -> dict:
    kw = dict(model=model, temperature=0.3, max_tokens=8000,
              messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
    try:
        resp = client.chat.completions.create(response_format={"type": "json_object"}, **kw)
    except Exception as e:  # noqa: BLE001  some models reject response_format
        if "response_format" not in str(e) and "json" not in str(e).lower():
            raise
        resp = client.chat.completions.create(**kw)
    return _parse_json(resp.choices[0].message.content)


def analyze(segs: list[dict], scenes: list[float], duration: float,
            max_chars: int = 30000) -> dict:
    client = _client()
    model = _pick_model(client)
    parts = _chunks(segs, max_chars)
    result: dict = {"title": "", "summary": "", "sections": []}
    for i, part in enumerate(parts, 1):
        lo, hi = part[0]["start"], part[-1]["end"]
        sc = [t for t in scenes if lo - 5 <= t <= hi + 5]
        ctx = (f"视频总时长 {duration:.0f} 秒（{fmt_ts(duration)}）。"
               + (f"这是第 {i}/{len(parts)} 段转写，覆盖 {lo:.0f}-{hi:.0f} 秒，只整理这一段。" if len(parts) > 1 else ""))
        user = (f"{ctx}\n\n镜头切换点（秒）：{sc if sc else '无'}\n\n{SCHEMA}\n\n转写稿：\n{_fmt_transcript(part)}")
        print(f"  · 调用 {model} 分析（{i}/{len(parts)}）…")
        data = _call(client, model, user)
        if i == 1:
            result["title"] = data.get("title", "")
            result["summary"] = data.get("summary", "")
        elif data.get("summary"):
            result["summary"] += " " + data["summary"]
        result["sections"].extend(data.get("sections", []))
    return normalize(result, duration)


def normalize(data: dict, duration: float) -> dict:
    """Clamp times, sort, fill missing fields so later stages can trust the structure."""
    clamp = lambda x, d=0.0: max(0.0, min(float(x if x is not None else d), duration))  # noqa: E731
    secs = []
    for s in data.get("sections", []):
        try:
            start, end = clamp(s.get("start")), clamp(s.get("end"), duration)
        except (TypeError, ValueError):
            continue
        if end <= start:
            continue
        demos = []
        for d in s.get("demos") or []:
            try:
                ds, de = clamp(d["start"]), clamp(d["end"])
            except (KeyError, TypeError, ValueError):
                continue
            if de - ds >= 1:
                demos.append({"start": ds, "end": min(de, ds + 60), "desc": d.get("desc", "")})
        fig = s.get("figure") or {}
        try:
            ft = clamp(fig.get("time"), (start + end) / 2)
        except (TypeError, ValueError):
            ft = (start + end) / 2
        if not start <= ft <= end:
            ft = (start + end) / 2
        secs.append({
            "title": s.get("title") or "未命名小节",
            "start": start, "end": end,
            "points": [p for p in s.get("points") or [] if p],
            "mistakes": [p for p in s.get("mistakes") or [] if p],
            "exercises": [p for p in s.get("exercises") or [] if p],
            "demos": demos,
            "figure": {"time": ft, "caption": fig.get("caption", "")},
        })
    secs.sort(key=lambda s: s["start"])
    return {"title": data.get("title") or "课程笔记", "summary": data.get("summary", ""), "sections": secs}


def fallback(segs: list[dict], duration: float, window: float = 180.0) -> dict:
    """--no-llm: fixed-length sections with transcript excerpts (for testing without a key)."""
    secs, t, n = [], 0.0, 1
    while t < duration:
        end = min(t + window, duration)
        text = "".join(s["text"] for s in segs if t <= s["start"] < end)
        secs.append({
            "title": f"片段 {n}", "start": t, "end": end,
            "points": [text[:300] + ("…" if len(text) > 300 else "")] if text else [],
            "mistakes": [], "exercises": [], "demos": [],
            "figure": {"time": (t + end) / 2, "caption": "（未分析模式：取片段中点画面）"},
        })
        t, n = end, n + 1
    return {"title": "课程笔记（未经 LLM 分析）", "summary": "", "sections": secs}
