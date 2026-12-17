import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from v2n import url_source


class FakeLoader:
    calls = 0
    fail_with: list = []

    def __init__(self, options):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download):
        FakeLoader.calls += 1
        if FakeLoader.fail_with:
            raise FakeLoader.fail_with.pop(0)
        out = Path(self.options["outtmpl"].replace("%(ext)s", "mp4"))
        out.write_bytes(b"video")
        return {"ext": "mp4"}

    def prepare_filename(self, data):
        return self.options["outtmpl"].replace("%(ext)s", "mp4")


class DownloadRetryTests(unittest.TestCase):
    def _download(self, errors):
        FakeLoader.calls, FakeLoader.fail_with = 0, list(errors)
        fake = types.SimpleNamespace(YoutubeDL=FakeLoader)
        with TemporaryDirectory() as d, mock.patch.dict(sys.modules, {"yt_dlp": fake}), \
                mock.patch.object(url_source, "IMPORTS", Path(d)), mock.patch("time.sleep"):
            return url_source._download_video("https://example.com/v", "lesson", prefer_subtitles=False)

    def test_a_temporary_403_is_retried(self):
        video, _, _ = self._download([RuntimeError("HTTP Error 403: Forbidden")])
        self.assertEqual(FakeLoader.calls, 2)
        self.assertEqual(video.name, "lesson.mp4")

    def test_a_login_wall_is_not_retried(self):
        with self.assertRaisesRegex(ValueError, "登录"):
            self._download([RuntimeError("Sign in to confirm your age")])
        self.assertEqual(FakeLoader.calls, 1)

    def test_a_video_id_with_503_in_it_is_not_a_server_error(self):
        with self.assertRaisesRegex(ValueError, "登录"):
            self._download([RuntimeError("ERROR: [BiliBili] BV1xx503yy: login required")])
        self.assertEqual(FakeLoader.calls, 1)

    def test_gives_up_after_three_tries(self):
        with self.assertRaisesRegex(ValueError, "拒绝下载"):
            self._download([RuntimeError("HTTP Error 403")] * 3)
        self.assertEqual(FakeLoader.calls, 3)


if __name__ == "__main__":
    unittest.main()
