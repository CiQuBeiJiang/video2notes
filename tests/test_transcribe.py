import unittest

from v2n import transcribe


class TranscribeTests(unittest.TestCase):
    def test_confident_line_in_a_quiet_window_is_not_suspect(self):
        lines = transcribe.mark_suspects([
            {"text": "for relaxation,", "conf": .98, "no_speech": .64},
            {"text": "啊啊", "conf": .6, "no_speech": .9}])
        self.assertEqual([bool(s["suspect"]) for s in lines], [False, True])

    def test_english_lines_are_not_cut_every_40_letters(self):
        text = "now that we have discussed how you use breath for relaxation"
        words = [{"start": i, "end": i + 1, "word": " " + w, "probability": 1} for i, w in enumerate(text.split())]
        self.assertEqual(len(transcribe._split_sentences([{"text": text, "words": words}])), 1)


if __name__ == "__main__":
    unittest.main()
