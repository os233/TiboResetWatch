"""Create a GitHub Issue for each new announcement, idempotently by post ID."""
import json
import os
import subprocess
from pathlib import Path
from watch import CREDIT, LABELS, local, safe_excerpt


def main():
    alerts = json.loads(Path("alerts.json").read_text(encoding="utf-8"))
    if not alerts:
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    cmd = ["gh", "issue", "list", "--repo", repo, "--state", "all", "--limit", "100", "--json", "title"]
    titles = {item["title"] for item in json.loads(subprocess.check_output(cmd, text=True))}
    for post in alerts:
        title = f"Tibo · {LABELS[post['category']]} [{post['id']}]"
        if any(existing.endswith(f" [{post['id']}]") for existing in titles):
            continue
        when = f"公告时间窗口：{local(post['deadline'])}（实际到账未确认）\n\n" if post.get("deadline") else ""
        body = f"{local(post['at'])}\n\n> {safe_excerpt(post['text'])}\n\n{when}[X 原帖]({post['url']})\n\n{CREDIT}\n\n公开公告并不证明个人账户额度到账。"
        subprocess.run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body-file", "-"],
                       input=body, text=True, check=True)
        titles.add(title)


if __name__ == "__main__":
    main()
