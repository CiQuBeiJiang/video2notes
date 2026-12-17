"""End-to-end run of v2n.py with a fake LLM (no network, no Whisper: transcript cache is seeded)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TRANSCRIPT = [
    {"start": 0.0, "end": 3.0, "text": "今天我们练习气息支撑，", "conf": 0.9},
    {"start": 3.0, "end": 6.0, "text": "吸气的时候肩膀不要怂起来，", "conf": 0.9},
    {"start": 6.0, "end": 9.0, "text": "要把气吸到腰部，感觉腰围向外扩张。", "conf": 0.9},
    {"start": 9.0, "end": 12.0, "text": "接下来练习母音啊，软额要抬起来。", "conf": 0.4},
    {"start": 12.0, "end": 14.0, "text": "谢谢观看", "conf": 0.9},
]


def fake_reply(messages):
    user = messages[-1]["content"]
    if "只校对专业术语" in user:
        return {"fixes": [{"id": 3, "from": "母音啊", "to": "母音“啊”"}]}
    if "把上面这段转写整理成小节" in user:
        return {"title": "气息", "summary": "讲气息。", "sections": [
            {"title": "吸气不耸肩", "start": 0, "end": 9,
             "points": [{"text": "吸气时肩膀不要耸起来", "ev": [1]},
                        {"text": "把气吸到腰部，腰围向外扩张", "ev": [2]},
                        {"text": "唱歌要用力喊", "ev": []}],
             "mistakes": [{"text": "吸气耸肩", "ev": [1]}], "exercises": [], "demos": [],
             "figure": {"time": 4, "caption": "示范吸气"}},
            {"title": "母音啊", "start": 9, "end": 14,
             "points": [{"text": "唱母音时软腭抬起", "ev": [3]},
                        {"text": "吸气时肩膀放松不耸", "ev": [1]}],
             "mistakes": [], "exercises": [{"text": "母音“啊”长音", "ev": [3]}],
             "demos": [{"start": 9, "end": 12, "desc": "老师示范"}],
             "figure": {"time": 10, "caption": ""}}]}
    if "请做结构整理" in user:
        return {"title": "气息支撑与母音", "one_liner": "先把气吸到腰，再打开口腔。",
                "summary": ["吸气不耸肩", "软腭抬起"],
                "chapters": [{"title": "气息", "sections": [1]}, {"title": "共鸣", "sections": [2]}],
                "drop": ["s2.p2"], "practice": ["每天叉腰吸气 10 次"],
                "quiz": [{"q": "吸气时肩膀应该怎样？", "a": "放松，不耸起。"}]}
    if "你是审稿人" in user:
        return {"issues": [{"id": "s1.p3", "type": "contradiction", "note": "用力喊会伤嗓",
                            "suggest": "用气息支撑而不是喉咙使劲"}],
                "missing": [{"section": 1, "kind": "points", "text": "今天的主题是气息支撑", "ev": [0]}]}
    raise AssertionError(user[:200])


class FakeClient:
    def __init__(self):
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.models = SimpleNamespace(list=lambda: SimpleNamespace(data=[SimpleNamespace(id="fake-flash")]))

    def _create(self, **kw):
        self.calls.append(kw)
        content = json.dumps(fake_reply(kw["messages"]), ensure_ascii=False)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content),
                                                        finish_reason="stop")],
                               usage={"prompt_tokens": 100, "completion_tokens": 10})


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class PipelineTests(unittest.TestCase):
    def run_pipeline(self, fmt, extra=()):
        main_mod = sys.modules["v2n_main"]
        fake = FakeClient()
        argv = ["v2n.py", str(self.video), "-o", str(self.out), "-f", fmt, "--no-vision", *extra]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch("v2n.llm.client", return_value=fake), \
                mock.patch("v2n.profile.USER_DIR", self.tmp / "user_data"):
            self.assertEqual(main_mod.main(), 0)
        return fake

    def setUp(self):
        self._dir = TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.video = self.tmp / "lesson.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:d=14",
                        "-f", "lavfi", "-i", "sine=d=14", "-shortest", "-pix_fmt", "yuv420p",
                        str(self.video)], check=True)
        self.out = self.tmp / "notes"
        (self.out / "cache").mkdir(parents=True)
        (self.out / "cache" / "transcript.json").write_text(json.dumps(TRANSCRIPT, ensure_ascii=False))
        # v2n.py is a script next to the v2n package; import it under another name.
        import importlib.util
        spec = importlib.util.spec_from_file_location("v2n_main", ROOT / "v2n.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["v2n_main"] = mod
        spec.loader.exec_module(mod)

    def tearDown(self):
        self._dir.cleanup()

    def test_markdown_structure_flags_and_cache(self):
        fake = self.run_pipeline("md", ["--mindmap"])
        md = (self.out / "notes.md").read_text(encoding="utf-8")
        notes = json.loads((self.out / "notes.json").read_text(encoding="utf-8"))
        # structure
        self.assertIn("# 气息支撑与母音", md)
        self.assertIn("> 先把气吸到腰，再打开口腔。", md)
        self.assertIn("## 本课摘要", md)
        self.assertIn("```mermaid", md)
        self.assertIn("## 一、气息", md)
        self.assertIn("### 1.1 吸气不耸肩", md)
        self.assertIn("## 二、共鸣", md)
        self.assertIn("### 2.1 母音啊", md)
        self.assertIn("## 课后复习", md)
        self.assertIn("- [ ] 每天叉腰吸气 10 次", md)
        # proofreading: known fix (软额→软腭) + model fix, original kept
        tx = (self.out / "transcript.txt").read_text(encoding="utf-8")
        self.assertIn("软腭", tx)
        self.assertIn("原：", tx)
        # duplicate dropped by organize
        self.assertNotIn("吸气时肩膀放松不耸", md)
        # evidence: missing ev flagged, suspect source flagged, timestamps attached
        self.assertIn("未找到原文依据", md)
        self.assertIn("转写可能有误", md)
        self.assertIn("〔00:03〕", md)
        # review: the contradicted item is corrected (old text kept in the flag), and an added item
        self.assertIn("建议向老师确认", md)
        self.assertIn("- 用气息支撑而不是喉咙使劲\n", md)
        self.assertIn("原来写的是：唱歌要用力喊", md)
        self.assertIn("审核补充", md)
        self.assertEqual(notes["quality"]["review"]["added"], 1)
        # hallucination line marked suspect
        self.assertIn("谢谢观看", tx)
        # Every LLM stage was called once; analysis and review share the transcript prefix.
        n = len(fake.calls)
        self.assertEqual(n, 4)
        ana = next(c for c in fake.calls if "整理成小节" in c["messages"][-1]["content"])
        rev = next(c for c in fake.calls if "你是审稿人" in c["messages"][-1]["content"])
        self.assertEqual(ana["messages"][0], rev["messages"][0])
        prefix = ana["messages"][1]["content"].split("---")[0]
        self.assertTrue(rev["messages"][1]["content"].startswith(prefix))
        # Re-run: everything comes from the content-addressed cache, no API calls.
        fake2 = self.run_pipeline("md")
        self.assertEqual(len(fake2.calls), 0)

    def test_html_has_player_and_review_off(self):
        fake = self.run_pipeline("html", ["--no-review"])
        page = (self.out / "notes.html").read_text(encoding="utf-8")
        self.assertIn('<video id="vid"', page)
        self.assertIn("../lesson.mp4", page)
        self.assertIn('class="ts"', page)
        self.assertIn("审核：已跳过", page)
        self.assertFalse(any("你是审稿人" in c["messages"][-1]["content"] for c in fake.calls))

    def test_no_llm_mode(self):
        argv = ["v2n.py", str(self.video), "-o", str(self.out), "--no-llm"]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch("v2n.profile.USER_DIR", self.tmp / "user_data"):
            self.assertEqual(sys.modules["v2n_main"].main(), 0)
        self.assertIn("## 一、课程内容", (self.out / "notes.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
