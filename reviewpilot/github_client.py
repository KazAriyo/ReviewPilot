"""Minimal GitHub REST client: read a PR and post one COMMENT review.

ReviewPilot never approves or requests changes; it always posts event=COMMENT, so a
prompt-injected model cannot approve a malicious pull request.
"""

from __future__ import annotations

import time

import httpx

from .models import Finding, ReviewResult
from .providers import PRICE_SNAPSHOT_DATE

MARKER = "<!-- reviewpilot -->"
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

    def _req(self, method: str, url: str, **kw) -> httpx.Response:
        headers = {**self.headers, **kw.pop("headers", {})}
        for attempt in range(3):
            r = self.client.request(method, self.api + url, headers=headers, **kw)
            if r.status_code in (502, 503, 504) or (r.status_code == 403 and "rate limit" in r.text.lower()):
                time.sleep(2 ** attempt * 2)
                continue
            return r
        return r

    def get_pr(self, repo: str, number: int) -> dict:
        r = self._req("GET", f"/repos/{repo}/pulls/{number}")
        if r.status_code != 200:
            raise GitHubError(f"get_pr: HTTP {r.status_code}")
        return r.json()

    def get_diff(self, repo: str, number: int) -> str:
        r = self._req("GET", f"/repos/{repo}/pulls/{number}", headers={"accept": "application/vnd.github.diff"})
        if r.status_code != 200:
            raise GitHubError(f"get_diff: HTTP {r.status_code}")
        return r.text

    def post_review(self, repo: str, number: int, commit_sha: str, body: str, findings: list[Finding]) -> dict:
        comments = [comment_payload(f) for f in findings]
        payload = {"commit_id": commit_sha, "body": body, "event": "COMMENT", "comments": comments}
        r = self._req("POST", f"/repos/{repo}/pulls/{number}/reviews", json=payload)
        if r.status_code == 422 and comments:
            # A line GitHub cannot anchor to: fall back to a single summary review listing findings.
            fallback = body + "\n\n" + "\n".join(f"- `{f.file}:{f.line_start}` {format_comment(f)}" for f in findings)
            r = self._req("POST", f"/repos/{repo}/pulls/{number}/reviews",
                          json={"commit_id": commit_sha, "body": fallback[:65000], "event": "COMMENT"})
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
    head = f"**{f.title}** · {f.category.value} · {f.severity.value}"
    if f.cwe:
        head += f" · {f.cwe}"
    parts = [head, "", f.message]
    if f.suggestion:
        parts += ["", f"**Suggested fix:** {f.suggestion}"]
    parts += ["", f"<sub>ReviewPilot · source: {f.source.value} · confidence {f.confidence:.2f}</sub>"]
    return "\n".join(parts)


def format_summary(result: ReviewResult) -> str:
    counts = {c: 0 for c in ("logic", "security", "quality")}
    for f in result.findings:
        counts[f.category.value] += 1
    u = result.usage
    lines = [
        MARKER,
        "### ReviewPilot review",
        "",
        "| Logic | Security | Quality |",
        "| --- | --- | --- |",
        f"| {counts['logic']} | {counts['security']} | {counts['quality']} |",
        "",
        (f"Model `{result.model}` · {result.units_reviewed} unit(s) · {result.wall_time_s:.1f} s · "
         f"{u.input_tokens + u.output_tokens} tokens · ${u.cost_usd:.4f} (prices as of {PRICE_SNAPSHOT_DATE})"),
        "",
        "<sub>Automated review: comments are suggestions, not approvals. ReviewPilot never approves a pull request.</sub>",
    ]
    if not result.findings:
        lines.insert(2, "No issues found in the changed lines.")
    return "\n".join(lines)
