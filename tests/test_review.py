import unittest

from v2n.review import already_noted, apply, section_parts


def _notes():
    return {"sections": [
        {"title": "a", "start": 0, "end": 50, "mistakes": [], "exercises": [],
         "points": [{"id": "s1.p1", "text": "憋气会让胸膛发紧、脖子紧张，影响发声", "ev": [1], "flags": []}]},
        {"title": "b", "start": 50, "end": 90, "points": [], "mistakes": [], "exercises": []}]}


class ReviewTests(unittest.TestCase):
    def test_section_before_first_word_is_still_reviewed(self):
        parts = [[{"start": 4.2, "end": 40}], [{"start": 60, "end": 90}]]
        self.assertEqual(section_parts(_notes(), parts), [0, 0])  # 50 s falls in the pause

    def test_missing_point_already_in_notes_is_not_added(self):
        notes, segs = _notes(), [{"id": 1}, {"id": 2}]
        report = {"issues": [], "added": 0}
        apply(notes, {"missing": [
            {"section": 2, "kind": "points", "text": "憋气会让胸膛发紧，影响发声", "ev": [2]},
            {"section": 2, "kind": "points", "text": "换气可以听原唱怎么换", "ev": [2]},
            {"section": 2, "kind": "points", "text": "只是补充细节", "ev": [2], "new": ""}]}, segs, report)
        self.assertEqual([p["text"] for p in notes["sections"][1]["points"]], ["换气可以听原唱怎么换"])
        self.assertEqual((report["added"], report["duplicates"]), (1, 2))

    def test_english_compares_words_not_letters(self):
        notes = _notes()
        notes["sections"][0]["points"][0]["text"] = "Least squares minimizes the squared vertical residuals"
        self.assertFalse(already_noted("The next video covers correlation", [], notes))
        self.assertTrue(already_noted("It minimizes squared vertical residuals", [], notes))


if __name__ == "__main__":
    unittest.main()
