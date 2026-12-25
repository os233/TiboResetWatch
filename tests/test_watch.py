import unittest
from datetime import datetime, timezone
from watch import classify, deadline, parse, reconcile

NOW = datetime(2026, 12, 25, 20, tzinfo=timezone.utc)
PID = "2136547424890200433"
POST = {"id": PID, "url": f"https://x.com/thsottiaux/status/{PID}",
        "text": "Reset lands before 1pm PST today. Hope you have a fabulous day.",
        "at": "2026-12-25T19:39:35Z", "kind": "signal"}
FEED = {"stale": False, "fetched_at": "2026-12-25T19:45:00Z",
        "profile": {"handle": "thsottiaux"}, "tweets": [POST]}


class WatchTests(unittest.TestCase):
    def test_planned_and_deadline(self):
        posts, _ = parse(FEED, NOW)
        self.assertEqual(posts[0]["category"], "planned")
        self.assertEqual(posts[0]["deadline"], "2026-12-25T21:00:00+00:00")

    def test_tomorrow_pacific(self):
        self.assertEqual(deadline("Reset landing tomorrow by 4pm PST.", "2026-12-19T05:41:43Z"),
                         "2026-12-20T00:00:00+00:00")

    def test_no_guessed_time(self):
        self.assertIsNone(deadline("Reset tomorrow by EOD", POST["at"]))

    def test_unrelated_and_joke(self):
        for text in ("Merry Christmas", "generating one for my reset button right now",
                     "Will we get a reset?", "No reset today", "This will destroy your usage"):
            self.assertIsNone(classify(text))

    def test_completion(self):
        self.assertEqual(classify("Back to 100%. What will you do this weekend?", "candidate"), "completed")
        self.assertEqual(classify("Reset is done"), "completed")

    def test_banked(self):
        self.assertEqual(classify("Banked reset is online"), "banked")
        self.assertEqual(classify("We will be adding one banked reset for everyone"), "banked")

    def test_stale_and_mismatch(self):
        for d in (dict(FEED, stale=True), dict(FEED, fetched_at="2026-12-25T14:00:00Z"),
                  dict(FEED, profile={"handle": "imposter"})):
            with self.assertRaises(ValueError):
                parse(d, NOW)

    def test_wrong_link(self):
        posts, _ = parse(dict(FEED, tweets=[dict(POST, url="https://x.com/other/status/" + PID)]), NOW)
        self.assertEqual(posts, [])

    def test_bootstrap_dedupe_and_restart(self):
        posts, _ = parse(FEED, NOW)
        state, alerts = reconcile({}, posts)
        self.assertEqual(alerts, [])
        self.assertEqual(reconcile(state, posts), (state, []))
        next_post = dict(posts[0], id="2136547424890200434", at="2026-12-25T19:50:00+00:00")
        state2, alerts = reconcile(state, [next_post, *posts])
        self.assertEqual(alerts, [next_post])
        self.assertEqual(reconcile(state2, [next_post, *posts])[1], [])

    def test_recent_out_of_order_post_notified(self):
        posts, _ = parse(FEED, NOW)
        state, _ = reconcile({}, posts)
        late = dict(posts[0], id="2136547424890200434", at="2026-12-25T19:00:00+00:00")
        self.assertEqual(reconcile(state, [late, *posts])[1], [late])

    def test_old_backfill_not_notified(self):
        posts, _ = parse(FEED, NOW)
        state, _ = reconcile({}, posts)
        old = dict(posts[0], id="2136547424890200434", at="2026-12-19T19:50:00+00:00")
        self.assertEqual(reconcile(state, [old, *posts])[1], [])


if __name__ == "__main__":
    unittest.main()
