import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from v2n import study, webapp


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.out = self.root / "a_notes"
        (self.out / "cache").mkdir(parents=True)
        self.notes = {"title": "气息", "quiz": [{"q": "吸气到哪？", "a": "肺\t<b>"}, {"q": "Q2", "a": "A2"}],
                      "sections": [{"title": "换气", "start": 5, "points": [{"text": "按歌词断句换气", "at": 9}],
                                    "mistakes": [], "exercises": []}]}
        (self.out / "notes.json").write_text(json.dumps(self.notes), encoding="utf-8")
        (self.out / "cache" / "transcript.json").write_text(
            json.dumps([{"start": 7, "end": 8, "text": "这里要换气"}]), encoding="utf-8")
        self.lessons = [(self.out, self.notes)]
        self.store = self.root / "study.json"

    def test_intervals_grow_and_forgetting_resets(self):
        cid, day = study.card_id(self.out, "吸气到哪？"), date(2026, 1, 1)
        self.assertEqual(study.grade(self.store, cid, True, day)["due"], "2026-01-02")
        self.assertEqual(study.grade(self.store, cid, True, day)["due"], "2026-01-04")
        states = {c["id"]: c["state"] for c in study.cards(self.lessons, study.load(self.store), day)}
        self.assertEqual(states[cid], "later")
        study.grade(self.store, cid, False, day)
        first = study.cards(self.lessons, study.load(self.store), day)[0]
        self.assertEqual((first["id"], first["state"], first["wrong"]), (cid, "wrong", 1))
        self.assertEqual(study.grade(self.store, cid, True, day)["due"], "2026-01-02")

    def test_anki_text_escapes_fields(self):
        rows = study.anki_text(study.cards(self.lessons, {})).splitlines()
        self.assertEqual(rows[0], "#separator:tab")
        self.assertEqual(rows[4].split("\t"), ["吸气到哪？", "肺 &lt;b&gt;", "课刻::气息"])

    def test_search_notes_and_transcript(self):
        found = study.search(self.lessons, "换气")[0]
        self.assertEqual([(h["kind"], h["at"]) for h in found["hits"]], [("小节", 5.0), ("要点", 9.0)])
        self.assertEqual((found["spoken"][0]["at"], found["spoken_total"]), (7.0, 1))
        self.assertEqual(study.search(self.lessons, "换气 歌词")[0]["hits"][0]["kind"], "要点")
        self.assertEqual(study.search(self.lessons, "共鸣"), [])

    def test_missing_folder_does_not_shift_indexes(self):
        history = self.root / "history.json"
        history.write_text(json.dumps([str(self.root / "gone"), str(self.out)]), encoding="utf-8")
        with mock.patch.object(webapp, "HISTORY", history), mock.patch.object(webapp, "STUDY", self.store):
            self.assertEqual(webapp.lesson_detail(0)["title"], "气息")
            self.assertEqual(webapp.study_overview()["new"], 2)


if __name__ == "__main__":
    unittest.main()
