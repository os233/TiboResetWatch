from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from watch import BEACON, FEED, parse_beacon, parse, read_sources, reconcile
from test_watch import FEED as OLD_FEED, POST, NEW_YEAR
import watch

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
    def test_new_year_both_sources_malformed_peer_cold_start_and_replay(self):
        pid = "2138805081932001443"
        url = f"https://x.com/thsottiaux/status/{pid}"
        # Replay against a fixed test clock, not the real posting time.
        tweet = dict(POST, id=pid, url=url, text=NEW_YEAR, at=NOW.isoformat())
        beacon_post = dict(NEW_POST, postId=pid, sourceUrl=url, quote=NEW_YEAR, publishedAt=NOW.isoformat())
        fixtures = {
            FEED: dict(PRIMARY, tweets=[dict(POST, at="bad-date"), tweet]),
            BEACON: dict(BEACON_FIXTURE, answer={"state": "completed", "posts": [
                dict(NEW_POST, publishedAt="0001-01-01T00:00:00+01:00"), beacon_post]}),
        }
        for parser, source in ((parse, FEED), (parse_beacon, BEACON)):
            self.assertEqual([p["id"] for p in parser(fixtures[source], NOW)[0]], [pid])
        posts, checked = read_sources(NOW, fixtures.__getitem__)
        self.assertEqual(len(checked), 2)
        self.assertEqual([(p["id"], p["category"]) for p in posts], [(pid, "completed")])
        self.assertEqual(reconcile({}, posts)[1], [])
        previous, _ = reconcile({}, parse(PRIMARY, NOW)[0])
        state, alerts = reconcile(previous, posts)
        self.assertEqual(alerts, posts)
        self.assertEqual(reconcile(state, posts)[1], [])

    def test_dry_run_keeps_latest_when_only_older_source_available(self):
        state, _ = reconcile({}, parse_beacon(BEACON_FIXTURE, NOW)[0])
        stale = dict(BEACON_FIXTURE, validUntil="2026-12-25T22:10:00Z")
        output = StringIO()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text(watch.encode(state), encoding="utf-8")
            with patch("sys.argv", ["watch.py", "--dry-run", "--state", str(path)]), \
                 patch("watch.read_sources", lambda _: read_sources(NOW, {FEED: PRIMARY, BEACON: stale}.__getitem__)), \
                 patch("watch.atomic_write") as write, redirect_stdout(output):
                self.assertEqual(watch.main(), 0)
                write.assert_not_called()
        self.assertIn("历史留存", output.getvalue())
        self.assertIn(NEW_POST["sourceUrl"], output.getvalue())
        self.assertNotIn(POST["url"], output.getvalue())

    def test_both_sources_stale(self):
        sources = {FEED: dict(PRIMARY, stale=True), BEACON: dict(BEACON_FIXTURE, validUntil=POST["at"])}
        with self.assertRaisesRegex(ValueError, "all public"):
            read_sources(NOW, sources.__getitem__)

    def test_all_invalid_timestamps_as_only_source_do_not_bootstrap(self):
        stale = dict(BEACON_FIXTURE, validUntil=POST["at"])
        primary = dict(PRIMARY, tweets=[dict(POST, at="bad-date"), dict(POST, at=None)])
        sources = {FEED: primary, BEACON: stale}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            with patch("sys.argv", ["watch.py", "--state", str(path)]), \
                 patch("watch.read_sources", lambda _: read_sources(NOW, sources.__getitem__)), \
                 patch("watch.atomic_write") as write:
                self.assertEqual(watch.main(), 1)
                write.assert_not_called()
        posts, _ = read_sources(NOW, {FEED: PRIMARY, BEACON: stale}.__getitem__)
        self.assertEqual(reconcile({}, posts)[1], [])
        # A genuinely empty feed is valid, as are valid non-announcement posts.
        for tweets in ([], [dict(POST, text="Hello"), dict(POST, at="bad-date")]):
            self.assertEqual(parse(dict(PRIMARY, tweets=tweets), NOW)[0], [])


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
