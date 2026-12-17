#!/usr/bin/env python3
"""video2notes: 把一节声乐课录像变成图文笔记（Markdown 或 HTML）。

    python v2n.py lesson.mp4                 # 输出到 lesson_notes/
    python v2n.py lesson.mp4 -o ~/Desktop/n  # 指定输出目录
    python v2n.py lesson.mp4 -f html         # 输出 HTML（示范音频可直接播放）
    python v2n.py lesson.mp4 --no-llm        # 不调用 LLM（无 key 时测试流程）
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from hashlib import sha256
from pathlib import Path

from dotenv import load_dotenv

from v2n import (analyze, evidence, llm, media, organize, profile, proofread, render, review, singing,
                 scenes, transcribe, vision, visual_cues)
from v2n.osenv import utf8_output
from v2n.usage import UsageTracker


def step(msg: str) -> None:
    print(f"\n▶ {msg}", flush=True)


def load_or(path: Path, force: bool, fn, usage: UsageTracker | None = None, stage: str = "cache"):
    """Cache expensive stages as JSON so re-runs (e.g. tweaking the prompt) are fast."""
    if path.exists() and not force:
        print(f"  · 使用缓存 {path.name}（--force 重新计算）")
        if usage is not None:
            usage.record_cache(stage, path.name)
        return json.loads(path.read_text(encoding="utf-8"))
    data = fn()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def main() -> int:
    utf8_output()
    ap = argparse.ArgumentParser(description="课程视频 → 图文笔记（Markdown / HTML）")
    ap.add_argument("video", type=Path)
    ap.add_argument("-o", "--out", type=Path, help="输出目录，默认 <视频名>_notes/")
    ap.add_argument("--model", default="turbo",
                    help="Whisper 模型：tiny/small/medium/large-v3/turbo（默认 turbo），或 HF 仓库名")
    ap.add_argument("--lang", default="auto", help="语言：auto/zh/en 等，默认自动识别")
    ap.add_argument("--note-lang", default="zh", choices=["zh", "en"],
                    help="笔记语言：zh（默认）或 en")
    ap.add_argument("--backend", default="auto", choices=["auto", "mlx", "faster"])
    ap.add_argument("-f", "--format", default="md", choices=["md", "html"],
                    help="输出格式：md（默认）或 html（示范音频可直接播放）")
    ap.add_argument("--no-llm", action="store_true", help="跳过 LLM，按 3 分钟固定分段")
    ap.add_argument("--no-vision", action="store_true", help="跳过 DeepSeek 视觉选帧")
    ap.add_argument("--no-scenes", action="store_true", help="跳过镜头检测（长视频更快）")
    ap.add_argument("--force", action="store_true", help="忽略缓存，全部重算")
    ap.add_argument("--reanalyze", action="store_true",
                    help="重做所有文字 LLM 步骤：校对、提取、整理、审核（保留转写缓存）")
    ap.add_argument("--profile", default="auto",
                    help="课程内容侧重：auto（默认自动判断），或 profile 名称/JSON 路径")
    ap.add_argument("--no-proofread", action="store_true", help="跳过模型术语校对（仍做本地词表替换）")
    ap.add_argument("--no-review", action="store_true", help="跳过审核")
    ap.add_argument("--strict-review", action="store_true",
                    help="严格审核：用更强的 Pro 模型复核（一节课约多 ¥1）")
    ap.add_argument("--mindmap", action="store_true", help="在笔记里加思维导图（Mermaid）")
    ap.add_argument("--quiz", type=int, default=5, help="自测题大约几道（0 = 不出题，默认 5）")
    ap.add_argument("--revisualize", action="store_true", help="只重做视觉选帧（保留转写和课程分析缓存）")
    ap.add_argument("--cue-library", type=Path, help="自定义视觉提示词库 JSON")
    ap.add_argument("--transcript-json", type=Path, help=argparse.SUPPRESS)
    args = ap.parse_args()

    load_dotenv(Path(__file__).resolve().parent / ".env")
    load_dotenv()  # also a .env in the current folder
    media.check_ffmpeg()
    video = args.video.expanduser().resolve()
    if not video.exists():
        print(f"找不到视频：{video}", file=sys.stderr)
        return 1
    profile_name = profile.detect(video.name) if args.profile == "auto" else args.profile
    prof = profile.load(profile_name)
    out = (args.out or video.with_name(f"{video.stem}_notes")).expanduser().resolve()
    cache = out / "cache"
    frames_dir, audio_dir = out / "assets" / "frames", out / "assets" / "audio"
    for d in (cache, frames_dir, audio_dir):
        d.mkdir(parents=True, exist_ok=True)
    usage = UsageTracker(out / "usage.json", {
        "video": str(video),
        "output": str(out),
        "format": args.format,
        "whisper_model": args.model,
        "language": args.lang,
        "note_language": args.note_lang,
        "backend": args.backend,
        "options": {
            "no_llm": args.no_llm,
            "no_vision": args.no_vision,
            "no_scenes": args.no_scenes,
            "force": args.force,
            "reanalyze": args.reanalyze,
            "revisualize": args.revisualize,
            "profile": args.profile,
            "no_proofread": args.no_proofread,
            "no_review": args.no_review,
            "mindmap": args.mindmap,
            "quiz": args.quiz,
            "transcript_source": "web_subtitles" if args.transcript_json else "whisper",
        },
    })
    t0 = time.time()

    dur = media.duration(video)
    print(f"视频：{video.name}（{media.fmt_ts(dur)}）\n输出：{out}")

    use_llm = not args.no_llm
    cl = llm.client() if use_llm else None
    model = llm.pick_model(cl) if use_llm else ""
    llm_cache = cache / "llm"
    redo = args.force or args.reanalyze

    step("1/9 提取音频并转写")
    def _transcribe():
        wav = media.extract_audio(video, cache / "audio16k.wav")
        segs = transcribe.transcribe(wav, args.model, args.lang, args.backend,
                                     prompt=profile.whisper_prompt(prof))
        wav.unlink(missing_ok=True)
        return segs
    if args.transcript_json:
        transcript_path = args.transcript_json.expanduser().resolve()
        if not transcript_path.is_file():
            print(f"找不到网页字幕：{transcript_path}", file=sys.stderr)
            usage.finish("failed")
            return 1
        segs = json.loads(transcript_path.read_text(encoding="utf-8"))
        (cache / "transcript.json").write_text(json.dumps(segs, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  · 使用网页人工字幕（{len(segs)} 句），跳过 Whisper")
    else:
        segs = load_or(cache / "transcript.json", args.force, _transcribe, usage, "transcription")
    segs = transcribe.mark_suspects(segs)
    if args.profile == "auto":
        detected = profile.detect(video.name, segs)
        if detected != prof["name"]:
            prof = profile.load(detected)
        labels = {"vocal": "声音与动作", "machine_learning": "文字、公式与画面", "general": "文字与画面"}
        print(f"  · 自动采用{labels.get(prof['name'], '通用')}侧重")
        usage.run["metadata"]["detected_profile"] = prof["name"]
    n_suspect = sum(1 for s in segs if s["suspect"])
    print(f"  · {len(segs)} 句，其中 {n_suspect} 句转写可疑")

    regions = []
    if prof.get("media", {}).get("audio_demos"):
        def _singing():
            wav = media.extract_audio(video, cache / "audio16k.wav")
            try:
                return singing.detect(wav)
            finally:
                wav.unlink(missing_ok=True)
        regions = load_or(cache / "singing.json", args.force, _singing, usage, "singing")
        n_sung = singing.tag(segs, regions)
        print(f"  · 找到 {len(regions)} 段唱歌或拖长音，涉及 {n_sung} 句转写")

    step("2/9 术语校对")
    pr = proofread.proofread(
        segs, prof, cl=cl if (use_llm and not args.no_proofread) else None, model=model,
        cache_dir=llm_cache, force=redo, usage=usage, lesson=video.name)
    print(f"  · 词表修正 {pr['local']} 处，模型修正 {pr['llm']} 处"
          + (f"；新学会 {'、'.join(pr['learned'])}" if pr["learned"] else ""))
    (cache / "transcript_fixed.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "transcript.txt").write_text("\n".join(
        f"[{media.fmt_ts(s['start'])}] #{s['id']} {'?' if s['suspect'] else ''}{'♪' if s.get('sung') else ''}{s['text']}"
        + (f"    （原：{s['raw']}）" if s.get("raw") else "") for s in segs), encoding="utf-8")
    cue_hits = visual_cues.find_cues(segs, args.cue_library)
    (cache / "visual_cues.json").write_text(
        json.dumps(cue_hits, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  · 命中 {len(cue_hits)} 条视觉提示语")

    step("3/9 镜头检测（候选关键帧）")
    if args.no_scenes:
        cuts = []
    else:
        cuts = load_or(cache / "scenes.json", args.force, lambda: scenes.detect_scenes(video),
                       usage, "scenes")
    print(f"  · {len(cuts)} 个镜头切换点")

    step("4/9 提取小节与要点")
    if use_llm:
        notes = analyze.extract(segs, prof, cuts, dur, cl=cl, model=model, visual_cues=cue_hits,
                                singing=regions, cache_dir=llm_cache, force=redo, usage=usage,
                                note_language=args.note_lang)
    else:
        notes = analyze.fallback(segs, dur)
    analyze.assign_ids(notes)
    print(f"  · {len(notes['sections'])} 个小节，{sum(1 for _ in analyze.iter_items(notes))} 条内容")

    step("5/9 DeepSeek 视觉选帧（课件文字也会交给整理）")
    if args.no_llm or args.no_vision:
        print("  · 已跳过")
    else:
        # Keyed by the section layout, so a re-analysis that moves sections re-picks frames.
        layout = sha256(json.dumps([(s["start"], s["end"], s["title"]) for s in notes["sections"]],
                                   ensure_ascii=False).encode()).hexdigest()[:12]
        try:
            selections = load_or(
                cache / f"vision_{layout}.json",
                args.force or args.revisualize,
                lambda: vision.analyze_sections(
                    video, notes, cuts, cache / "vision_frames", visual_cues=cue_hits,
                    usage=usage, note_language=args.note_lang),
                usage, "vision",
            )
            vision.apply_results(notes, selections)
            print(f"  · {len(selections)}/{len(notes['sections'])} 个小节使用真实画面说明")
        except Exception as e:  # Vision is optional; retain transcript-inferred figures on failure.
            print(f"  · 视觉选帧不可用，沿用文字推断：{e}")

    step("6/9 整理结构（合并小节、分章、去重、摘要、复习）")
    if use_llm:
        organize.organize(notes, prof, cl=cl, model=model, cache_dir=llm_cache, force=redo,
                          usage=usage, note_language=args.note_lang, quiz=args.quiz)
    else:
        organize.default_structure(notes)
    print(f"  · {len(notes['sections'])} 个小节，{len(notes['chapters'])} 章")

    step("7/9 审核")
    quality = {"lines": len(segs), "suspect_lines": n_suspect, "proofread": pr}
    if use_llm and not args.no_review:
        review_model = llm.pick_review_model(cl, model, strict=args.strict_review)
        rv = review.review(notes, segs, prof, cl=cl, model=review_model, cache_dir=llm_cache,
                           force=redo, usage=usage, note_language=args.note_lang)
        if rv.get("fixes"):
            n_derived = review.propagate(notes, rv, cl=cl, model=review_model, cache_dir=llm_cache,
                                         force=redo, usage=usage, note_language=args.note_lang)
            if n_derived:
                print(f"  · 摘要和自测题里跟着改了 {n_derived} 处")
        quality["review"] = rv
        print(f"  · 标记 {len(rv['issues'])} 条（其中改正 {rv.get('fixed', 0)} 条），补充 {rv['added']} 条（审核模型：{review_model}）")
    else:
        quality["review_skipped"] = True
        print("  · 已跳过")

    step("8/9 证据校验（本地）")
    quality["evidence"] = evidence.check(notes, segs)
    ev = quality["evidence"]
    print(f"  · {ev['items']} 条内容：无依据 {ev['no_evidence']}，对不上 {ev['weak_evidence']}，"
          f"依据可疑 {ev['low_confidence']}")
    notes["quality"] = quality
    notes["note_language"] = args.note_lang
    notes["content_profile"] = prof["name"]

    if regions and (moved := singing.fit_demos(notes, regions)):
        print(f"  · {moved} 段示范的起止已按歌声对齐")

    step("9/9 截取关键帧、示范音频并生成笔记")
    for i, s in enumerate(notes["sections"], 1):
        # A vision-selected timestamp must reproduce the exact frame the model inspected.
        t = s["figure"]["time"] if s["figure"].get("source") == "vision" \
            else scenes.snap(s["figure"]["time"], cuts)
        t = min(max(t, s["start"]), max(s["end"] - 0.5, s["start"]))
        s["figure"]["time"] = t
        img = frames_dir / f"s{i:02d}.jpg"
        try:
            media.grab_frame(video, t, img)
            s["frame"] = img.relative_to(out).as_posix()
        except Exception as e:  # noqa: BLE001
            print(f"  · 第 {i} 节截图失败：{e}")
        for j, d in enumerate(s["demos"], 1):
            clip = audio_dir / f"s{i:02d}_demo{j}_{int(d['start'])}s.m4a"
            try:
                media.cut_audio(video, d["start"], d["end"], clip)
                d["file"] = clip.relative_to(out).as_posix()
            except Exception as e:  # noqa: BLE001
                print(f"  · 示范音频截取失败：{e}")
    n_demo = sum(len(s["demos"]) for s in notes["sections"])
    print(f"  · {len(notes['sections'])} 张截图，{n_demo} 段示范音频")
    (out / "notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")

    writer = render.write_markdown if args.format == "md" else render.write_html
    result = writer(notes, out / f"notes.{args.format}", video, prof, with_mindmap=args.mindmap)

    usage.finish("completed")
    totals = usage.run["totals"]
    costs = totals["estimated_cost_cny"]
    print(f"\n✅ 完成，用时 {time.time() - t0:.0f}s\n   {result}")
    print(f"   Token：输入 {totals['prompt_tokens']} / 输出 {totals['completion_tokens']}"
          f"；估算费用 ¥{costs['off_peak']:.4f}–¥{costs['peak']:.4f}")
    print(f"   用量记录：{usage.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
