"""Measure the review step: plant known mistakes in finished notes and count what it catches.

  .venv/bin/python scripts/eval_review.py user_data/eval/mutations.json --models deepseek-flash deepseek-v4-pro

The spec maps a lesson name to {dir, profile, lang, edit: {item id: wrong text}, drop: [item ids]}.
Results (flags on planted items, flags on untouched items, cost) go next to the spec as JSON.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

from v2n import llm, profile, review  # noqa: E402
from v2n.analyze import ITEM_KINDS, iter_items  # noqa: E402
from v2n.usage import UsageTracker  # noqa: E402


def prepare(notes: dict, spec: dict) -> dict:
    """Undo the earlier review (flags, added items), then plant the mistakes."""
    notes = copy.deepcopy(notes)
    for sec in notes["sections"]:
        for kind in ITEM_KINDS:
            sec[kind] = [it for it in sec[kind] if ".r" not in it["id"] and it["id"] not in spec["drop"]]
    known = set()
    for _s, _k, it in iter_items(notes):
        it["flags"] = []
        known.add(it["id"])
        it["text"] = spec["edit"].get(it["id"], it["text"])
    for key in ("homework", "practice", "quiz"):
        for it in notes.get(key) or []:
            if isinstance(it, dict):
                it["flags"] = []
    unknown = set(spec["edit"]) - known
    if unknown:
        raise SystemExit(f"找不到条目：{sorted(unknown)}")
    return notes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("spec", type=Path)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--run", default="1", help="标签；换一个标签就会重新调用模型")
    args = ap.parse_args()
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    cl = llm.client()
    for name, spec in json.loads(args.spec.read_text(encoding="utf-8")).items():
        if args.only and name not in args.only:
            continue
        src = Path(spec["dir"]).expanduser()
        base = json.loads((src / "notes.json").read_text(encoding="utf-8"))
        segs = json.loads((src / "cache" / "transcript_fixed.json").read_text(encoding="utf-8"))
        segs = segs["segs"] if isinstance(segs, dict) else segs
        for model in args.models:
            out = args.spec.parent / f"{args.spec.stem}_{name}_{model}_{args.run}"
            out.mkdir(parents=True, exist_ok=True)
            usage = UsageTracker(out / "usage.json", {"eval": name, "model": model})
            notes = prepare(base, spec)
            rep = review.review(notes, segs, profile.load(spec["profile"]), cl=cl, model=model,
                                cache_dir=out / "llm", usage=usage, note_language=spec["lang"])
            usage.finish("completed")
            flagged = {i["id"] for i in rep["issues"]}
            result = {
                "lesson": name, "model": model, "planted": len(spec["edit"]),
                "caught": sorted(flagged & set(spec["edit"])),
                "missed": sorted(set(spec["edit"]) - flagged),
                "other_flags": [i for i in rep["issues"] if i["id"] not in spec["edit"]],
                "added": [[it["id"], it["text"]] for _s, _k, it in iter_items(notes) if ".r" in it["id"]],
                "cost": usage.run["totals"],
            }
            (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{name} {model}: 抓到 {len(result['caught'])}/{result['planted']}，"
                  f"其他标记 {len(result['other_flags'])}，补充 {rep['added']}，{result['cost']}", flush=True)


if __name__ == "__main__":
    main()
