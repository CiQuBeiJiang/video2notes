from __future__ import annotations

import unittest

from v2n import profile


class ProfileDetectionTests(unittest.TestCase):
    def test_detects_voice_lesson_from_transcript(self):
        segs = [{"text": "练习气息支撑，唱母音时把软腭抬起来。"}]
        self.assertEqual(profile.detect("第 2 课.mp4", segs), "vocal")

    def test_detects_machine_learning_from_title(self):
        self.assertEqual(profile.detect("Understanding Linear Regression.mp4"), "machine_learning")

    def test_unrelated_lecture_uses_general_text_and_image_mode(self):
        segs = [{"text": "今天介绍罗马帝国的城市规划。"}]
        self.assertEqual(profile.detect("历史公开课.mp4", segs), "general")


if __name__ == "__main__":
    unittest.main()
