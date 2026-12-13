from __future__ import annotations

import unittest
from types import SimpleNamespace

from v2n.llm import call


class _Completions:
    def __init__(self):
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        content = '{"sections": [}' if self.calls == 1 else '{"sections": []}'
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class AnalyzeTests(unittest.TestCase):
    def test_invalid_json_is_retried(self):
        completions = _Completions()
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        result = call(client, "test-model", [{"role": "user", "content": "test prompt"}])
        self.assertEqual(result, {"sections": []})
        self.assertEqual(completions.calls, 2)


if __name__ == "__main__":
    unittest.main()
