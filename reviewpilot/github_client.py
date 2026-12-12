from __future__ import annotations

import os
import re
import time

import httpx

from .models import Category, Finding, ReviewResult, Severity, WitnessOutcome
from .providers import PRICE_SNAPSHOT_DATE
from .validate import one_line, safe_path

API_VERSION = "2022-11-28"
_SIGNATURE = "<sub>ReviewPilot · "
_HEADER_RE = re.compile(r"^\*\*.+?\*\* · (logic|security|quality) · ")
_HEAD_MARK = re.compile(r"\n<!-- reviewpilot:head=([0-9a-f]{7,40}) -->\s*\Z")
REPEAT_DISTANCE = 3
RETRY_STATUSES = (429, 500, 502, 503, 504)
MAX_WAIT_S = 60


def bot_login() -> str:
    return os.environ.get("REVIEWPILOT_BOT_LOGIN", "github-actions[bot]")


def is_own(item: dict) -> bool:
    user = item.get("user") or {}
    return user.get("type") == "Bot" and user.get("login") == bot_login()


def _wait(r: httpx.Response, attempt: int) -> float:
    retry_after = r.headers.get("retry-after")
    if retry_after and retry_after.isdigit():
        return min(MAX_WAIT_S, int(retry_after))
    reset = r.headers.get("x-ratelimit-reset")
    if reset and reset.isdigit() and r.headers.get("x-ratelimit-remaining") == "0":
        return min(MAX_WAIT_S, max(1, int(reset) - int(time.time())))
    return 2 ** attempt * 2


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, token: str, api_url: str = "https://api.github.com", client: httpx.Client | None = None):
        if not token:
            raise GitHubError("GITHUB_TOKEN is missing")
        self.api = api_url.rstrip("/")
        self._team_checked: dict[str, bool] = {}
        self.client = client or httpx.Client(timeout=30)
        self.headers = {
            "authorization": f"Bearer {token}",
            "accept": "application/vnd.github+json",
            "x-github-api-version": API_VERSION,
            "user-agent": "reviewpilot",
        }

    def _request(self, method: str, url: str, **kw) -> httpx.Response:
        headers = {**self.headers, **kw.pop("headers", {})}
        for attempt in range(4):
            r = self.client.request(method, self.api + url, headers=headers, **kw)
            rate_limited = r.status_code == 403 and "rate limit" in r.text.lower()
            if r.status_code not in RETRY_STATUSES and not rate_limited or attempt == 3:
                break
            time.sleep(_wait(r, attempt))
        return r

    def get_pull(self, repo: str, number: int) -> dict:
        r = self._request("GET", f"/repos/{repo}/pulls/{number}")
        if r.status_code != 200:
            raise GitHubError(f"get_pull: HTTP {r.status_code}")
        return r.json()

    def get_diff(self, repo: str, number: int) -> str:
        r = self._request("GET", f"/repos/{repo}/pulls/{number}", headers={"accept": "application/vnd.github.diff"})
        if r.status_code != 200:
            raise GitHubError(f"get_diff: HTTP {r.status_code}")
        return r.text

    def last_reviewed_head(self, repo: str, number: int) -> str | None:
        last = None
        for page in range(1, 6):
            r = self._request("GET", f"/repos/{repo}/pulls/{number}/reviews", params={"per_page": 100, "page": page})
            if r.status_code != 200 or not r.json():
                break
            for review in r.json():
                m = _HEAD_MARK.search(review.get("body") or "") if is_own(review) else None
                if m:
                    last = m.group(1)
        return last

    def compare_diff(self, repo: str, base: str, head: str) -> str | None:
        url = f"/repos/{repo}/compare/{base}...{head}"
        r = self._request("GET", url)
        if r.status_code != 200 or r.json().get("status") != "ahead":
            return None
        r = self._request("GET", url, headers={"accept": "application/vnd.github.diff"})
        return r.text if r.status_code == 200 else None

    def posted_findings(self, repo: str, number: int) -> list[tuple[str, str, int]]:
        posted: list[tuple[str, str, int]] = []
        for page in range(1, 11):
            r = self._request("GET", f"/repos/{repo}/pulls/{number}/comments", params={"per_page": 100, "page": page})
            if r.status_code != 200 or not r.json():
                break
            for c in r.json():
                body = c.get("body") or ""
                m = _HEADER_RE.match(body)
                line = c.get("line") or c.get("original_line")
                if is_own(c) and _SIGNATURE in body and m and line:
                    posted.append((c["path"], m.group(1), int(line)))
        return posted

    def file_at(self, repo: str, path: str, ref: str) -> str | None:
        r = self._request("GET", f"/repos/{repo}/contents/{path}", params={"ref": ref},
                          headers={"accept": "application/vnd.github.raw"})
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise GitHubError(f"could not read {path} at {ref[:7]}: {r.status_code}")
        return r.text

    def review_comments(self, repo: str, number: int) -> list[dict]:
        out: list[dict] = []
        for page in range(1, 11):
            r = self._request("GET", f"/repos/{repo}/pulls/{number}/comments", params={"per_page": 100, "page": page})
            if r.status_code != 200 or not r.json():
                break
            out += r.json()
        return out

    def repo_review_comments(self, repo: str, pages: int = 5) -> list[dict]:
        out: list[dict] = []
        for page in range(1, pages + 1):
            r = self._request("GET", f"/repos/{repo}/pulls/comments",
                              params={"sort": "created", "direction": "desc", "per_page": 100, "page": page})
            if r.status_code != 200 or not r.json():
                break
            out += r.json()
        return out

    def team_voted_down(self, repo: str, comment: dict) -> bool:
        r = self._request("GET", f"/repos/{repo}/pulls/comments/{comment['id']}/reactions",
                          params={"content": "-1", "per_page": 100})
        if r.status_code != 200:
            return False
        for reaction in r.json():
            login = (reaction.get("user") or {}).get("login")
            if login and login not in self._team_checked:
                check = self._request("GET", f"/repos/{repo}/collaborators/{login}")
                self._team_checked[login] = check.status_code == 204
            if login and self._team_checked.get(login):
                return True
        return False

    def reply_to_comment(self, repo: str, number: int, comment_id: int, body: str) -> None:
        r = self._request("POST", f"/repos/{repo}/pulls/{number}/comments/{comment_id}/replies", json={"body": body})
        if r.status_code >= 300:
            raise GitHubError(f"reply failed: {r.status_code} {r.text[:300]}")

    def post_review(self, repo: str, number: int, commit_sha: str, body: str, findings: list[Finding]) -> dict:
        url = f"/repos/{repo}/pulls/{number}/reviews"
        comments = [comment_payload(f) for f in findings]
        r = self._request("POST", url, json={"commit_id": commit_sha, "body": body, "event": "COMMENT",
                                             "comments": comments})
        if r.status_code == 422 and comments:
            listed = "\n".join(f"- `{safe_path(f.file)}:{f.line_start}` {format_comment(f)}" for f in findings)
            r = self._request("POST", url, json={"commit_id": commit_sha, "body": f"{body}\n\n{listed}"[:65000],
                                                 "event": "COMMENT"})
        if r.status_code not in (200, 201):
            raise GitHubError(f"post_review: HTTP {r.status_code}: {r.text[:300]}")
        return r.json()


def already_posted(f: Finding, posted: list[tuple[str, str, int]]) -> bool:
    return any(
        path == f.file and category == f.category.value
        and f.line_start - REPEAT_DISTANCE <= line <= f.line_end + REPEAT_DISTANCE
        for path, category, line in posted
    )


def comment_payload(f: Finding) -> dict:
    c: dict = {"path": f.file, "line": f.line_end, "side": "RIGHT", "body": format_comment(f)}
    if f.line_end > f.line_start:
        c["start_line"] = f.line_start
        c["start_side"] = "RIGHT"
    return c


def is_reviewpilot_comment(comment: dict) -> bool:
    body = comment.get("body") or ""
    return bool(_HEADER_RE.match(body)) and _SIGNATURE in body and is_own(comment)


def format_comment(f: Finding) -> str:
    tags = [f.category.value, f.severity.value] + ([f.cwe] if f.cwe else [])
    parts = [f"**{f.title}** · {' · '.join(tags)}", "", f.message]
    if f.suggestion:
        parts += ["", f"**Suggested fix:** {f.suggestion}"]
    if f.replacement:
        parts += ["", "```suggestion", f.replacement, "```"]
    if f.witness == WitnessOutcome.WITNESSED and f.witness_test:
        test = f.witness_test.replace("`" * 3, "`\u200b``")
        parts += ["", "**Verified:** this test fails on the code in this pull request.", "",
                  "<details><summary>Show the test</summary>", "", "```python", test, "```", "", "</details>"]
    elif f.witness is not None:
        parts += ["", "_Not verified by a test._"]
    parts += ["", f"<sub>ReviewPilot · {f.source.value} · confidence {f.confidence:.2f}</sub>"]
    return "\n".join(parts)


def split_tiers(findings: list[Finding], minimum: Severity, min_confidence: float = 0.0,
                min_support: float = 0.0) -> tuple[list[Finding], list[Finding]]:
    def shown(f: Finding) -> bool:
        if f.severity.rank < minimum.rank:
            return False
        return f.confidence >= min_confidence if f.support is None else f.support >= min_support
    return [f for f in findings if shown(f)], [f for f in findings if not shown(f)]


def format_summary(result: ReviewResult, repeated: int = 0, notes: list[Finding] | None = None,
                   head: str | None = None, since: str | None = None, demoted: int = 0,
                   fallback: tuple[str, int] | None = None) -> str:
    counts = {c: sum(f.category == c for f in result.findings) for c in Category}
    u = result.usage
    lines = ["### ReviewPilot review", ""]
    if result.walkthrough:
        lines += ["**What this pull request does**", ""] + [f"- {one_line(b)}" for b in result.walkthrough] + [""]
    if since:
        lines += [f"Reviewed the commits pushed since the last review (`{since[:7]}`).", ""]
    if fallback and fallback[1]:
        lines += [f"The main model failed on {fallback[1]} request(s), which were reviewed by the fallback model "
                  f"`{fallback[0]}` instead.", ""]
    if result.errors:
        lines += [f"{len(result.errors)} part(s) of the change could not be reviewed because the model request "
                  "failed. Push again to retry.", ""]
    if result.skipped:
        lines += [f"{len(result.skipped)} part(s) of the change were too large to review and were skipped.", ""]
    if result.impacts:
        lines += ["**Code outside this pull request that may break**", ""]
        lines += [f"- `{safe_path(f.file)}:{f.line_start}` {one_line(f.message)}" for f in result.impacts]
        lines += [""]
    if not result.findings and not result.errors:
        lines += ["No issues found in the changed lines.", ""]
    if repeated:
        lines += [f"Already reported in an earlier review, not repeated: {repeated}.", ""]
    if demoted:
        lines += [f"{demoted} finding(s) resemble comments the team rejected before, so they are listed below "
                  "instead of on the code.", ""]
    lines += [
        "| Logic | Security | Quality |",
        "| --- | --- | --- |",
        f"| {counts[Category.LOGIC]} | {counts[Category.SECURITY]} | {counts[Category.QUALITY]} |",
        "",
        f"Model `{result.model}` · {result.wall_time_s:.1f} s · {u.input_tokens + u.output_tokens} tokens · "
        f"${u.cost_usd:.4f} (prices as of {PRICE_SNAPSHOT_DATE})",
    ]
    if notes:
        lines += ["", f"<details><summary>{len(notes)} lower-severity note(s), not posted on the code</summary>",
                  ""]
        lines += [f"- `{safe_path(f.file)}:{f.line_start}` **{one_line(f.title, 200)}** · {f.category.value}: "
                  f"{one_line(f.message)}" for f in notes]
        lines += ["", "</details>"]
    if head:
        lines += ["", f"<!-- reviewpilot:head={head} -->"]
    return "\n".join(lines)
