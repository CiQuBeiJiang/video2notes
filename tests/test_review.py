import unittest

from v2n import review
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



class FixTests(unittest.TestCase):
    def _notes(self):
        return {"sections": [{"title": "t", "start": 0, "end": 9,
                              **{k: [] for k in review.ITEM_KINDS},
                              "points": [{"id": "s1.p1", "text": "大O表示下界，Ω表示上界。", "ev": [], "flags": []},
                                         {"id": "s1.p2", "text": "训练误差约 0.48K，w 约 0.97，b 约 0.1K。", "ev": [], "flags": []}]}],
                "quiz": [{"id": "quiz.1", "q": "q", "a": "礼拜五", "flags": []}]}

    def test_a_whole_corrected_item_replaces_the_wrong_one(self):
        notes, report = self._notes(), {"issues": [], "added": 0}
        review.apply(notes, {"issues": [{"id": "s1.p1", "type": "distorted", "note": "说反了",
                                         "suggest": "大O表示上界，Ω表示下界。"}]}, [], report)
        item = notes["sections"][0]["points"][0]
        self.assertEqual(item["text"], "大O表示上界，Ω表示下界。")
        self.assertEqual(item["flags"][0]["fixed_from"], "大O表示下界，Ω表示上界。")
        self.assertEqual(report["fixed"], 1)

    def test_fragments_instructions_and_quiz_answers_are_only_suggested(self):
        notes, report = self._notes(), {"issues": [], "added": 0}
        review.apply(notes, {"issues": [
            {"id": "s1.p2", "type": "distorted", "note": "n", "suggest": "约 500 人次。"},
            {"id": "s1.p1", "type": "misheard", "note": "n", "suggest": "把“下界”改为“上界”。"},
            {"id": "quiz.1", "type": "contradiction", "note": "n", "suggest": "礼拜一"}]}, [], report)
        self.assertEqual(notes["sections"][0]["points"][1]["text"], "训练误差约 0.48K，w 约 0.97，b 约 0.1K。")
        self.assertEqual(notes["sections"][0]["points"][0]["text"], "大O表示下界，Ω表示上界。")
        self.assertEqual(notes["quiz"][0]["a"], "礼拜五")
        self.assertNotIn("fixed", report)

    def test_what_the_teacher_really_said_is_kept_with_a_suggestion(self):
        notes, report = self._notes(), {"issues": [], "added": 0}
        review.apply(notes, {"issues": [{"id": "s1.p1", "type": "contradiction", "note": "说反了",
                                         "suggest": "大O表示上界，Ω表示下界。"}]}, [], report)
        item = notes["sections"][0]["points"][0]
        self.assertEqual(item["text"], "大O表示下界，Ω表示上界。")
        self.assertEqual(item["flags"][0]["suggest"], "大O表示上界，Ω表示下界。")

    def test_a_sentence_that_starts_with_ba_is_not_an_instruction(self):
        self.assertTrue(review.fixable("misheard", "把天数增加到28天后，在2021年资料上为0.33K。",
                                       "把天数增加到28天后，在训练资料上为0.33K。"))


class SaferFixTests(unittest.TestCase):
    def test_an_invented_number_is_not_written_into_the_notes(self):
        self.assertFalse(review.fixable("distorted", "吸气时肩膀不要耸起来。",
                                        "吸气时肩膀不要耸起来，每天练习 30 分钟。"))
        self.assertTrue(review.fixable("distorted", "吸气时肩膀不要耸起来，练 3 分钟。",
                                       "吸气时肩膀要放松，练 3 分钟。"))
        self.assertTrue(review.fixable("misheard", "误差约 0.33K。", "训练资料上误差约 0.33K。"))

    def test_a_rewrite_that_shares_little_with_the_item_is_only_suggested(self):
        self.assertFalse(review.fixable("distorted", "大O表示下界，Ω表示上界。",
                                        "老师接着讨论了word RAM模型和常数时间操作的具体定义。"))

    def test_english_instructions_are_not_sentences(self):
        self.assertFalse(review.fixable("misheard", "Breathe from the chest.",
                                        "Should be: breathe from the diaphragm."))

    def test_a_second_fix_keeps_the_first_wording(self):
        notes = FixTests()._notes()
        report = {"issues": [], "added": 0}
        apply(notes, {"issues": [
            {"id": "s1.p1", "type": "distorted", "note": "n", "suggest": "大O表示上界，Ω表示上界。"},
            {"id": "s1.p1", "type": "misheard", "note": "n", "suggest": "大O表示上界，Ω表示下界。"}]}, [], report)
        item = notes["sections"][0]["points"][0]
        self.assertEqual(item["text"], "大O表示上界，Ω表示下界。")
        self.assertEqual([f["fixed_from"] for f in item["flags"]], ["大O表示下界，Ω表示上界。"] * 2)

    def test_summary_and_quiz_follow_a_correction(self):
        notes = FixTests()._notes()
        notes["summary_points"] = ["大O表示下界。", "无关的一条"]
        report = {"issues": [], "added": 0, "fixes": [{"id": "s1.p1", "old": "大O表示下界", "new": "大O表示上界"}]}
        reply = {"updates": [{"id": "summary.1", "text": "大O表示上界。"},
                             {"id": "quiz.1", "text": "上界"}, {"id": "nope", "text": "x"}]}
        from unittest import mock
        with mock.patch("v2n.review.llm.call_json", return_value=reply):
            changed = review.propagate(notes, report, cl=None, model="m")
        self.assertEqual(changed, 2)
        self.assertEqual(notes["summary_points"], ["大O表示上界。", "无关的一条"])
        self.assertEqual(notes["quiz"][0]["a"], "上界")
        self.assertEqual(notes["quiz"][0]["flags"][0]["fixed_from"], "礼拜五")

    def test_nothing_to_propagate_makes_no_call(self):
        from unittest import mock
        with mock.patch("v2n.review.llm.call_json") as call:
            self.assertEqual(review.propagate(FixTests()._notes(), {"issues": []}, cl=None, model="m"), 0)
        call.assert_not_called()

if __name__ == "__main__":
    unittest.main()
