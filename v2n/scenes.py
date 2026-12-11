"""Candidate keyframes via PySceneDetect."""
from __future__ import annotations

from pathlib import Path


def detect_scenes(video: Path, threshold: float = 27.0) -> list[float]:
    """Return start times (seconds) of detected scenes; [] on failure."""
    try:
        from scenedetect import ContentDetector, SceneManager, open_video
    except ImportError:
        print("  · 未安装 scenedetect，跳过镜头检测")
        return []
    try:
        vid = open_video(str(video))
        sm = SceneManager()
        sm.auto_downscale = True
        sm.add_detector(ContentDetector(threshold=threshold, min_scene_len=int(vid.frame_rate * 2)))
        # Sample every 3rd frame: lesson videos change slowly, this keeps it fast.
        sm.detect_scenes(vid, frame_skip=2, show_progress=False)
        return [round(s.get_seconds(), 2) for s, _ in sm.get_scene_list()]
    except Exception as e:  # noqa: BLE001
        print(f"  · 镜头检测失败（{e}），继续")
        return []


def snap(t: float, candidates: list[float], window: float = 4.0, settle: float = 1.0) -> float:
    """Move t to a nearby scene start (+settle s, so the cut has finished), if one is close."""
    near = [c for c in candidates if c > 0.5 and abs(c - t) <= window]  # 0 is not a cut
    if not near:
        return t
    return min(near, key=lambda c: abs(c - t)) + settle
