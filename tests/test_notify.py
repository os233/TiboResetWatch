import json
import subprocess
import unittest
from unittest.mock import patch

import notify

POST = {
    "id": "2136547424890200433", "category": "planned",
    "at": "2026-12-25T19:39:35+00:00",
    "url": "https://x.com/thsottiaux/status/2136547424890200433",
    "text": "Reset lands before 1pm PST today.", "deadline": "2026-12-25T21:00:00+00:00"
}
POST2 = dict(POST, id="2136547424890200434",
             url="https://x.com/thsottiaux/status/2136547424890200434")


def issue(title="", body="", login="github-actions[bot]", **extra):
    return dict(title=title, body=body, user={"login": login}, **extra)


class NotifyTests(unittest.TestCase):
    def setUp(self):
        for name, kwargs in [
            ("notify.Path.read_text", {"return_value": json.dumps([POST])}),
            ("notify.subprocess.check_output", {"return_value": "[[]]"}),
            ("notify.subprocess.run", {}),
        ]:
            patcher = patch(name, **kwargs)
            setattr(self, name.rsplit(".", 1)[-1], patcher.start())
            self.addCleanup(patcher.stop)
        env = patch.dict("os.environ", {"GITHUB_REPOSITORY": "example/fixture"})
        env.start()
        self.addCleanup(env.stop)

    def test_new_notice(self):
        notify.main()
        self.assertEqual(self.run.call_count, 1)
        body = self.run.call_args.kwargs["input"]
        self.assertIn("2026-12-26 05:00", body)
        self.assertIn("https://codex-reset.com/", body)
        self.assertTrue(self.run.call_args.kwargs["check"])
        self.assertIn(f"<!-- tibo-post-id: {POST['id']} -->", body)

    def test_retry_after_pagination(self):
        self.check_output.return_value = json.dumps([
            [issue(title=f"Tibo other [{i}]") for i in range(100)],
            [issue(title=f"Tibo planned [{POST['id']}]")],
        ])
        notify.main()
        self.run.assert_not_called()
        self.assertEqual(self.check_output.call_args.args[0], [
            "gh", "api", "--paginate", "--slurp",
            "repos/example/fixture/issues?state=all&per_page=100"])

    def test_id_dedup_even_if_category_changed(self):
        self.check_output.return_value = json.dumps([[issue(title=f"Tibo completed [{POST['id']}]")]])
        notify.main()
        self.run.assert_not_called()

    def test_marker_survives_title_edit(self):
        self.check_output.return_value = json.dumps([[issue(
            title="edited", body=f"other\n<!-- tibo-post-id: {POST['id']} -->")]])
        notify.main()
        self.run.assert_not_called()

    def test_legacy_body_survives_title_edit(self):
        self.check_output.return_value = json.dumps([[issue(
            title="edited", body=f"[X \u539f\u5e16]({POST['url']})")]])
        notify.main()
        self.run.assert_not_called()

    def test_crlf_body_after_title_edit(self):
        for body in (
            f"edited\r\n<!-- tibo-post-id: {POST['id']} -->\r\nmore",
            f"edited\r\n[X \u539f\u5e16]({POST['url']})\r\nmore",
        ):
            with self.subTest(body=body):
                self.check_output.return_value = json.dumps([[issue(title="edited", body=body)]])
                notify.main()
                self.run.assert_not_called()

    def test_other_author_and_pr_do_not_suppress_notice(self):
        self.check_output.return_value = json.dumps([[
            issue(title=f"Tibo planned [{POST['id']}]", login="person"),
            issue(title=f"Tibo planned [{POST['id']}]", pull_request={}),
        ]])
        notify.main()
        self.run.assert_called_once()

    def test_duplicate_alerts_same_round(self):
        self.read_text.return_value = json.dumps([POST, POST])
        notify.main()
        self.run.assert_called_once()

    def test_partial_failure_then_retry(self):
        self.read_text.return_value = json.dumps([POST, POST2])
        error = subprocess.CalledProcessError(1, "gh")
        self.run.side_effect = [None, error]
        with self.assertRaises(subprocess.CalledProcessError):
            notify.main()
        self.assertEqual(self.run.call_count, 2)
        # First issue persisted remotely, second failed. State was not pushed.
        self.run.reset_mock(side_effect=True)
        self.check_output.return_value = json.dumps([[issue(
            body=f"<!-- tibo-post-id: {POST['id']} -->")]])
        notify.main()
        self.run.assert_called_once()
        self.assertIn(POST2["id"], self.run.call_args.kwargs["input"])

    def test_list_failure_does_not_send(self):
        self.check_output.side_effect = subprocess.CalledProcessError(1, "gh")
        with self.assertRaises(subprocess.CalledProcessError):
            notify.main()
        self.run.assert_not_called()

    def test_no_alert_no_api_calls(self):
        self.read_text.return_value = "[]"
        notify.main()
        self.check_output.assert_not_called()
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
