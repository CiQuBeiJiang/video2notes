import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from v2n import prompts, singing


def _tone(pitch):
    """A voice-like buzz following a pitch curve given in Hz per sample."""
    phase = 2 * np.pi * np.cumsum(pitch) / singing.RATE
    return sum(np.sin(k * phase) / k for k in range(1, 6)) * .1


class SingingTests(unittest.TestCase):
    def test_held_notes_are_singing_and_gliding_speech_is_not(self):
        t = np.arange(8 * singing.RATE) / singing.RATE
        speech = _tone(180 + 50 * np.sin(2 * np.pi * 2.1 * t))        # pitch never settles
        sung = _tone(np.repeat([220, 262, 294, 262, 330, 294, 262, 220], singing.RATE)
                     * 2 ** (.25 * np.sin(2 * np.pi * 5.5 * t) / 12))  # notes with vibrato
        audio = np.concatenate([speech, sung, speech])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(singing.RATE)
                w.writeframes((audio * 32767).astype("<i2").tobytes())
            regions = singing.detect(path)
        self.assertEqual(len(regions), 1)
        self.assertLess(abs(regions[0]["start"] - 8), 2.5)
        self.assertLess(abs(regions[0]["end"] - 16), 2.5)

    def test_tagging_and_demo_alignment(self):
        regions = [{"start": 10, "end": 20}]
        segs = [{"id": 0, "start": 8, "end": 10.5, "text": "听我唱"}, {"id": 1, "start": 11, "end": 15, "text": "甜蜜蜜"}]
        self.assertEqual(singing.tag(segs, regions), 1)
        self.assertTrue(prompts.line(segs[1]).startswith("♪#1"))
        notes = {"sections": [{"demos": [{"start": 12, "end": 18}, {"start": 30, "end": 35}, {"start": 5, "end": 25}]}]}
        self.assertEqual(singing.fit_demos(notes, regions), 1)
        self.assertEqual(notes["sections"][0]["demos"],
                         [{"start": 9.6, "end": 20.4}, {"start": 30, "end": 35}, {"start": 5, "end": 25}])


if __name__ == "__main__":
    unittest.main()
