"""Write notes.md, notes.html (with playable audio) and notes.pdf (dark theme, Chinese fonts)."""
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


# ---------------------------------------------------------------- PDF
FONT_CANDIDATES = [
    ("/System/Library/Fonts/STHeiti Light.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"),
    ("/System/Library/Fonts/Supplemental/Songti.ttc", "/System/Library/Fonts/Supplemental/Songti.ttc"),
    ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc"),
]


def _register_fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for reg, bold in FONT_CANDIDATES:
        if Path(reg).exists() and Path(bold).exists():
            try:
                pdfmetrics.registerFont(TTFont("CJK", reg, subfontIndex=0))
                pdfmetrics.registerFont(TTFont("CJK-Bold", bold, subfontIndex=0))
                return "CJK", "CJK-Bold"
            except Exception:  # noqa: BLE001
                continue
    raise SystemExit("找不到可用的中文字体（TrueType）用于 PDF")


def write_pdf(notes: dict, out: Path, root: Path, video_name: str) -> Path:
    from PIL import Image as PILImage
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, KeepTogether, ListFlowable, ListItem,
                                    Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

    reg, bold = _register_fonts()
    _num(notes)
    e = html.escape
    W, H = A4
    margin = 18 * mm
    inner = W - 2 * margin - 16 * mm  # content width inside the section card

    def st(name, **kw):
        base = dict(fontName=reg, fontSize=10.5, leading=17, textColor=colors.HexColor(TEXT),
                    alignment=TA_LEFT, wordWrap="CJK")
        base.update(kw)
        return ParagraphStyle(name, **base)

    S = {
        "title": st("t", fontName=bold, fontSize=24, leading=32),
        "src": st("src", fontSize=9, textColor=colors.HexColor(MUTED)),
        "sum": st("sum", textColor=colors.HexColor("#cfd1d4")),
        "h2": st("h2", fontName=bold, fontSize=16, leading=23),
        "range": st("r", fontSize=9.5, textColor=colors.HexColor(MUTED)),
        "h3": st("h3", fontName=bold, fontSize=11.5, leading=18, textColor=colors.HexColor(ACCENT), spaceBefore=8),
        "h3w": st("h3w", fontName=bold, fontSize=11.5, leading=18, textColor=colors.HexColor(WARN), spaceBefore=8),
        "body": st("b"),
        "cap": st("cap", fontSize=10.5, leading=17, textColor=colors.HexColor("#d6d6d8"), spaceBefore=4),
    }

    def bullets(items):
        return ListFlowable([ListItem(Paragraph(e(p), S["body"]), leftIndent=12, value="•") for p in items],
                            bulletType="bullet", bulletColor=colors.HexColor(ACCENT), leftIndent=12,
                            bulletFontSize=9)

    def card(flows, top=True, bottom=True, split=True):
        """A dark rounded panel; a section is drawn as a head panel + body panel joined seamlessly."""
        t = Table([[f] for f in flows], colWidths=[inner + 16 * mm])
        r = 8
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(CARD)),
            ("LEFTPADDING", (0, 0), (-1, -1), 8 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 8 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ("TOPPADDING", (0, 0), (-1, 0), 7 * mm if top else 1.5),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 7 * mm if bottom else 1.5),
            ("ROUNDEDCORNERS", [r if top else 0, r if top else 0, r if bottom else 0, r if bottom else 0]),
        ]))
        if split:
            t.splitInRow = 0
        return t

    story = [Paragraph(e(notes["title"]), S["title"]), Spacer(1, 2),
             Paragraph(f"来源：{e(video_name)}　·　音频示范请在 notes.html 中播放", S["src"]), Spacer(1, 10)]
    if notes.get("summary"):
        story += [Paragraph(e(notes["summary"]), S["sum"]), Spacer(1, 8)]

    for s in notes["sections"]:
        head = [Paragraph(e(s["label"]), S["h2"]), Paragraph(_range(s), S["range"])]
        if s.get("frame"):
            p = root / s["frame"]
            with PILImage.open(p) as im:
                w, h = im.size
            iw = inner
            ih = iw * h / w
            if ih > 95 * mm:
                ih = 95 * mm
                iw = ih * w / h
            head += [Spacer(1, 6), Image(str(p), width=iw, height=ih),
                     Paragraph(f"{fmt_ts(s['figure']['time'])}　{e(s['figure'].get('caption') or '')}", S["cap"])]
        rows = []
        for label, key, sty in (("核心知识点", "points", "h3"), ("常见错误", "mistakes", "h3w"), ("练习", "exercises", "h3")):
            if s.get(key):
                rows += [Paragraph(label, S[sty]), bullets(s[key])]
        if s.get("demos"):
            rows.append(Paragraph("示范音频", S["h3"]))
            items = []
            for d in s["demos"]:
                ts = f"{fmt_ts(d['start'])}–{fmt_ts(d['end'])}"
                link = f'<link href="{e(d["file"])}" color="{ACCENT}">{ts}</link>' if d.get("file") else ts
                items.append(f"{link}　{e(d.get('desc', ''))}")
            rows.append(ListFlowable([ListItem(Paragraph(x, S["body"]), leftIndent=12, value="•") for x in items],
                                     bulletType="bullet", leftIndent=12, bulletColor=colors.HexColor(ACCENT)))
        if rows:
            # head (title + image) never splits; body (bullets) may continue on the next page
            story += [Spacer(1, 10), KeepTogether([card(head, bottom=False, split=False), card(rows, top=False)])]
        else:
            story += [Spacer(1, 10), card(head)]

    def paint(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor(BG))
        canvas.rect(0, 0, W, H, stroke=0, fill=1)
        canvas.setFont(reg, 8)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawRightString(W - margin, 10 * mm, str(doc.page))
        canvas.restoreState()

    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=margin, title=notes["title"])
    doc.build(story, onFirstPage=paint, onLaterPages=paint)
    return out
