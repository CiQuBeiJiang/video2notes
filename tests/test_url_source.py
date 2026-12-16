from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from v2n.url_source import (_ArticleParser, _normalize_article, _pick_manual_subtitle,
                            subtitle_segments, validate_public_url)


class UrlSourceTests(unittest.TestCase):
    def test_article_parser_prefers_main_content(self):
        parser = _ArticleParser()
        parser.feed("""
        <html><head><title>测试课程</title></head><body>
        <nav><p>首页 导航 导航</p></nav>
        <main><h1>第一章</h1><p>这是足够长的正文段落，用来验证正文抽取。</p>
        <p>第二段正文继续说明课程的关键内容和实际用途。</p></main>
        <footer><p>版权信息</p></footer></body></html>
        """)
        title, text = parser.result()
        self.assertEqual(title, "测试课程")
        self.assertIn("第一章", text)
        self.assertNotIn("导航", text)
        self.assertNotIn("版权信息", text)

    def test_private_url_is_rejected(self):
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaisesRegex(ValueError, "公开互联网"):
                validate_public_url("http://localhost/private")

    def test_article_notes_have_no_fake_timestamps(self):
        notes = _normalize_article({
            "title": "标题", "one_liner": "一句话", "summary_points": ["重点"],
            "sections": [{"title": "章节", "points": ["内容"], "cautions": [], "actions": []}],
            "quiz": [{"q": "问题", "a": "答案"}],
        }, "备用", "https://example.com/article")
        self.assertEqual(notes["source_type"], "article")
        self.assertNotIn("at", notes["sections"][0]["points"][0])
        self.assertEqual(notes["chapters"][0]["sections"], [0])

    def test_article_can_be_normalized_as_english_notes(self):
        notes = _normalize_article({
            "title": "Gradient Descent", "one_liner": "An optimization method.",
            "summary_points": ["Follow the negative gradient."],
            "sections": [{"title": "Update rule", "points": ["Choose a learning rate."],
                          "cautions": [], "actions": []}], "quiz": [],
        }, "Fallback", "https://example.com/ml", "en")
        self.assertEqual(notes["note_language"], "en")
        self.assertEqual(notes["chapters"][0]["title"], "Article outline")

    def test_manual_subtitle_prefers_requested_language(self):
        data = {"language": "en", "subtitles": {"zh-Hans": [{}], "en": [{}]}}
        self.assertEqual(_pick_manual_subtitle(data, "en"), "en")
        self.assertEqual(_pick_manual_subtitle(data, "zh"), "zh-Hans")

    def test_webvtt_becomes_timestamped_sentences(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "lesson.en.vtt"
            path.write_text("""WEBVTT

00:00:01.000 --> 00:00:03.000
Breath support is not about pushing

00:00:03.000 --> 00:00:05.000
more air.

00:00:06.000 --> 00:00:08.000
Keep the ribs open.
""", encoding="utf-8")
            segments = subtitle_segments(path)
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0]["text"], "Breath support is not about pushing more air.")
        self.assertEqual((segments[0]["start"], segments[0]["end"]), (1.0, 5.0))
        self.assertEqual(segments[1]["id"], 1)


class SubtitleFallbackTests(unittest.TestCase):
    def test_subtitle_failure_falls_back_to_whisper(self):
        from unittest import mock
        from v2n import url_source
        with mock.patch.object(url_source, "_fetch_manual_subtitle", side_effect=RuntimeError("429")):
            self.assertEqual(url_source._download_manual_subtitle("https://x", Path("."), "a", "auto"), (None, ""))


if __name__ == "__main__":
    unittest.main()
