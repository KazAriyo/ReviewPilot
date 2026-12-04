from __future__ import annotations

import time

import httpx

from .models import Category, Finding, ReviewResult
from .providers import PRICE_SNAPSHOT_DATE

API_VERSION = "2022-11-28"


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, token: str, api_url: str = "https://api.github.com", client: httpx.Client | None = None):
        if not token:
            raise GitHubError("GITHUB_TOKEN is missing")
        self.api = api_url.rstrip("/")
        self.client = client or httpx.Client(timeout=30)
        self.headers = {
            "authorization": f"Bearer {token}",
            "accept": "application/vnd.github+json",
            "x-github-api-version": API_VERSION,
            "user-agent": "reviewpilot",
        }

    def _request(self, method: str, url: str, **kw) -> httpx.Response:
        headers = {**self.headers, **kw.pop("headers", {})}
        for attempt in range(3):
            r = self.client.request(method, self.api + url, headers=headers, **kw)
            rate_limited = r.status_code == 403 and "rate limit" in r.text.lower()
            if r.status_code not in (502, 503, 504) and not rate_limited:
                break
            time.sleep(2 ** attempt * 2)
        return r

    def get_diff(self, repo: str, number: int) -> str:
        r = self._request("GET", f"/repos/{repo}/pulls/{number}", headers={"accept": "application/vnd.github.diff"})
        if r.status_code != 200:
            raise GitHubError(f"get_diff: HTTP {r.status_code}")
        return r.text

    def post_review(self, repo: str, number: int, commit_sha: str, body: str, findings: list[Finding]) -> dict:
        url = f"/repos/{repo}/pulls/{number}/reviews"
        comments = [comment_payload(f) for f in findings]
        r = self._request("POST", url, json={"commit_id": commit_sha, "body": body, "event": "COMMENT",
                                             "comments": comments})
        if r.status_code == 422 and comments:
            listed = "\n".join(f"- `{f.file}:{f.line_start}` {format_comment(f)}" for f in findings)
            r = self._request("POST", url, json={"commit_id": commit_sha, "body": f"{body}\n\n{listed}"[:65000],
                                                 "event": "COMMENT"})
        if r.status_code not in (200, 201):
            raise GitHubError(f"post_review: HTTP {r.status_code}: {r.text[:300]}")
        return r.json()


def comment_payload(f: Finding) -> dict:
    c: dict = {"path": f.file, "line": f.line_end, "side": "RIGHT", "body": format_comment(f)}
    if f.line_end > f.line_start:
        c["start_line"] = f.line_start
        c["start_side"] = "RIGHT"
    return c


def format_comment(f: Finding) -> str:
    tags = [f.category.value, f.severity.value] + ([f.cwe] if f.cwe else [])
    parts = [f"**{f.title}** · {' · '.join(tags)}", "", f.message]
    if f.suggestion:
        parts += ["", f"**Suggested fix:** {f.suggestion}"]
    parts += ["", f"<sub>ReviewPilot · {f.source.value} · confidence {f.confidence:.2f}</sub>"]
    return "\n".join(parts)


def format_summary(result: ReviewResult) -> str:
    counts = {c: sum(f.category == c for f in result.findings) for c in Category}
    u = result.usage
    lines = ["### ReviewPilot review", ""]
    if not result.findings:
        lines += ["No issues found in the changed lines.", ""]
    lines += [
        "| Logic | Security | Quality |",
        "| --- | --- | --- |",
        f"| {counts[Category.LOGIC]} | {counts[Category.SECURITY]} | {counts[Category.QUALITY]} |",
        "",
        f"Model `{result.model}` · {result.wall_time_s:.1f} s · {u.input_tokens + u.output_tokens} tokens · "
        f"${u.cost_usd:.4f} (prices as of {PRICE_SNAPSHOT_DATE})",
    ]
    return "\n".join(lines)
