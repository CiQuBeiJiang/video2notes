import unittest
from unittest import mock

from v2n import organize, prompts


class QuizCountTests(unittest.TestCase):
    def _notes(self):
        return {"sections": [{"title": "a", "start": 0, "end": 60, **{k: [] for k in organize.ITEM_KINDS}}]}

    def _run(self, quiz):
        reply = {"chapters": [{"title": "c", "sections": [1]}],
                 "quiz": [{"q": f"q{i}", "a": "a"} for i in range(8)]}
        with mock.patch("v2n.organize.llm.call_json", return_value=reply) as call:
            notes = self._notes()
            organize.organize(notes, {"role": "老师", "label": "课"}, cl=None, model="m", quiz=quiz)
        return notes, call.call_args[0][2][1]["content"]

    def test_count_goes_into_the_prompt_and_caps_the_list(self):
        notes, prompt = self._run(3)
        self.assertIn("quiz 出 3 题", prompt)
        self.assertEqual(len(notes["quiz"]), 3)

    def test_zero_turns_questions_off(self):
        notes, prompt = self._run(0)
        self.assertIn(prompts.quiz_rule(0), prompt)
        self.assertEqual(notes["quiz"], [])


if __name__ == "__main__":
    unittest.main()
