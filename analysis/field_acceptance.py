from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path

from user_study import wilson
from reviewpilot.github_client import GitHubClient, is_reviewpilot_comment

WITHDRAWN = "<!-- reviewpilot:withdrawn -->"


def outcome(comment: dict, replies: list[dict]) -> dict:
    reactions = comment.get("reactions") or {}
    return {
        "id": comment["id"],
        "pull_request": int(str(comment.get("pull_request_url", "")).rsplit("/", 1)[-1] or 0),
        "changed": comment.get("line") is None,
        "thumbs_up": reactions.get("+1", 0) > 0,
        "thumbs_down": reactions.get("-1", 0) > 0,
        "replied": any(not is_reviewpilot_comment(r) for r in replies),
        "withdrawn": any(WITHDRAWN in (r.get("body") or "") for r in replies),
    }


def outcomes(comments: list[dict]) -> list[dict]:
    replies = defaultdict(list)
    for c in comments:
        if c.get("in_reply_to_id"):
            replies[c["in_reply_to_id"]].append(c)
    return [outcome(c, replies[c["id"]]) for c in comments
            if is_reviewpilot_comment(c) and not c.get("in_reply_to_id")]


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    result = {"comments": n, "pull_requests": len({r["pull_request"] for r in rows})}
    for key in ("changed", "thumbs_up", "thumbs_down", "replied", "withdrawn"):
        hits = sum(r[key] for r in rows)
        result[key] = {"hits": hits, "share": round(hits / n, 3) if n else None, "ci95": wilson(hits, n)}
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Share of ReviewPilot comments on a repository that led to a change.")
    ap.add_argument("repo", help="owner/name")
    ap.add_argument("--pages", type=int, default=10, help="pages of 100 review comments to read")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    client = GitHubClient(os.environ["GITHUB_TOKEN"])
    rows = outcomes(client.repo_review_comments(args.repo, args.pages))
    result = {"repository": args.repo, **summarise(rows)}
    if args.out:
        args.out.write_text(json.dumps({"summary": result, "comments": rows}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
