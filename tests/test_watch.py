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


NEW_YEAR = ("Happy new year to everyone in Europe and Asia. And soon to the rest of the world. "
            "Here is to an amazing 2027 ahead of us. Enjoy a full usage reset to start the year "
            "in style. https://t.co/U3VdjwTKr7")


class WatchTests(unittest.TestCase):
    def test_usage_reset_announcement(self):
        for text in (NEW_YEAR, "Enjoy your full Codex usage reset!", "Enjoy a usage reset now."):
            self.assertEqual(classify(text), "completed")
        for text in ("Enjoy a full usage reset?", "Don't enjoy a full usage reset.",
                     "You will not enjoy a full usage reset.", "If only I could enjoy a full usage reset.",
                     "Enjoy a full factory reset.", "Enjoy a full usage reset next week.",
                     "Tomorrow. Enjoy a full usage reset!", "Enjoy a full usage reset simulator.",
                     "Not until Friday. Enjoy a full usage reset!"):
            with self.subTest(text=text):
                self.assertIsNone(classify(text))
        self.assertEqual(classify("You will enjoy a full usage reset tomorrow."), "planned")

    def test_new_year_seen_snapshot_backfills_without_alert(self):
        pid = "2138805081932001443"
        now = datetime(2027, 1, 1, 2, tzinfo=timezone.utc)
        tweet = dict(POST, id=pid, url=f"https://x.com/thsottiaux/status/{pid}",
                     at="2027-01-01T01:10:43Z", text=NEW_YEAR)
        posts, _ = parse(dict(FEED, fetched_at=now.isoformat(), tweets=[tweet]), now)
        persisted = json.loads((Path(__file__).resolve().parents[1] / "data" / "state.json").read_text(encoding="utf-8"))
        self.assertIn(pid, persisted["seen"])
        older, _ = parse(FEED, NOW)
        previous = {"initialized": True, "seen": [pid, POST["id"]], "posts": older}
        state, alerts = reconcile(previous, posts)
        self.assertEqual(state["posts"][0]["id"], pid)
        self.assertEqual(state["posts"][0]["category"], "completed")
        self.assertEqual(alerts, [])
        fresh = dict(posts[0], id="9999999999999999999", at=now.isoformat())
        state, alerts = reconcile(state, [fresh, *posts])
        self.assertEqual(alerts, [fresh])
        self.assertEqual(reconcile(state, [fresh, *posts])[1], [])
        # The retained snapshot is bounded to 50 posts; a known older ID does
        # not become an alert just because it has aged out of those posts.
        newer = [dict(fresh, id=str(9900000000000000000 + i),
                      at=f"2027-01-02T03:{i:02d}:00+00:00") for i in range(51)]
        state, _ = reconcile(state, newer)
        self.assertEqual(len(state["posts"]), 50)
        self.assertNotIn(pid, {p["id"] for p in state["posts"]})
        self.assertIn(pid, state["seen"])
        self.assertEqual(reconcile(state, posts)[1], [])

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

    def test_changed_requires_affirmative_statement(self):
        self.assertEqual(classify("Your usage reset is delayed."), "changed")
        for text in ("Your usage reset is not delayed.", "Reset isn't cancelled."):
            self.assertIsNone(classify(text))

    def test_single_questions_and_unrelated_resets(self):
        for text in ("Is the reset delayed?", "Is the reset complete?",
                     "Is the reset complete? https://t.co/abc",
                     "We have reset the password", "I have reset my phone.",
                     "Device reset is complete.", "Factory reset done."):
            with self.subTest(text=text):
                self.assertIsNone(classify(text))
        self.assertEqual(classify("The reset is complete. What will you do with it?"), "completed")
        self.assertEqual(classify("We have reset Codex usage."), "completed")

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
