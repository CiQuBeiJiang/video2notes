from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from v2n import prompts, render


class RenderLanguageTests(unittest.TestCase):
    def test_english_markdown_localizes_reader_facing_structure(self):
        notes = {
            "note_language": "en",
            "title": "Gradient Descent",
            "one_liner": "Iteratively minimize a loss function.",
            "summary_points": ["Update parameters against the gradient."],
            "sections": [{
                "title": "The update rule", "start": 0, "end": 20,
                "points": [{"text": "The learning rate controls step size.", "flags": []}],
                "mistakes": [], "exercises": [], "demos": [],
                "figure": {"time": 5, "caption": ""},
            }],
            "chapters": [{"title": "Optimization", "sections": [0]}],
            "homework": [], "practice": [],
            "quiz": [{"q": "What controls step size?", "a": "The learning rate.", "flags": []}],
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "notes.md"
            render.write_markdown(notes, path, Path("lesson.mp4"))
            text = path.read_text(encoding="utf-8")
        self.assertIn("Source: `lesson.mp4`", text)
        self.assertIn("## Lesson summary", text)
        self.assertIn("## Contents", text)
        self.assertIn("**Key concepts**", text)
        self.assertIn("### Self-check", text)
        self.assertIn("<summary>Answer</summary>", text)
        self.assertNotIn("本课摘要", text)

    def test_prompt_language_instruction_defaults_to_chinese(self):
        self.assertIn("简体中文", prompts.output_language("zh"))
        self.assertIn("English", prompts.output_language("en"))


if __name__ == "__main__":
    unittest.main()
