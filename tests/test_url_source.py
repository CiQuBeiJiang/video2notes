from __future__ import annotations

import unittest
from unittest import mock

from v2n.url_source import _ArticleParser, _normalize_article, validate_public_url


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


if __name__ == "__main__":
    unittest.main()
