from __future__ import annotations

import unittest

from v2n.analyze import assign_ids, normalize
from v2n.organize import apply


def _notes():
    secs = [{"title": f"t{i}", "start": i * 60, "end": (i + 1) * 60,
             "points": [{"text": f"p{i}", "ev": [i]}], "mistakes": [], "exercises": [],
             "demos": [{"start": i * 60 + 1, "end": i * 60 + 5, "desc": "d"}] if i == 3 else [],
             "figure": {"time": i * 60 + 2, "caption": f"c{i}"}} for i in range(5)]
    notes = normalize({"title": "x", "sections": secs}, 300)
    assign_ids(notes)
    return notes


class OrganizeTests(unittest.TestCase):
    def test_merge_chapters_homework(self):
        notes = _notes()
        apply(notes, {
            "merge": [{"sections": [3, 4, 5], "title": "合并"}, {"sections": [1, 3]}],  # 2nd invalid
            "chapters": [{"title": "A", "sections": [1, 2]}, {"title": "B", "sections": [3, 4, 5]}],
            "drop": ["s2.p1"],
            "homework": ["找锚固状态"], "practice": ["念一句唱一句"],
        })
        secs = notes["sections"]
        self.assertEqual([s["title"] for s in secs], ["t0", "t1", "合并"])
        self.assertEqual((secs[2]["start"], secs[2]["end"]), (120, 300))
        self.assertEqual([it["text"] for it in secs[2]["points"]], ["p2", "p3", "p4"])
        self.assertEqual(len(secs[2]["demos"]), 1)
        self.assertEqual(secs[1]["points"], [])  # dropped before merging
        self.assertEqual(secs[2]["points"][0]["id"], "s3.p1")  # ids reassigned after merge
        self.assertEqual(notes["chapters"], [{"title": "A", "sections": [0, 1]},
                                             {"title": "B", "sections": [2]}])
        self.assertEqual(notes["homework"][0]["text"], "找锚固状态")
        self.assertEqual(notes["practice"][0]["id"], "practice.1")

    def test_forgotten_section_is_kept(self):
        notes = _notes()
        apply(notes, {"chapters": [{"title": "A", "sections": [1, 2, 3]}]})
        self.assertEqual(notes["chapters"][0]["sections"], [0, 1, 2, 3, 4])


if __name__ == "__main__":
    unittest.main()
