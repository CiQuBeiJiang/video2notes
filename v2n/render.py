"""Write notes.md or notes.html (dark theme, playable demo audio)."""
from __future__ import annotations

import html
from pathlib import Path

from .media import fmt_ts

BG, CARD, TEXT, MUTED, ACCENT, WARN = "#0e0e0f", "#1c1c1e", "#ececec", "#9a9a9e", "#f2b544", "#ef7a6b"


def _num(notes: dict) -> None:
    for i, s in enumerate(notes["sections"], 1):
        s["label"] = f"{i:02d} {s['title']}"


def _range(s: dict) -> str:
    return f"原视频 {fmt_ts(s['start'])}–{fmt_ts(s['end'])}"


# ---------------------------------------------------------------- Markdown
def write_markdown(notes: dict, out: Path, video_name: str) -> Path:
    _num(notes)
    L = [f"# {notes['title']}", "", f"> 来源：`{video_name}`", ""]
    if notes.get("summary"):
        L += [notes["summary"], ""]
    L += ["## 目录", ""] + [f"{i}. {s['title']}（{fmt_ts(s['start'])}）"
                            for i, s in enumerate(notes["sections"], 1)] + [""]
    for s in notes["sections"]:
        L += ["---", "", f"## {s['label']}", "", f"`{_range(s)}`", ""]
        if s.get("frame"):
            cap = s["figure"].get("caption") or ""
            L += [f"![{cap}]({s['frame']})", "", f"*{fmt_ts(s['figure']['time'])} · {cap}*", ""]
        for head, key in (("核心知识点", "points"), ("常见错误", "mistakes"), ("练习", "exercises")):
            if s.get(key):
                L += [f"### {head}", ""] + [f"- {p}" for p in s[key]] + [""]
        if s.get("demos"):
            L += ["### 示范音频", ""]
            for d in s["demos"]:
                link = f"[▶ {fmt_ts(d['start'])}–{fmt_ts(d['end'])}]({d['file']})" if d.get("file") \
                    else f"{fmt_ts(d['start'])}–{fmt_ts(d['end'])}"
                L.append(f"- {link} {d.get('desc', '')}")
            L.append("")
    out.write_text("\n".join(L), encoding="utf-8")
    return out


# ---------------------------------------------------------------- HTML
def write_html(notes: dict, out: Path, video_name: str) -> Path:
    e = html.escape
    _num(notes)
    parts = []
    for s in notes["sections"]:
        h = [f'<section><h2>{e(s["label"])}</h2><span class="pill">{_range(s)}</span>']
        if s.get("frame"):
            cap = s["figure"].get("caption") or ""
            h.append(f'<figure><img src="{e(s["frame"])}"><figcaption>{fmt_ts(s["figure"]["time"])} · {e(cap)}</figcaption></figure>')
        for head, key, cls in (("核心知识点", "points", ""), ("常见错误", "mistakes", "warn"), ("练习", "exercises", "")):
            if s.get(key):
                h.append(f'<h3 class="{cls}">{head}</h3><ul>' + "".join(f"<li>{e(p)}</li>" for p in s[key]) + "</ul>")
        if s.get("demos"):
            h.append("<h3>示范音频</h3>")
            for d in s["demos"]:
                player = f'<audio controls preload="none" src="{e(d["file"])}"></audio>' if d.get("file") else ""
                h.append(f'<div class="demo"><span class="ts">{fmt_ts(d["start"])}–{fmt_ts(d["end"])}</span>'
                         f'<span>{e(d.get("desc", ""))}</span>{player}</div>')
        h.append("</section>")
        parts.append("".join(h))
    doc = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(notes['title'])}</title>
<style>
body{{background:{BG};color:{TEXT};font-family:-apple-system,"PingFang SC","Hiragino Sans GB",sans-serif;
max-width:860px;margin:0 auto;padding:40px 20px;line-height:1.7}}
h1{{font-size:30px;margin:0 0 6px}} .src{{color:{MUTED};font-size:13px}} .sum{{color:#cfd1d4;margin:18px 0 30px}}
section{{background:{CARD};border-radius:14px;padding:26px 28px;margin:22px 0}}
h2{{margin:0 0 8px;font-size:22px}} h3{{color:{ACCENT};font-size:16px;margin:20px 0 6px}} h3.warn{{color:{WARN}}}
.pill{{display:inline-block;background:#2a2e36;color:{MUTED};border-radius:999px;padding:2px 12px;font-size:13px}}
figure{{margin:18px 0 0}} img{{width:100%;border-radius:10px;display:block}}
figcaption{{color:#d6d6d8;margin-top:8px}}
ul{{padding-left:20px;margin:4px 0}} li{{margin:4px 0}}
.demo{{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:8px 0}}
.ts{{color:{ACCENT};font-variant-numeric:tabular-nums}} audio{{height:32px;flex:1 1 260px}}
</style></head><body>
<h1>{e(notes['title'])}</h1><div class="src">来源：{e(video_name)}</div>
<p class="sum">{e(notes.get('summary', ''))}</p>
{''.join(parts)}
</body></html>"""
    out.write_text(doc, encoding="utf-8")
    return out
