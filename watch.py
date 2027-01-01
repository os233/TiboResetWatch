"""Read-only Tibo reset monitor; writes only public announcement state."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

FEED = "https://codex-reset.com/api/feed"
BEACON = "https://resetbeacon.com/api/forecast?live=1"
CREDIT = "Data: [codex-reset.com](https://codex-reset.com/) · [Reset Beacon](https://resetbeacon.com/)"
BEIJING = timezone(timedelta(hours=8))
LABELS = {"planned": "重置预告", "completed": "完成公告", "banked": "重置卡公告", "changed": "重置计划变更"}
MAX_AGE = timedelta(minutes=60)


def iso(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("missing timezone")
    try:
        return result.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("timestamp out of range") from exc


def local(value):
    return iso(value).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M 北京时间")


# "Another one" needs both a reset antecedent and an explicit future cue.
# Isolate the closing announcement from unrelated dates in long posts.
FOLLOW_UP = re.compile(
    r"\b(?:"
    r"(?:the )?last reset(?: of the \w+)?[,.:] (?:i|we) (?:had |have )?(?:already )?"
    r"scheduled another (?:one|reset)[.!] see you tomorrow[.!]?"
    r"|(?:plus |pro |codex )?reset\b[^.!?]{0,60}[.!] tomorrow there is another one(?: to [^.!?]{1,40})?[.!] "
    r"lands by \d{1,2}(?::\d{2})? ?(?:am|pm) (?:pst|pdt|pt)[.!]?"
    r")(?: https://t\.co/\w+)?$",
    re.I,
)


def follow_up(text):
    match = FOLLOW_UP.search(text)
    if not match:
        return None
    context = text[max(0, match.start() - 20):]
    if re.search(r"\b(?:not|never|no|password|device|factory|phone|button|meeting)\b|n['’]t\b", context, re.I):
        return None
    return match[0]


# Only a standalone, present-tense gift, not "you will enjoy ... tomorrow".
USAGE_GIFT = re.compile(
    r"(?:^|[.!] )enjoy (?:a |your )?(?:full )?(?:codex )?usage reset"
    r"(?: now| to start the year(?: in style)?)?[.!]*(?: https://t\.co/\w+)?$"
)


def classify(text, kind=""):
    s = " ".join(text.lower().split())
    if "reset button" in s or not s:
        return None
    if re.fullmatch(r"[^.!?]*\?(?: https://t\.co/\w+)?", s):
        return None
    if re.search(r"\b(?:password|device|factory|phone|router) resets?\b"
                 r"|\breset(?:s|ting)? (?:the |my |your |our |a )?(?:password|device|phone|router)\b", s):
        return None
    change = re.search(r"\breset\b(.{0,35}?)\b(?:postponed|delayed|cancelled|canceled)\b", s)
    if change and not re.search(r"\b(?:not|never)\b|n['’]t\b", change[1]):
        return "changed"
    if "?" in s and not re.search(r"\b(?:back to 100%|reset (?:lands|landing|is done|is complete|has landed))", s):
        return None
    if re.search(r"\b(?:no|not a|not getting|won't be a)\s+(?:banked\s+)?reset\b", s):
        return None
    if "usage reset" in s:
        if re.search(r"(?:\b(?:not|never|no)|n['’]t)\b[^.!?]{0,50}\busage reset\b", s):
            return None
        if USAGE_GIFT.search(s) and not re.search(r"\b(?:tomorrow|later|next|scheduled|not until)\b", s):
            return "completed"
    if re.fullmatch(r"tomorrow\s*=\s*reset[.!]?", s) or follow_up(s):
        return "planned"
    if re.search(r"\bbanked\b", s) and re.search(r"\breset[s]?\b", s) and re.search(
        r"\b(?:land\w*|online|available|activat\w*|grant\w*|add\w*|credit\w*|giv\w*|will|gift|hand\w*|issue\w*)\b", s
    ):
        return "banked"
    if ("back to 100%" in s and kind in ("candidate", "reset", "signal", "completed")) or re.search(
        r"\b(?:reset(?:s|ting)? (?:is |are |has |have |was |were )?(?:done|complete(?:d)?|landed|online|finished)|(?:usage |rate )?limits (?:have been|are|were) reset|(?:we(?:'ve| have)|i(?:'ve| have)) reset)\b", s
    ):
        return "completed"
    if re.search(r"\breset(?:s|ting)?\b", s) and (
        re.search(r"\breset(?:s|ting)?\s+(?:lands?|landing|coming|scheduled|tomorrow|today|again|before|by|will)\b", s)
        or re.search(r"\b(?:will|going to|tomorrow we|next .* will)\b.{0,45}\breset[s]?\b", s)
    ):
        return "planned"
    return None


def deadline(text, published):
    # Only convert unambiguous explicit local times, not guesses like "EOD".
    pattern = r"\b(?:before|by|at|around)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s+(PST|PDT|PT)\b"
    m = re.search(pattern, text, re.I)
    day = re.search(r"\b(today|tomorrow)\b", text, re.I)
    if not m or not day:
        return None
    hour, minute = int(m[1]), int(m[2] or 0)
    if not 1 <= hour <= 12 or not 0 <= minute <= 59:
        return None
    tz = ZoneInfo("America/Los_Angeles") if m[4].upper() == "PT" else timezone(timedelta(hours=-8 if m[4].upper() == "PST" else -7))
    base = iso(published).astimezone(tz)
    d = base.date() + timedelta(days=day[1].lower() == "tomorrow")
    value = datetime(d.year, d.month, d.day, hour % 12 + (12 if m[3].lower() == "pm" else 0), minute, tzinfo=tz)
    return value.astimezone(timezone.utc).isoformat()


def fetch(url=FEED):
    repo = os.environ.get("GITHUB_REPOSITORY", "os233/TiboResetWatch")
    req = Request(url, headers={"Accept": "application/json", "User-Agent": f"TiboResetWatch/1.0 (+https://github.com/{repo})"})
    with urlopen(req, timeout=20) as response:
        data = response.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError("feed too large")
    return json.loads(data)


def parse(data, now):
    if data.get("stale") is not False:
        raise ValueError("source reports stale/unavailable")
    fetched = iso(data["fetched_at"])
    if now - fetched > MAX_AGE or fetched - now > timedelta(minutes=5):
        raise ValueError("feed timestamp stale or in future")
    if data.get("profile", {}).get("handle", "").lower() != "thsottiaux":
        raise ValueError("source account mismatch")
    if not isinstance(data.get("tweets"), list):
        raise ValueError("missing tweets")
    posts = {}
    valid_times = invalid_times = 0
    for p in data["tweets"]:
        if not isinstance(p, dict):
            continue
        pid, url, text, at = (p.get(k) for k in ("id", "url", "text", "at"))
        if not all(isinstance(x, str) for x in (pid, url, text)):
            continue
        if not re.fullmatch(r"\d{15,25}", pid) or url != f"https://x.com/thsottiaux/status/{pid}":
            continue
        try:
            published = iso(at) if isinstance(at, str) else None
            if published is None or published > now + timedelta(minutes=5):
                raise ValueError("missing or future timestamp")
        except ValueError:
            invalid_times += 1
            print(f"忽略时间无效的原帖：{pid}", file=sys.stderr)
            continue
        valid_times += 1
        category = classify(text, str(p.get("kind", "")))
        if category:
            summary = " ".join(text.split())
            if category == "planned":
                summary = follow_up(summary) or summary
            posts[pid] = {"id": pid, "url": url, "at": published.isoformat(), "category": category,
                          "text": summary[:500], "deadline": deadline(summary, at)}
    if invalid_times and not valid_times:
        raise ValueError("all valid-account posts have invalid timestamps")
    return sorted(posts.values(), key=lambda p: (p["at"], p["id"]), reverse=True), fetched



def parse_beacon(data, now):
    """Normalize the documented public answer.posts contract, not its predictions."""
    if not isinstance(data, dict):
        raise ValueError("Reset Beacon response is not an object")
    fetched = iso(data["calculatedAt"])
    valid_until = iso(data["validUntil"])
    if now - fetched > MAX_AGE or fetched - now > timedelta(minutes=5) or valid_until < now:
        raise ValueError("Reset Beacon timestamp stale or in future")
    answer = data.get("answer")
    if not isinstance(answer, dict) or answer.get("state") in (None, "checking", "stale", "unavailable"):
        raise ValueError("Reset Beacon status unavailable")
    if not isinstance(answer.get("posts"), list):
        raise ValueError("Reset Beacon missing answer.posts")
    tweets = []
    for post in answer["posts"]:
        if not isinstance(post, dict) or str(post.get("authorHandle", "")).lower() != "thsottiaux":
            continue
        tweets.append({"id": post.get("postId"), "url": post.get("sourceUrl"),
                       "at": post.get("publishedAt"), "text": post.get("quote"),
                       "kind": "signal"})
    normalized = {"stale": False, "fetched_at": fetched.isoformat(),
                  "profile": {"handle": "thsottiaux"}, "tweets": tweets}
    return parse(normalized, now)


def read_sources(now, fetcher=fetch):
    """Always check both sources: fresh transport does not guarantee fresh posts."""
    merged = {}
    checks = []
    for name, url, parser in (("Reset Beacon", BEACON, parse_beacon),
                              ("codex-reset.com", FEED, parse)):
        try:
            posts, fetched = parser(fetcher(url), now)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"{name} 数据源暂不可用：{exc}", file=sys.stderr)
            continue
        checks.append((name, fetched))
        newest = local(posts[0]["at"]) if posts else "无"
        print(f"{name}：数据时间 {local(fetched.isoformat())}，源内最新公告 {newest}。")
        # Canonical primary wins duplicate IDs. Beacon supplies missing posts.
        merged.update({post["id"]: post for post in posts})
    if not checks:
        raise ValueError("all public announcement sources unavailable")
    posts = sorted(merged.values(), key=lambda p: (p["at"], p["id"]), reverse=True)
    return posts, checks


def reconcile(previous, incoming):
    # First run seeds known posts; historical posts never become alerts because of a cold start.
    seen = set(previous.get("seen", []))
    initial = not previous.get("initialized", False)
    latest_old = previous.get("posts", [])
    newest_old = max((p["at"] for p in latest_old), default="")
    cutoff = iso(newest_old) - timedelta(hours=24) if newest_old else None
    additions = [p for p in incoming if p["id"] not in seen and (cutoff is None or iso(p["at"]) >= cutoff)]
    merged = {p["id"]: p for p in latest_old}
    merged.update({p["id"]: p for p in incoming})
    posts = sorted(merged.values(), key=lambda p: (p["at"], p["id"]), reverse=True)[:50]
    state = {"initialized": True, "seen": sorted(seen | set(merged)), "posts": posts}
    return state, [] if initial else list(reversed(additions))


def encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def safe_excerpt(text):
    # Do not make third-party handles clickable or interpret Markdown in issue bodies.
    return text.replace("@", "@\u200b").replace("`", "ʼ").replace("<", "‹").replace(">", "›")


def status_markdown(state):
    out = ["# Tibo 重置动态", "", "仅公开公告，不代表任何具体账号额度已到账。", "", CREDIT, ""]
    for p in state["posts"][:15]:
        out += [f"### {LABELS[p['category']]} · {local(p['at'])}", "",
                f"> {safe_excerpt(p['text'])}", "",
                f"[X 原帖]({p['url']})"]
        if p.get("deadline"):
            out += [f" · 公告时间窗口：{local(p['deadline'])}（实际到账待核对）"]
        out.append("")
    if not state["posts"]:
        out.append("暂无已识别公告。")
    return "\n".join(out).rstrip() + "\n"


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_suffix(path.suffix + ".tmp")
    scratch.write_text(content, encoding="utf-8")
    scratch.replace(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, default=Path("data/state.json"))
    ap.add_argument("--status", type=Path, default=Path("data/latest.md"))
    ap.add_argument("--alerts", type=Path, default=Path("alerts.json"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    previous = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else {}
    try:
        posts, checks = read_sources(datetime.now(timezone.utc))
        state, alerts = reconcile(previous, posts)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"数据源暂不可用或过期，保留旧状态：{exc}", file=sys.stderr)
        return 1
    print(f"{CREDIT}；可用来源 {len(checks)}/2。")
    print(f"识别 {len(posts)} 条，新公告 {len(alerts)} 条。")
    if state["posts"]:
        latest = state["posts"][0]
        origin = "本轮" if any(p["id"] == latest["id"] for p in posts) else "历史留存"
        print(f"已知最新（{origin}）：{LABELS[latest['category']]} {local(latest['at'])} {latest['url']}")
        if latest.get("deadline"):
            print(f"公告时间窗口：{local(latest['deadline'])}；实际额度待核对。")
    if not args.dry_run:
        # Only update tracked snapshots on announcement changes.
        if state != previous:
            atomic_write(args.state, encode(state))
            atomic_write(args.status, status_markdown(state))
        atomic_write(args.alerts, encode(alerts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
