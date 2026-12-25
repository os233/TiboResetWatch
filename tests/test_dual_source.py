import unittest
from datetime import datetime, timezone
from watch import BEACON, FEED, parse_beacon, parse, read_sources, reconcile
from test_watch import FEED as OLD_FEED, POST

NOW = datetime(2026, 12, 25, 23, 3, tzinfo=timezone.utc)
NEW_ID = "2136595292728484104"
NEW_POST = {
    "postId": NEW_ID,
    "authorHandle": "thsottiaux",
    "sourceUrl": f"https://x.com/thsottiaux/status/{NEW_ID}",
    "publishedAt": "2026-12-25T22:49:48.000Z",
    "quote": "Mostly propagated. Second reset landing tomorrow by 4pm PST. Enjoy the holidays. https://t.co/eERjrvivMD",
}
BEACON_FIXTURE = {
    "calculatedAt": "2026-12-25T23:02:02.507Z", "validUntil": "2026-12-25T23:47:02.507Z",
    "answer": {"state": "scheduled", "posts": [NEW_POST]},
}
PRIMARY = dict(OLD_FEED, fetched_at="2026-12-25T23:00:12Z")


class DualSourceTests(unittest.TestCase):
    def test_old_primary_fresh_transport_new_beacon_post(self):
        old_posts, _ = parse(PRIMARY, NOW)
        previous, _ = reconcile({}, old_posts)
        posts, checked = read_sources(NOW, lambda url: BEACON_FIXTURE if url == BEACON else PRIMARY)
        state, alerts = reconcile(previous, posts)
        self.assertEqual(len(checked), 2)
        self.assertEqual([p["id"] for p in alerts], [NEW_ID])
        self.assertEqual(alerts[0]["category"], "planned")
        self.assertEqual(alerts[0]["deadline"], "2026-12-27T00:00:00+00:00")
        self.assertEqual(reconcile(state, posts)[1], [])

    def test_primary_fails_beacon_continues(self):
        def fetch(url):
            if url == FEED:
                raise OSError("unavailable")
            return BEACON_FIXTURE
        posts, checked = read_sources(NOW, fetch)
        self.assertEqual([p["id"] for p in posts], [NEW_ID])
        self.assertEqual(len(checked), 1)

    def test_beacon_stale_primary_continues(self):
        stale = dict(BEACON_FIXTURE, validUntil="2026-12-25T22:10:00Z")
        posts, checked = read_sources(NOW, lambda url: stale if url == BEACON else PRIMARY)
        self.assertEqual([p["id"] for p in posts], [POST["id"]])
        self.assertEqual(len(checked), 1)

    def test_all_sources_fail(self):
        with self.assertRaisesRegex(ValueError, "all public"):
            read_sources(NOW, lambda url: {})

    def test_wrong_author_url_and_joke(self):
        for item in (dict(NEW_POST, authorHandle="other"),
                     dict(NEW_POST, sourceUrl=f"https://x.com/other/status/{NEW_ID}"),
                     dict(NEW_POST, quote="generating one for my reset button right now")):
            fixture = dict(BEACON_FIXTURE, answer={"state":"scheduled", "posts":[item]})
            self.assertEqual(parse_beacon(fixture, NOW)[0], [])

    def test_duplicate_id_merged_once(self):
        primary_new = {"id":NEW_ID, "at":NEW_POST["publishedAt"],"url":NEW_POST["sourceUrl"],
                       "text":NEW_POST["quote"],"kind":"signal"}
        posts, _ = read_sources(NOW, lambda url: BEACON_FIXTURE if url == BEACON
                                else dict(PRIMARY,tweets=[POST,primary_new]))
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[0]["id"], NEW_ID)
