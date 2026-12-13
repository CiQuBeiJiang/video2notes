from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from v2n.webapp import build_command, set_env_value


class WebAppTests(unittest.TestCase):
    def test_build_command_uses_explicit_options(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "lesson.mp4"
            video.touch()
            out = root / "notes"
            command, actual_out, fmt = build_command({
                "video": str(video), "out": str(out), "format": "html",
                "model": "small", "backend": "auto", "lang": "zh",
                "no_vision": True, "reanalyze": True,
            })
            self.assertEqual(actual_out, out.resolve())
            self.assertEqual(fmt, "html")
            self.assertIn("--no-vision", command)
            self.assertIn("--reanalyze", command)
            self.assertIn("small", command)

    def test_set_env_value_preserves_other_settings(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("DEEPSEEK_API_KEY=old\nDEEPSEEK_MODEL=flash\n", encoding="utf-8")
            set_env_value(path, "DEEPSEEK_API_KEY", "sk-new-value")
            text = path.read_text(encoding="utf-8")
            self.assertIn("DEEPSEEK_API_KEY=sk-new-value", text)
            self.assertIn("DEEPSEEK_MODEL=flash", text)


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
