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


if __name__ == "__main__":
    unittest.main()
