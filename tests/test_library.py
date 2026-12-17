import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from v2n import library, study, webapp


def make_lesson(folder: Path, title: str, video: str = "", url: str = "") -> Path:
    folder.mkdir(parents=True)
    (folder / "notes.json").write_text(json.dumps(
        {"title": title, "source_url": url, "quiz": [{"q": "为什么？", "a": "因为"}]}, ensure_ascii=False),
        encoding="utf-8")
    (folder / "usage.json").write_text(json.dumps({"runs": [{"metadata": {"video": video}}]}), encoding="utf-8")
    (folder / "notes.md").write_text(f"# {title}\n\n正文\n", encoding="utf-8")
    return folder


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patches = [mock.patch.object(library, "SETTINGS", self.root / "settings.json"),
                        mock.patch.object(library, "DEFAULT_LIBRARY", self.root / "lib"),
                        mock.patch.object(webapp, "HISTORY", self.root / "history.json"),
                        mock.patch.object(webapp, "STUDY", self.root / "study.json")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_new_lessons_go_into_the_library_and_reuse_their_folder(self):
        video = self.root / "第3课 气息.mp4"
        video.touch()
        first = library.new_folder(video=video)
        self.assertEqual(first, self.root / "lib" / "第3课 气息")
        make_lesson(first, "气息", video=str(video))
        self.assertEqual(library.find_existing([first], video=video.resolve()), first)
        self.assertEqual(library.new_folder(video=video), self.root / "lib" / "第3课 气息 2")

    def test_rename_moves_folder_title_and_review_history(self):
        out = make_lesson(self.root / "lib" / "old", "旧名字")
        webapp._save_history([str(out)])
        study.grade(webapp.STUDY, study.card_id(out, "为什么？"), True)
        info = webapp.rename_lesson(0, "新名字: 第1课")
        new = Path(info["out"])
        self.assertEqual(new.name, "新名字 第1课")
        self.assertFalse(out.exists())
        self.assertEqual(json.loads((new / "notes.json").read_text(encoding="utf-8"))["title"], "新名字: 第1课")
        self.assertTrue((new / "notes.md").read_text(encoding="utf-8").startswith("# 新名字: 第1课\n"))
        self.assertEqual(webapp._history_paths(), [str(new)])
        self.assertIn(study.card_id(new, "为什么？"), study.load(webapp.STUDY))

    def test_remove_from_list_keeps_files_and_trash_moves_them(self):
        a = make_lesson(self.root / "lib" / "a", "A")
        b = make_lesson(self.root / "lib" / "b", "B")
        webapp._save_history([str(a), str(b)])
        webapp.remove_lesson(0, to_trash=False)
        self.assertTrue(a.exists())
        with mock.patch("v2n.library.trash", return_value=self.root / "Trash" / "b") as trash:
            webapp.remove_lesson(0, to_trash=True)
        trash.assert_called_once_with(b)
        self.assertEqual(webapp._history_paths(), [])

    def test_a_folder_without_notes_is_never_trashed(self):
        with self.assertRaises(ValueError):
            library.delete(self.root)

    def test_cost_estimate_scales_with_length(self):
        hour = webapp.estimate_cost(3600)
        self.assertLess(hour["low"], hour["high"])
        self.assertAlmostEqual(webapp.estimate_cost(5400)["high"], 0.63, places=2)
        self.assertGreater(webapp.estimate_cost(3600, strict=True)["low"], hour["low"])
        self.assertEqual(webapp.estimate_cost(3600, no_llm=True)["high"], 0)


if __name__ == "__main__":
    unittest.main()
