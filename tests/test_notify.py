import json
import unittest
from unittest.mock import patch
import notify

POST = {
    "id": "2136547424890200433", "category": "planned",
    "at": "2026-12-25T19:39:35+00:00",
    "url": "https://x.com/thsottiaux/status/2136547424890200433",
    "text": "Reset lands before 1pm PST today.", "deadline": "2026-12-25T21:00:00+00:00"
}


class NotifyTests(unittest.TestCase):
    @patch.dict("os.environ", {"GITHUB_REPOSITORY": "example/fixture"})
    @patch("notify.Path.read_text", return_value=json.dumps([POST]))
    @patch("notify.subprocess.check_output", return_value='[]')
    @patch("notify.subprocess.run")
    def test_new_notice(self, run, *_):
        notify.main()
        self.assertEqual(run.call_count, 1)
        self.assertIn("2026-12-26 05:00", run.call_args.kwargs["input"])
        self.assertIn("https://codex-reset.com/", run.call_args.kwargs["input"])
        self.assertTrue(run.call_args.kwargs["check"])

    @patch.dict("os.environ", {"GITHUB_REPOSITORY": "example/fixture"})
    @patch("notify.Path.read_text", return_value=json.dumps([POST]))
    @patch("notify.subprocess.check_output", return_value=json.dumps([{"title": f"Tibo · 重置预告 [{POST['id']}]"}]))
    @patch("notify.subprocess.run")
    def test_retry_does_not_duplicate(self, run, *_):
        notify.main()
        run.assert_not_called()

    @patch.dict("os.environ", {"GITHUB_REPOSITORY": "example/fixture"})
    @patch("notify.Path.read_text", return_value=json.dumps([POST]))
    @patch("notify.subprocess.check_output", return_value=json.dumps([{"title": f"Tibo · 完成公告 [{POST['id']}]"}]))
    @patch("notify.subprocess.run")
    def test_id_dedup_even_if_category_changed(self, run, *_):
        notify.main()
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
