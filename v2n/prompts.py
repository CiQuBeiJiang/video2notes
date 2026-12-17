"""Shared prompt prefix.

Analysis and review send byte-identical system + transcript blocks at the start of their
messages, so DeepSeek bills the repeated transcript at the (much cheaper) cache-hit price when
both use the same model. Keep everything task-specific *after* the transcript block.
"""
from __future__ import annotations


def output_language(code: str) -> str:
    """Prompt fragment shared by every stage that writes reader-facing note text."""
    if code == "en":
        return ("Write every reader-facing text field in natural English, including titles, captions, "
                "summaries, exercises and quiz answers. Keep technical terminology precise.")
    return "所有面向读者的文字字段都用简体中文，表达自然，专业术语准确。"


def system(prof: dict) -> str:
    return (f"你是一位{prof['role']}。你会收到一节{prof['label']}录像的转写稿，每行格式为 "
            "`#句号 [开始-结束秒] 文本`；行首带 `?` 的句子转写可能有误（低置信度、疑似音乐或幻觉）；"
            "带 `♪` 的句子是检测到有人在唱或拖长音，文字多半是歌词或练声，常常听错，只当作示范的位置，不要把歌词当成老师的讲解。"
            "转写可能有同音字和断句错误，请结合专业知识理解原意，但不要编造课上没讲的内容。"
            "只输出 JSON，不要输出其他内容。")


def line(s: dict) -> str:
    mark = ("?" if s.get("suspect") else "") + ("♪" if s.get("sung") else "")
    return f"{mark}#{s['id']} [{s['start']:.1f}-{s['end']:.1f}] {s['text']}"


def transcript_block(segs: list[dict]) -> str:
    return "转写稿：\n" + "\n".join(line(s) for s in segs)


def messages(prof: dict, segs: list[dict], task: str) -> list[dict]:
    return [{"role": "system", "content": system(prof)},
            {"role": "user", "content": f"{transcript_block(segs)}\n\n---\n{task}"}]


def chunks(segs: list[dict], max_chars: int = 36000) -> list[list[dict]]:
    out, cur, n = [], [], 0
    for s in segs:
        size = len(s["text"]) + 20
        if cur and n + size > max_chars:
            out.append(cur)
            cur, n = [], 0
        cur.append(s)
        n += size
    if cur:
        out.append(cur)
    return out


def quiz_rule(count: int) -> str:
    """How many self-check questions to ask for; 0 turns them off."""
    if count <= 0:
        return "quiz 给空数组，这次不要出题。"
    return f"quiz 出 {count} 题左右，覆盖全课最重要的内容；内容不够就少出，不要凑数。"
