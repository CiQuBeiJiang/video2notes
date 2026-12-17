import unittest

from v2n import evidence
from v2n.analyze import ITEM_KINDS
from v2n.render import _flag_text


class EvidenceAfterFixTests(unittest.TestCase):
    def test_a_fixed_misheard_word_is_not_flagged_as_unsupported(self):
        segs = [{"id": 1, "start": 5, "end": 8, "text": "它是输出没式这样 所以机器的输出是没式"}]
        notes = {"sections": [{"title": "t", "start": 0, "end": 60,
                               **{k: [] for k in ITEM_KINDS},
                               "points": [{"id": "s1.p1", "text": "机器输出没事", "ev": [1],
                                           "flags": [{"type": "review_misheard", "note": "n",
                                                      "fixed_from": "机器输出没式"}]}]}]}
        evidence.check(notes, segs)
        kinds = [f["type"] for f in notes["sections"][0]["points"][0]["flags"]]
        self.assertNotIn("weak_evidence", kinds)

    def test_english_notes_get_english_correction_text(self):
        text = _flag_text({"note": "misheard", "fixed_from": "old"}, english=True)
        self.assertIn("originally: old", text)
        self.assertNotIn("原来", text)


if __name__ == "__main__":
    unittest.main()
