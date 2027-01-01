"""Create a GitHub Issue for each new announcement, idempotently by post ID."""
import json
import os
import re
import subprocess
from pathlib import Path
from watch import CREDIT, LABELS, local, safe_excerpt

BOT = "github-actions[bot]"
MARKER = re.compile(r"^<!-- tibo-post-id: ([0-9]+) -->$", re.MULTILINE)
LEGACY_LINK = re.compile(r"^\[X \u539f\u5e16\]\(https://x\.com/thsottiaux/status/([0-9]+)\)$", re.MULTILINE)
LEGACY_TITLE = re.compile(r"^Tibo .* \[([0-9]+)\]$")


def notified_ids(repo):
    # REST returns open and closed issues together with pull requests.
    # Follow every page: a late retry may refer to an older issue.
    cmd = ["gh", "api", "--paginate", "--slurp",
           f"repos/{repo}/issues?state=all&per_page=100"]
    pages = json.loads(subprocess.check_output(cmd, encoding="utf-8"))
    seen = set()
    for page in pages:
        for issue in page:
            if "pull_request" in issue or (issue.get("user") or {}).get("login") != BOT:
                continue
            body = (issue.get("body") or "").replace("\r\n", "\n")
            marker = MARKER.search(body)
            legacy = LEGACY_TITLE.fullmatch(issue.get("title") or "")
            legacy_link = LEGACY_LINK.search(body)
            if marker:
                seen.add(marker.group(1))
            elif legacy:
                seen.add(legacy.group(1))
            elif legacy_link:
                seen.add(legacy_link.group(1))
    return seen


def main():
    alerts = json.loads(Path("alerts.json").read_text(encoding="utf-8"))
    if not alerts:
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    seen = notified_ids(repo)
    for post in alerts:
        title = f"Tibo · {LABELS[post['category']]} [{post['id']}]"
        if post["id"] in seen:
            continue
        when = f"公告时间窗口：{local(post['deadline'])}（实际到账未确认）\n\n" if post.get("deadline") else ""
        body = f"{local(post['at'])}\n\n> {safe_excerpt(post['text'])}\n\n{when}[X 原帖]({post['url']})\n\n{CREDIT}\n\n公开公告并不证明个人账户额度到账。"
        body += f"\n\n<!-- tibo-post-id: {post['id']} -->"
        subprocess.run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body-file", "-"],
                       input=body, encoding="utf-8", check=True)
        seen.add(post["id"])


if __name__ == "__main__":
    main()
