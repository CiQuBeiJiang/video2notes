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
from pathlib import Path

from dotenv import load_dotenv

from v2n import analyze, media, render, scenes, transcribe, vision, visual_cues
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
    ap = argparse.ArgumentParser(description="声乐课视频 → 图文笔记（Markdown / HTML）")
    ap.add_argument("video", type=Path)
    ap.add_argument("-o", "--out", type=Path, help="输出目录，默认 <视频名>_notes/")
    ap.add_argument("--model", default="turbo",
                    help="Whisper 模型：tiny/small/medium/large-v3/turbo（默认 turbo），或 HF 仓库名")
    ap.add_argument("--lang", default="zh", help="语言，默认 zh")
    ap.add_argument("--backend", default="auto", choices=["auto", "mlx", "faster"])
    ap.add_argument("-f", "--format", default="md", choices=["md", "html"],
                    help="输出格式：md（默认）或 html（示范音频可直接播放）")
    ap.add_argument("--no-llm", action="store_true", help="跳过 LLM，按 3 分钟固定分段")
    ap.add_argument("--no-vision", action="store_true", help="跳过 DeepSeek 视觉选帧")
    ap.add_argument("--no-scenes", action="store_true", help="跳过镜头检测（长视频更快）")
    ap.add_argument("--force", action="store_true", help="忽略缓存，全部重算")
    ap.add_argument("--reanalyze", action="store_true", help="只重做 LLM 分析（保留转写缓存）")
    ap.add_argument("--revisualize", action="store_true", help="只重做视觉选帧（保留转写和课程分析缓存）")
    ap.add_argument("--cue-library", type=Path, help="自定义视觉提示词库 JSON")
    args = ap.parse_args()

    load_dotenv(Path(__file__).resolve().parent / ".env")
    load_dotenv()  # also a .env in the current folder
    media.check_ffmpeg()

    video = args.video.expanduser().resolve()
    if not video.exists():
        print(f"找不到视频：{video}", file=sys.stderr)
        return 1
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
        "backend": args.backend,
        "options": {
            "no_llm": args.no_llm,
            "no_vision": args.no_vision,
            "no_scenes": args.no_scenes,
            "force": args.force,
            "reanalyze": args.reanalyze,
            "revisualize": args.revisualize,
        },
    })
    t0 = time.time()

    dur = media.duration(video)
    print(f"视频：{video.name}（{media.fmt_ts(dur)}）\n输出：{out}")

    step("1/6 提取音频并转写")
    def _transcribe():
        wav = media.extract_audio(video, cache / "audio16k.wav")
        segs = transcribe.transcribe(wav, args.model, args.lang, args.backend)
        wav.unlink(missing_ok=True)
        return segs
    segs = load_or(cache / "transcript.json", args.force, _transcribe, usage, "transcription")
    print(f"  · {len(segs)} 句")
    (out / "transcript.txt").write_text(
        "\n".join(f"[{media.fmt_ts(s['start'])}] {s['text']}" for s in segs), encoding="utf-8")
    cue_hits = visual_cues.find_cues(segs, args.cue_library)
    (cache / "visual_cues.json").write_text(
        json.dumps(cue_hits, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  · 命中 {len(cue_hits)} 条视觉提示语")

    step("2/6 镜头检测（候选关键帧）")
    if args.no_scenes:
        cuts = []
    else:
        cuts = load_or(cache / "scenes.json", args.force, lambda: scenes.detect_scenes(video),
                       usage, "scenes")
    print(f"  · {len(cuts)} 个镜头切换点")

    step("3/6 LLM 分析课程结构")
    if args.no_llm:
        notes = analyze.fallback(segs, dur)
    else:
        notes = load_or(cache / "analysis.json", args.force or args.reanalyze,
                        lambda: analyze.analyze(
                            segs, cuts, dur, visual_cues=cue_hits,
                            parts_cache=cache / "analysis_parts", usage=usage),
                        usage, "analysis")
        notes = analyze.normalize(notes, dur)
    print(f"  · {len(notes['sections'])} 个小节")

    step("4/6 DeepSeek 视觉选帧")
    if args.no_llm or args.no_vision:
        print("  · 已跳过")
    else:
        try:
            selections = load_or(
                cache / "vision.json",
                args.force or args.reanalyze or args.revisualize,
                lambda: vision.analyze_sections(
                    video, notes, cuts, cache / "vision_frames", visual_cues=cue_hits,
                    usage=usage),
                usage, "vision",
            )
            vision.apply_results(notes, selections)
            print(f"  · {len(selections)}/{len(notes['sections'])} 个小节使用真实画面说明")
        except Exception as e:  # Vision is optional; retain transcript-inferred figures on failure.
            print(f"  · 视觉选帧不可用，沿用文字推断：{e}")

    step("5/6 截取关键帧与示范音频")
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

    step(f"6/6 生成笔记（{args.format}）")
    writer = render.write_markdown if args.format == "md" else render.write_html
    result = writer(notes, out / f"notes.{args.format}", video.name)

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
