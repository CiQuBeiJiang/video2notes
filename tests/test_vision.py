from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from v2n.vision import _choose, apply_results, candidate_times
from v2n.visual_cues import find_cues


class VisionTests(unittest.TestCase):
    def test_candidate_times_are_bounded_and_unique(self):
        section = {"start": 10, "end": 110, "figure": {"time": 55}}
        times = candidate_times(section, [9, 39, 79, 120])
        self.assertLessEqual(len(times), 5)
        self.assertTrue(all(10 <= value <= 109.5 for value in times))
        self.assertEqual(len(times), len(set(times)))

    def test_visual_cue_is_prioritized(self):
        section = {"start": 10, "end": 110, "figure": {"time": 55}}
        cues = [{"time": 22.5, "weight": 4}]
        times = candidate_times(section, [], cues)
        self.assertIn(22.5, times)

    def test_find_cues_prefers_stronger_phrase(self):
        segs = [{"start": 1, "end": 3, "text": "大家看这里，注意我的口型"}]
        hits = find_cues(segs)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["group"], "attention")
        self.assertEqual(hits[0]["time"], 3.5)

    def test_empty_vision_response_is_retried(self):
        class Completions:
            calls = 0

            def create(self, **kwargs):
                self.calls += 1
                content = "" if self.calls == 1 else '{"choice": 1, "caption": "清晰画面"}'
                message = SimpleNamespace(content=content)
                return SimpleNamespace(choices=[SimpleNamespace(message=message)])

        completions = Completions()
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        with TemporaryDirectory() as directory:
            image = Path(directory) / "frame.jpg"
            image.write_bytes(b"fake jpeg")
            result = _choose(client, "test-model", {"title": "测试"}, [(1.0, image)], [])
        self.assertEqual(result["choice"], 1)
        self.assertEqual(completions.calls, 2)

    def test_apply_results_updates_only_valid_section(self):
        notes = {"sections": [
            {"start": 10, "end": 20, "figure": {"time": 15, "caption": "旧说明"}},
        ]}
        apply_results(notes, [
            {"section": 0, "time": 16, "caption": "老师抬手示范呼吸"},
            {"section": 3, "time": 1, "caption": "越界"},
        ])
        self.assertEqual(notes["sections"][0]["figure"]["time"], 16)
        self.assertEqual(notes["sections"][0]["figure"]["source"], "vision")


if __name__ == "__main__":
    unittest.main()
