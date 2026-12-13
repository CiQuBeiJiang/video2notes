from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from v2n.usage import UsageTracker


class UsageTrackerTests(unittest.TestCase):
    def test_records_tokens_retries_cache_and_cost_range(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "usage.json"
            tracker = UsageTracker(path, {"video": "lesson.mp4"})
            usage = SimpleNamespace(
                prompt_tokens=1200,
                completion_tokens=300,
                total_tokens=1500,
                prompt_cache_hit_tokens=200,
                prompt_cache_miss_tokens=1000,
            )
            response = SimpleNamespace(
                usage=usage,
                choices=[SimpleNamespace(finish_reason="stop")],
            )
            tracker.record_response("vision", "deepseek-flash", response,
                                    attempt=2, image_inputs=5, context={"section": 3})
            tracker.record_cache("transcription", "transcript.json")
            tracker.finish()

            data = json.loads(path.read_text(encoding="utf-8"))
            run = data["runs"][-1]
            self.assertEqual(run["status"], "completed")
            self.assertEqual(run["totals"]["total_tokens"], 1500)
            self.assertEqual(run["totals"]["retries"], 1)
            self.assertEqual(run["totals"]["image_inputs"], 5)
            self.assertEqual(run["totals"]["local_cache_hits"], 1)
            self.assertGreater(run["totals"]["estimated_cost_cny"]["peak"],
                               run["totals"]["estimated_cost_cny"]["off_peak"])


if __name__ == "__main__":
    unittest.main()
