from __future__ import annotations

import unittest
import json
import shutil
import subprocess
from unittest import mock
from pathlib import Path
from tempfile import TemporaryDirectory

from v2n.webapp import _fmt_time, _lesson_video, build_command, set_env_value, video_meta, video_preview


class WebAppTests(unittest.TestCase):
    def test_build_command_uses_explicit_options(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "lesson.mp4"
            video.touch()
            out = root / "notes"
            command, actual_out, fmt = build_command({
                "video": str(video), "out": str(out), "format": "html",
                "model": "small", "backend": "auto", "lang": "zh", "note_lang": "en",
                "no_vision": True, "reanalyze": True, "quiz": 99,
            })
            self.assertEqual(actual_out, out.resolve())
            self.assertEqual(fmt, "html")
            self.assertIn("--no-vision", command)
            self.assertIn("--reanalyze", command)
            self.assertIn("small", command)
            self.assertIn("--note-lang", command)
            self.assertEqual(command[command.index("--note-lang") + 1], "en")
            self.assertEqual(command[command.index("--profile") + 1], "auto")
            self.assertEqual(command[command.index("--quiz") + 1], "30")

    def test_build_command_accepts_public_url(self):
        with mock.patch("v2n.url_source.validate_public_url", return_value="https://example.com/course"):
            command, out, fmt = build_command({
                "source_url": "https://example.com/course", "format": "md",
                "model": "turbo", "backend": "auto", "lang": "zh",
            })
        self.assertEqual(fmt, "md")
        self.assertIn("v2n.url_source", command)
        self.assertIn("https://example.com/course", command)
        self.assertIn("--prefer-subtitles", command)
        self.assertEqual(command[command.index("--note-lang") + 1], "zh")
        from v2n import library
        self.assertEqual(out.parent, library.root().resolve())

    def test_build_command_requires_a_source(self):
        with self.assertRaisesRegex(ValueError, "课程网址"):
            build_command({})

    def test_set_env_value_preserves_other_settings(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("DEEPSEEK_API_KEY=old\nDEEPSEEK_MODEL=flash\n", encoding="utf-8")
            set_env_value(path, "DEEPSEEK_API_KEY", "sk-new-value")
            text = path.read_text(encoding="utf-8")
            self.assertIn("DEEPSEEK_API_KEY=sk-new-value", text)
            self.assertIn("DEEPSEEK_MODEL=flash", text)

    def test_formats_lesson_duration(self):
        self.assertEqual(_fmt_time(45), "0:45")
        self.assertEqual(_fmt_time(2718), "45:18")
        self.assertEqual(_fmt_time(3671), "1:01:11")

    def test_finds_original_lesson_video_from_usage(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "lesson.mp4"
            video.write_bytes(b"video")
            out = root / "notes"
            out.mkdir()
            (out / "usage.json").write_text(json.dumps({"runs": [{
                "metadata": {"video": str(video)},
            }]}), encoding="utf-8")
            self.assertEqual(_lesson_video(out), video.resolve())

    def test_review_model_is_cheap_unless_strict(self):
        from unittest import mock
        from v2n import llm
        with mock.patch.dict("os.environ", {"DEEPSEEK_REVIEW_MODEL": ""}), \
             mock.patch.object(llm, "_models", return_value=["deepseek-flash", "deepseek-v4-pro"]):
            self.assertEqual(llm.pick_review_model(None, "deepseek-flash"), "deepseek-flash")
            self.assertEqual(llm.pick_review_model(None, "deepseek-flash", strict=True), "deepseek-v4-pro")

    def test_url_prelude_does_not_count_as_a_pipeline_step(self):
        from v2n.webapp import JobState
        job = JobState()
        job.steps, job.step_index, job.progress, job.stage = 9, 0, 1.0, ""
        job._append_log("◆ 下载课程视频")
        self.assertEqual((job.step_index, job.stage), (0, "下载课程视频"))
        job._append_log("  · 下载课程视频 50%")
        self.assertEqual(job.step_index, 0)
        self.assertAlmostEqual(job.progress, 4.0)
        job._append_log("▶ 1/9 提取音频并转写")
        self.assertEqual((job.step_index, job.steps), (1, 9))
        job._append_log("▶ 2/4 提取正文（1200 字）")
        self.assertEqual((job.step_index, job.steps), (2, 4))

    def test_usage_summary_adds_up_every_run(self):
        from v2n.webapp import _usage_summary
        with TemporaryDirectory() as directory:
            out = Path(directory)
            run = {"totals": {"total_tokens": 10, "estimated_cost_cny": {"off_peak": 1.0, "peak": 2.0}}}
            (out / "usage.json").write_text(json.dumps({"runs": [run, run]}), encoding="utf-8")
            (out / "usage_run1.json").write_text(json.dumps({"runs": [run]}), encoding="utf-8")
            total = _usage_summary(out)
            self.assertEqual((total["tokens"], total["runs"]), (30, 3))
            self.assertAlmostEqual(total["cost_off_peak"], 3.0)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_video_preview_returns_real_jpeg_and_duration(self):
        with TemporaryDirectory() as directory:
            video = Path(directory) / "preview.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi",
                "-i", "testsrc=size=320x180:rate=5:d=2",
                "-pix_fmt", "yuv420p", str(video),
            ], check=True)
            meta = video_meta(video)
            preview = video_preview(video)
            self.assertAlmostEqual(meta["duration_seconds"], 2, places=1)
            self.assertEqual(meta["duration"], "0:02")
            self.assertTrue(preview.startswith(b"\xff\xd8"))


class OriginCheckTests(unittest.TestCase):
    """Other websites must not be able to drive the local server."""

    @classmethod
    def setUpClass(cls):
        import threading
        from v2n.webapp import make_server
        cls.server = make_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _req(self, method, path, headers=None, body=None):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        conn.putrequest(method, path, skip_host=True)
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        data = body.encode() if body else b""
        conn.putheader("Content-Length", str(len(data)))
        conn.endheaders(data)
        return conn.getresponse().status

    def test_same_origin_allowed(self):
        host = f"127.0.0.1:{self.port}"
        self.assertEqual(self._req("GET", "/api/status", {"Host": host}), 200)
        self.assertEqual(self._req("POST", "/api/stop", {
            "Host": host, "Origin": f"http://{host}", "Content-Type": "application/json"}, "{}"), 200)

    def test_rebound_host_rejected(self):
        self.assertEqual(self._req("GET", "/api/status", {"Host": f"evil.example:{self.port}"}), 403)

    def test_cross_site_form_rejected(self):
        host = f"127.0.0.1:{self.port}"
        self.assertEqual(self._req("POST", "/api/key", {
            "Host": host, "Origin": "https://evil.example", "Content-Type": "text/plain"},
            '{"key": "sk-attacker-key-123"}'), 403)
        self.assertEqual(self._req("POST", "/api/key", {
            "Host": host, "Origin": "https://evil.example", "Content-Type": "application/json"},
            '{"key": "sk-attacker-key-123"}'), 403)


if __name__ == "__main__":
    unittest.main()
