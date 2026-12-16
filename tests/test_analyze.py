from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from v2n import analyze, profile
from v2n.llm import call


class _Completions:
    def __init__(self):
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        content = '{"sections": [}' if self.calls == 1 else '{"sections": []}'
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class AnalyzeTests(unittest.TestCase):
    def test_invalid_json_is_retried(self):
        completions = _Completions()
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        result = call(client, "test-model", [{"role": "user", "content": "test prompt"}])
        self.assertEqual(result, {"sections": []})
        self.assertEqual(completions.calls, 2)

    def test_text_focused_profile_drops_requested_audio_clips(self):
        returned = {"title": "Regression", "summary": "", "sections": [{
            "title": "Least squares", "start": 0, "end": 20,
            "points": [], "mistakes": [], "exercises": [],
            "demos": [{"start": 2, "end": 8, "desc": "Formula walkthrough"}],
            "figure": {"time": 5, "caption": "Equation"},
        }]}
        segs = [{"id": 0, "start": 0, "end": 20, "text": "linear regression", "suspect": False}]
        with mock.patch("v2n.analyze.llm.call_json", return_value=returned) as invoke:
            notes = analyze.extract(segs, profile.load("machine_learning"), [], 20,
                                    cl=object(), model="fake")
        self.assertEqual(notes["sections"][0]["demos"], [])
        self.assertIn("必须为空数组", invoke.call_args.args[2][-1]["content"])


if __name__ == "__main__":
    unittest.main()
