"""Write notes.md or notes.html.

Layout: title + one-liner → 本课摘要 → (思维导图) → 目录 → chapters (一、…) → sections (1.1 …)
with time range, screenshot, items, demos → 课后复习 (practice + quiz) → 质量检查.
Every item carries the time of the teacher's sentence it is based on; review/evidence flags are
shown under the item as hints and never remove content.
"""
from __future__ import annotations

import html
import os
import re
from pathlib import Path

from .analyze import ITEM_KINDS
from .media import fmt_ts

BG, CARD, TEXT, MUTED, ACCENT, WARN, FLAG = ("#0e0e0f", "#1c1c1e", "#ececec", "#9a9a9e",
                                             "#f2b544", "#ef7a6b", "#7cb7ff")
CN_NUM = "一二三四五六七八九十"


def _english(notes: dict) -> bool:
    return notes.get("note_language") == "en"


def _labels(notes: dict, prof: dict | None) -> dict:
    if _english(notes):
        return {"points": "Key concepts", "mistakes": "⚠ Common mistakes",
                "exercises": "🎯 Practice"}
    sec = (prof or {}).get("sections", {})
    return {"points": sec.get("points", "核心知识点"),
            "mistakes": "⚠ " + sec.get("mistakes", "易错"),
            "exercises": "🎯 " + sec.get("exercises", "练习")}


def _chapters(notes: dict) -> list[dict]:
    english = _english(notes)
    chs = notes.get("chapters") or [{"title": "Course content" if english else "课程内容",
                                      "sections": list(range(len(notes["sections"])))}]
    out = []
    for ci, ch in enumerate(chs, 1):
        title = ch["title"]
        if not re.match(r"^[一二三四五六七八九十\d]+[、.．]", title):
            title = f"{ci}. {title}" if english else f"{CN_NUM[ci - 1] if ci <= 10 else ci}、{title}"
        secs = [notes["sections"][k] for k in ch["sections"] if 0 <= k < len(notes["sections"])]
        for si, s in enumerate(secs, 1):
            s["label"] = f"{ci}.{si} {s['title']}"
        if len(secs) == 1 and secs[0]["title"].strip() in title:
            secs[0]["label"] = ""  # the chapter heading already says it
        out.append({"title": title, "sections": secs})
    return out


def _range(s: dict, english: bool = False) -> str:
    return f"{'Source video' if english else '原视频'} {fmt_ts(s['start'])}–{fmt_ts(s['end'])}"


def _ptext(p) -> str:
    return p["text"] if isinstance(p, dict) else str(p)


def _pflags(p) -> list:
    return p.get("flags", []) if isinstance(p, dict) else []


def _flag_text(f: dict, english: bool = False) -> str:
    t = f["note"]
    if f.get("fixed_from"):
        t += (f"; corrected to match the teacher, originally: {f['fixed_from']}" if english
              else f"；已按原话改正，原来写的是：{f['fixed_from']}")
    elif f.get("suggest"):
        t += f"; suggested: {f['suggest']}" if english else f"；建议：{f['suggest']}"
    return t


def _safe_mermaid(text: str, limit: int = 22) -> str:
    text = re.sub(r"[()\[\]{}<>\"`#;:]", " ", text).strip()
    return text if len(text) <= limit else text[:limit] + "…"


def mindmap(notes: dict, chapters: list[dict]) -> str:
    lines = ["mindmap", f"  root(({_safe_mermaid(notes['title'], 16)}))"]
    for ch in chapters:
        lines.append(f"    {_safe_mermaid(ch['title'])}")
        for s in ch["sections"]:
            indent = "      "
            if s.get("label", True):
                lines.append(f"      {_safe_mermaid(s['title'])}")
                indent = "        "
            for it in s["points"][:3]:
                lines.append(f"{indent}{_safe_mermaid(it['text'])}")
    return "\n".join(lines)


def _quality(notes: dict) -> list[str]:
    q = notes.get("quality") or {}
    if not q:
        return []
    ev = q.get("evidence", {})
    items = ev.get("items", 0)
    backed = items - ev.get("no_evidence", 0)
    if _english(notes):
        out = [f"{items} note items; {backed} have transcript evidence"
               + (f" ({backed / items:.0%})" if items else ""),
               f"Evidence mismatch: {ev.get('weak_evidence', 0)}; low-confidence source: {ev.get('low_confidence', 0)}"]
        if ev.get("cross_language_skipped"):
            out.append(f"{ev['cross_language_skipped']} cross-language items skipped lexical matching; timing and model review remain active")
        pr = q.get("proofread")
        if pr:
            out.append(f"Terminology corrections: {pr.get('local', 0)} local, {pr.get('llm', 0)} model")
        rv = q.get("review")
        if rv:
            out.append(f"Review ({rv.get('model', '')}): {len(rv.get('issues') or [])} issues; {rv.get('added', 0)} missing items added")
        elif q.get("review_skipped"):
            out.append("Review: skipped")
        out.append(f"Suspect transcript lines: {q.get('suspect_lines', 0)} of {q.get('lines', 0)}")
        return out
    out = [f"条目 {items} 条，有原文依据 {backed} 条" + (f"（{backed / items:.0%}）" if items else ""),
           f"依据对不上 {ev.get('weak_evidence', 0)} 条，依据句转写可疑 {ev.get('low_confidence', 0)} 条"]
    if ev.get("cross_language_skipped"):
        out.append(f"跨语言条目 {ev['cross_language_skipped']} 条：已跳过字面匹配，保留时间范围与模型审核")
    pr = q.get("proofread")
    if pr:
        out.append(f"术语校对：词表修正 {pr.get('local', 0)} 处，模型修正 {pr.get('llm', 0)} 处"
                   + (f"；新学会：{'、'.join(pr['learned'])}" if pr.get("learned") else ""))
    rv = q.get("review")
    if rv:
        names = {"unsupported": "无依据", "distorted": "说偏", "contradiction": "与常识矛盾",
                 "misheard": "转写听错"}
        kinds = {}
        for i in rv.get("issues", []):
            k = names.get(i["type"], i["type"])
            kinds[k] = kinds.get(k, 0) + 1
        detail = "，".join(f"{k} {v}" for k, v in kinds.items()) or "无问题"
        out.append(f"审核（{rv.get('model', '')}）：{detail}；补充漏掉内容 {rv.get('added', 0)} 条")
    elif q.get("review_skipped"):
        out.append("审核：已跳过")
    out.append(f"转写可疑句 {q.get('suspect_lines', 0)} 句（共 {q.get('lines', 0)} 句）")
    return out


# ---------------------------------------------------------------- Markdown
def write_markdown(notes: dict, out: Path, video: Path, prof: dict | None = None,
                   with_mindmap: bool = False) -> Path:
    english = _english(notes)
    chapters = _chapters(notes)
    labels = _labels(notes, prof)
    L = [f"# {notes['title']}", ""]
    if notes.get("one_liner"):
        L += [f"> {notes['one_liner']}", ""]
    L += [f"{'Source' if english else '来源'}: `{video.name}`", ""]

    L += ["## " + ("Lesson summary" if english else "本课摘要"), ""]
    if notes.get("summary_points"):
        L += [f"- {p}" for p in notes["summary_points"]] + [""]
    elif notes.get("summary"):
        L += [notes["summary"], ""]

    if with_mindmap:
        L += ["## " + ("Mind map" if english else "思维导图"), "", "```mermaid", mindmap(notes, chapters), "```", ""]

    L += ["## " + ("Contents" if english else "目录"), ""]
    for ch in chapters:
        L.append(f"- **{ch['title']}**")
        L += [f"  - {s['label']}（{fmt_ts(s['start'])}）" for s in ch["sections"] if s["label"]]
    L.append("")

    for ch in chapters:
        L += ["---", "", f"## {ch['title']}", ""]
        for s in ch["sections"]:
            L += ([f"### {s['label']}", ""] if s["label"] else []) + [f"`{_range(s, english)}`", ""]
            if s.get("frame"):
                cap = s["figure"].get("caption") or ""
                L += [f"![{cap}]({s['frame']})", ""]
                if cap:
                    L += [f"*{fmt_ts(s['figure']['time'])} · {cap}*", ""]
            for kind in ITEM_KINDS:
                if not s[kind]:
                    continue
                L += [f"**{labels[kind]}**", ""]
                for it in s[kind]:
                    ts = f" 〔{fmt_ts(it['at'])}〕" if "at" in it else ""
                    L.append(f"- {it['text']}{ts}")
                    for f in it["flags"]:
                        L.append(f"  - 🔍 {_flag_text(f, english)}")
                L.append("")
            if s.get("demos"):
                L += [f"**🔊 {'Demonstrations' if english else '示范'}**", ""]
                for d in s["demos"]:
                    span = f"{fmt_ts(d['start'])}–{fmt_ts(d['end'])}"
                    link = f"[▶ {span}]({d['file']})" if d.get("file") else span
                    L.append(f"- {link} {d.get('desc', '')}")
                L.append("")

    if notes.get("homework") or notes.get("practice") or notes.get("quiz"):
        L += ["---", "", "## " + ("Review and practice" if english else "课后复习"), ""]
        heads = (("homework", "📌 Assigned homework"), ("practice", "Class practice to repeat")) if english else \
                (("homework", "📌 老师布置的作业"), ("practice", "课堂练习（可回家重复）"))
        for key, head in heads:
            if not notes.get(key):
                continue
            L += [f"### {head}", ""]
            for p in notes[key]:
                L.append(f"- [ ] {_ptext(p)}")
                L += [f"  - 🔍 {_flag_text(f, english)}" for f in _pflags(p)]
            L.append("")
        if notes.get("quiz"):
            L += ["### " + ("Self-check" if english else "自测题"), ""]
            for i, q in enumerate(notes["quiz"], 1):
                L += [f"{i}. {q['q']}", ""] + [f"   - 🔍 {_flag_text(f, english)}" for f in _pflags(q)] + [
                    f"   <details><summary>{'Answer' if english else '答案'}</summary>{q['a']}</details>", ""]

    qual = _quality(notes)
    if qual:
        hint = ("🔍 Flags are prompts for review, not proof of an error. Use the timestamp to check the original video."
                if english else "🔍 标记只是提示，不代表一定有错：点时间戳回看原视频，以老师原声为准。")
        L += ["---", "", f"<details><summary>{'Quality check' if english else '质量检查'}</summary>", ""] + [f"- {x}" for x in qual] + [
            "", hint, "", "</details>", ""]
    out.write_text("\n".join(L), encoding="utf-8")
    return out


# ---------------------------------------------------------------- HTML
def write_html(notes: dict, out: Path, video: Path, prof: dict | None = None,
               with_mindmap: bool = False) -> Path:
    e = html.escape
    english = _english(notes)
    chapters = _chapters(notes)
    labels = _labels(notes, prof)
    try:
        video_src = Path(os.path.relpath(video, out.parent)).as_posix()
    except ValueError:  # Windows: the video is on another drive
        video_src = video.resolve().as_uri()

    def ts_link(t: float, quote: str = "") -> str:
        tip = f' title="{e(quote)}"' if quote else ""
        return f'<a class="ts" href="#" data-t="{t:.2f}"{tip}>{fmt_ts(t)}</a>'

    body = [f"<h1>{e(notes['title'])}</h1>"]
    if notes.get("one_liner"):
        body.append(f'<p class="one">{e(notes["one_liner"])}</p>')
    body.append(f'<div class="src">{"Source" if english else "来源"}: {e(video.name)}</div>')

    summ = (("<ul>" + "".join(f"<li>{e(p)}</li>" for p in notes["summary_points"]) + "</ul>")
            if notes.get("summary_points") else f"<p>{e(notes.get('summary', ''))}</p>")
    body.append(f'<section class="card"><h2>{"Lesson summary" if english else "本课摘要"}</h2>{summ}</section>')
    if with_mindmap:
        body.append(f'<section class="card"><h2>{"Mind map" if english else "思维导图"}</h2><pre class="mermaid">{e(mindmap(notes, chapters))}</pre></section>')
    toc = "".join(f'<li><b>{e(ch["title"])}</b><ul>' + "".join(
        f'<li><a href="#s{id(s)}">{e(s["label"])}</a> <span class="muted">{fmt_ts(s["start"])}</span></li>'
        for s in ch["sections"] if s["label"]) + "</ul></li>" for ch in chapters)
    body.append(f'<section class="card toc"><h2>{"Contents" if english else "目录"}</h2><ul>{toc}</ul></section>')

    for ch in chapters:
        body.append(f'<h2 class="chapter">{e(ch["title"])}</h2>')
        for s in ch["sections"]:
            heading = f'<h3>{e(s["label"])}</h3>' if s["label"] else ""
            h = [f'<section class="card" id="s{id(s)}">{heading}'
                 f'<span class="pill">{ts_link(s["start"])}–{fmt_ts(s["end"])}</span>']
            if s.get("frame"):
                cap = s["figure"].get("caption") or ""
                h.append(f'<figure><img src="{e(s["frame"])}"><figcaption>{e(cap)}</figcaption></figure>')
            for kind in ITEM_KINDS:
                if not s[kind]:
                    continue
                lis = []
                for it in s[kind]:
                    ts = " " + ts_link(it["at"], it.get("quote", "")) if "at" in it else ""
                    flags = "".join(f'<div class="flag">🔍 {e(_flag_text(f, english))}</div>' for f in it["flags"])
                    lis.append(f"<li>{e(it['text'])}{ts}{flags}</li>")
                h.append(f'<h4 class="{kind}">{e(labels[kind])}</h4><ul>{"".join(lis)}</ul>')
            if s.get("demos"):
                h.append(f'<h4>🔊 {"Demonstrations" if english else "示范"}</h4>')
                for d in s["demos"]:
                    player = f'<audio controls preload="none" src="{e(d["file"])}"></audio>' if d.get("file") else ""
                    h.append(f'<div class="demo">{ts_link(d["start"])}<span>{e(d.get("desc", ""))}</span>{player}</div>')
            h.append("</section>")
            body.append("".join(h))

    if notes.get("homework") or notes.get("practice") or notes.get("quiz"):
        r = [f'<h2 class="chapter">{"Review and practice" if english else "课后复习"}</h2><section class="card">']
        heads = (("homework", "📌 Assigned homework"), ("practice", "Class practice to repeat")) if english else \
                (("homework", "📌 老师布置的作业"), ("practice", "课堂练习（可回家重复）"))
        for key, head in heads:
            if not notes.get(key):
                continue
            r.append(f"<h4>{head}</h4><ul class='check'>" + "".join(
                f"<li><label><input type='checkbox'> {e(_ptext(p))}</label>"
                + "".join(f'<div class="flag">🔍 {e(_flag_text(f, english))}</div>' for f in _pflags(p)) + "</li>"
                for p in notes[key]) + "</ul>")
        if notes.get("quiz"):
            r.append(f'<h4>{"Self-check" if english else "自测题"}</h4><ol>' + "".join(
                f"<li>{e(q['q'])}" + "".join(f'<div class="flag">🔍 {e(_flag_text(f, english))}</div>' for f in _pflags(q))
                + f"<details><summary>{'Answer' if english else '答案'}</summary>{e(q['a'])}</details></li>"
                for q in notes["quiz"]) + "</ol>")
        r.append("</section>")
        body.append("".join(r))
    qual = _quality(notes)
    if qual:
        body.append(f'<details class="quality"><summary>{"Quality check" if english else "质量检查"}</summary><ul>'
                    + "".join(f"<li>{e(x)}</li>" for x in qual)
                    + ("</ul><p class='muted'>🔍 Flags are prompts for review, not proof of an error. Use the timestamp to check the original video.</p></details>"
                       if english else "</ul><p class='muted'>🔍 标记只是提示，不代表一定有错：点时间戳回看原视频，以老师原声为准。</p></details>"))

    mermaid_js = ('<script type="module">import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";'
                  'mermaid.initialize({startOnLoad:true,theme:"dark"});</script>') if with_mindmap else ""
    doc = f"""<!DOCTYPE html><html lang="{'en' if english else 'zh-CN'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(notes['title'])}</title>
<style>
body{{background:{BG};color:{TEXT};font-family:-apple-system,"PingFang SC","Hiragino Sans GB",sans-serif;
max-width:860px;margin:0 auto;padding:40px 20px 220px;line-height:1.7}}
h1{{font-size:30px;margin:0 0 4px}} .one{{font-size:17px;color:#d6d6d8;margin:4px 0}}
.src,.muted{{color:{MUTED};font-size:13px}}
.card{{background:{CARD};border-radius:14px;padding:22px 26px;margin:18px 0}}
h2{{font-size:20px;margin:0 0 8px}} h2.chapter{{font-size:24px;margin:40px 0 4px}}
h3{{margin:0 0 8px;font-size:19px}} h4{{color:{ACCENT};font-size:15px;margin:18px 0 6px}} h4.mistakes{{color:{WARN}}}
.pill{{display:inline-block;background:#2a2e36;color:{MUTED};border-radius:999px;padding:2px 12px;font-size:13px}}
figure{{margin:16px 0 0}} img{{width:100%;border-radius:10px;display:block}}
figcaption{{color:#d6d6d8;margin-top:8px}}
ul,ol{{padding-left:20px;margin:4px 0}} li{{margin:5px 0}} .toc ul ul{{margin:2px 0 8px}}
a{{color:{ACCENT};text-decoration:none}} .ts{{font-variant-numeric:tabular-nums;font-size:13px;color:{MUTED};
border:1px solid #3a3a3e;border-radius:6px;padding:0 5px}} .ts:hover{{color:{ACCENT};border-color:{ACCENT}}}
.flag{{color:{FLAG};font-size:13px;margin:2px 0 0}}
.demo{{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:8px 0}} audio{{height:32px;flex:1 1 260px}}
details summary{{cursor:pointer;color:{MUTED}}} .quality{{margin:30px 0;color:{MUTED}}}
ul.check{{list-style:none;padding-left:0}} pre.mermaid{{background:transparent;text-align:center}}
#player{{position:fixed;right:16px;bottom:16px;width:360px;display:none;background:#000;border-radius:10px;
box-shadow:0 8px 30px #000a;overflow:hidden}} #player video{{width:100%;display:block}}
#player button{{position:absolute;top:4px;right:6px;background:#0008;color:#fff;border:0;border-radius:6px;cursor:pointer}}
</style></head><body>
{''.join(body)}
<div id="player"><button onclick="closePlayer()">✕</button><video id="vid" controls preload="none" src="{e(video_src)}"></video></div>
<script>
const box=document.getElementById('player'), vid=document.getElementById('vid');
function closePlayer(){{vid.pause();box.style.display='none';}}
document.addEventListener('click',ev=>{{const a=ev.target.closest('a.ts');if(!a)return;ev.preventDefault();
box.style.display='block';const t=parseFloat(a.dataset.t);
const go=()=>{{vid.currentTime=Math.max(t-1,0);vid.play();}};
if(vid.readyState>=1)go();else{{vid.addEventListener('loadedmetadata',go,{{once:true}});vid.load();}}}});
</script>
{mermaid_js}
</body></html>"""
    out.write_text(doc, encoding="utf-8")
    return out
