import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from watch import classify, deadline, parse, reconcile

NOW = datetime(2026, 12, 25, 20, tzinfo=timezone.utc)
PID = "2136547424890200433"
POST = {"id": PID, "url": f"https://x.com/thsottiaux/status/{PID}",
        "text": "Reset lands before 1pm PST today. Hope you have a fabulous day.",
        "at": "2026-12-25T19:39:35Z", "kind": "signal"}
FEED = {"stale": False, "fetched_at": "2026-12-25T19:45:00Z",
        "profile": {"handle": "thsottiaux"}, "tweets": [POST]}


ANNOUNCEMENT = ("In the interest of full transparency, at the time of announcing the last reset "
                "of the year, I had already scheduled another one. See you tomorrow.")
MIXED = ("Plus reset got a bit stuck, but done now. Tomorrow there is another one "
         "to celebrate the holidays. Lands by 4pm PST. https://t.co/kNRVie2zPr")


class WatchTests(unittest.TestCase):
    def test_reset_shorthand(self):
        for text in ("Tomorrow = Reset", "TOMORROW=reset!", "Tomorrow  =\n Reset."):
            self.assertEqual(classify(text), "planned")

    def test_follow_up_variants(self):
        self.assertEqual(classify("The last reset, we have scheduled another one. See you tomorrow!"), "planned")
        self.assertEqual(classify("Reset finished earlier. Tomorrow there is another one. Lands by 4pm PST."), "planned")

    def test_follow_up_requires_forward_reset_context(self):
        for text in ("Tomorrow = Reset?", "Tomorrow = no reset", "Not tomorrow = reset",
                     "Tomorrow = reset password", "Yesterday = Reset", "See you tomorrow.",
                     "I had already scheduled another one. See you tomorrow.",
                     ANNOUNCEMENT.replace("reset", "meeting"),
                     ANNOUNCEMENT.replace("already", "not"),
                     ANNOUNCEMENT.replace(" See you tomorrow.", ""),
                     ANNOUNCEMENT.replace("tomorrow.", "tomorrow?"),
                     MIXED.replace("reset", "password reset"), MIXED.replace("reset", "update"),
                     MIXED.replace("Tomorrow", "Yesterday")):
            with self.subTest(text=text):
                self.assertIsNone(classify(text))

    def test_long_post_quotes_plan_without_unrelated_time(self):
        text = "Meeting today at 3pm PST. " + "Long intro. " * 100 + ANNOUNCEMENT
        posts, _ = parse(dict(FEED, tweets=[dict(POST, text=text)]), NOW)
        self.assertEqual(posts[0]["category"], "planned")
        self.assertTrue(posts[0]["text"].endswith("scheduled another one. See you tomorrow."))
        self.assertNotIn("Long intro", posts[0]["text"])
        self.assertIsNone(posts[0]["deadline"])

    def test_historical_plans_visible_but_only_fresh_id_alerts_once(self):
        examples = [("2138509638547222619", "2026-12-31T05:36:44Z", "Tomorrow = Reset"),
                    ("2138488687654748540", "2026-12-31T04:13:28Z", ANNOUNCEMENT),
                    ("2136995950824673692", "2026-12-27T01:21:52Z", MIXED)]
        tweets = [dict(POST, id=pid, at=at, text=text, url=f"https://x.com/thsottiaux/status/{pid}")
                  for pid, at, text in examples]
        now = datetime(2026, 12, 31, 6, tzinfo=timezone.utc)
        posts, _ = parse(dict(FEED, fetched_at=now.isoformat(), tweets=tweets), now)
        self.assertEqual([p["category"] for p in posts], ["planned"] * 3)
        self.assertEqual([p["deadline"] for p in posts], [None, None, "2026-12-28T00:00:00+00:00"])
        snapshot = Path(__file__).resolve().parents[1] / "data" / "state.json"
        seen = json.loads(snapshot.read_text(encoding="utf-8"))["seen"]
        state, alerts = reconcile({"initialized": True, "seen": seen}, posts)
        self.assertEqual(alerts, [])
        self.assertEqual(state["posts"], posts)
        fresh = dict(posts[0], id="9999999999999999999", at=now.isoformat())
        state, alerts = reconcile(state, [fresh, *posts])
        self.assertEqual(alerts, [fresh])
        self.assertEqual(reconcile(state, [fresh, *posts])[1], [])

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
