from __future__ import annotations

import unittest

from v2n.evidence import check, cross_language


def notes(item: dict, *, start: float = 0, end: float = 30) -> dict:
    return {"sections": [{
        "start": start,
        "end": end,
        "points": [item],
        "mistakes": [],
        "exercises": [],
    }]}


class EvidenceTests(unittest.TestCase):
    def test_chinese_note_with_english_source_skips_lexical_overlap(self):
        item = {"text": "吸气时腹部和肋骨向外展开。", "ev": [0], "flags": []}
        segs = [{"id": 0, "start": 5, "end": 9,
                 "text": "When you inhale, your stomach and ribs move out.", "suspect": ""}]

        stats = check(notes(item), segs)

        self.assertTrue(cross_language(item["text"], item["quote"]))
        self.assertEqual(stats["cross_language_skipped"], 1)
        self.assertEqual(stats["weak_evidence"], 0)
        self.assertNotIn("weak_evidence", {flag["type"] for flag in item["flags"]})

    def test_cross_language_evidence_outside_section_is_still_flagged(self):
        item = {"text": "吸气时腹部和肋骨向外展开。", "ev": [0], "flags": []}
        segs = [{"id": 0, "start": 120, "end": 124,
                 "text": "When you inhale, your stomach and ribs move out.", "suspect": ""}]

        stats = check(notes(item, start=0, end=30), segs)

        self.assertEqual(stats["cross_language_skipped"], 1)
        self.assertEqual(stats["weak_evidence"], 1)
        self.assertIn("weak_evidence", {flag["type"] for flag in item["flags"]})

    def test_same_language_mismatch_keeps_lexical_check(self):
        item = {"text": "吸气时腹部和肋骨向外展开。", "ev": [0], "flags": []}
        segs = [{"id": 0, "start": 5, "end": 9,
                 "text": "今天讲的是如何放松肩颈。", "suspect": ""}]

        stats = check(notes(item), segs)

        self.assertEqual(stats["cross_language_skipped"], 0)
        self.assertEqual(stats["weak_evidence"], 1)


if __name__ == "__main__":
    unittest.main()
