from __future__ import annotations

import os
import re
import time
from typing import NamedTuple

import httpx

from .models import Category, Finding, ReviewResult, Severity
from .providers import PRICE_SNAPSHOT_DATE
from .validate import one_line, safe_path

API_VERSION = "2022-11-28"
_SIGNATURE = "<sub>ReviewPilot · "
_HEADER_RE = re.compile(r"^\*\*.+?\*\* · (logic|security|quality) · ")
_HEAD_MARK = re.compile(r"\n<!-- reviewpilot:head=([0-9a-f]{7,40}) -->\s*\Z")
_TITLE_RE = re.compile(r"\*\*(.+?)\*\* · ")
_WORD = re.compile(r"\w+")
REPEAT_DISTANCE = 3
SAME_TITLE = 1 / 3
RETRY_STATUSES = (429, 500, 502, 503, 504)
SAFE_TO_REPOST = (429, 503)
MAX_WAIT_S = 60
MAX_BODY = 65000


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


class Posted(NamedTuple):
    path: str
    category: str
    start: int
    end: int
    title: str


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
        retry_on = RETRY_STATUSES if method == "GET" else SAFE_TO_REPOST
        for attempt in range(4):
            try:
                r = self.client.request(method, self.api + url, headers=headers, **kw)
            except httpx.TransportError as e:
                if attempt == 3 or not (method == "GET" or isinstance(e, httpx.ConnectError)):
                    raise GitHubError(f"{method} {url}: {type(e).__name__}") from e
                time.sleep(2 ** attempt)
                continue
            rate_limited = r.status_code == 403 and "rate limit" in r.text.lower()
            if r.status_code not in retry_on and not rate_limited or attempt == 3:
                return r
            time.sleep(_wait(r, attempt))
        raise GitHubError(f"{method} {url}: no answer")

    def get_json(self, url: str, params: dict):
        r = self._request("GET", url, params=params)
        if r.status_code != 200:
            raise GitHubError(f"{url}: HTTP {r.status_code}")
        return r.json()

    def get_diff(self, repo: str, number: int) -> str:
        r = self._request("GET", f"/repos/{repo}/pulls/{number}", headers={"accept": "application/vnd.github.diff"})
        if r.status_code == 406:
            raise GitHubError("the pull request is too large: GitHub does not give a diff of this size")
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

    def posted_findings(self, repo: str, number: int) -> list[Posted]:
        posted: list[Posted] = []
        for page in range(1, 11):
            r = self._request("GET", f"/repos/{repo}/pulls/{number}/comments", params={"per_page": 100, "page": page})
            if r.status_code != 200 or not r.json():
                break
            for c in r.json():
                body = c.get("body") or ""
                m = _HEADER_RE.match(body)
                line = c.get("line")
                if is_own(c) and _SIGNATURE in body and m and line:
                    title = _TITLE_RE.match(body).group(1)
                    posted.append(Posted(c["path"], m.group(1), int(c.get("start_line") or line), int(line), title))
        return posted

    def file_at(self, repo: str, path: str, ref: str) -> str | None:
        r = self._request("GET", f"/repos/{repo}/contents/{path}", params={"ref": ref},
                          headers={"accept": "application/vnd.github.raw"})
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise GitHubError(f"could not read {path} at {ref[:7]}: {r.status_code}")
        return r.text

    def post_review(self, repo: str, number: int, commit_sha: str, body: str, findings: list[Finding]) -> dict:
        url = f"/repos/{repo}/pulls/{number}/reviews"
        comments = [comment_payload(f) for f in findings]
        r = self._request("POST", url, json={"commit_id": commit_sha, "body": body, "event": "COMMENT",
                                             "comments": comments})
        if r.status_code == 422 and comments:
            r = self._request("POST", url, json={"commit_id": commit_sha, "body": _with_findings(body, findings),
                                                 "event": "COMMENT"})
        if r.status_code not in (200, 201):
            raise GitHubError(f"post_review: HTTP {r.status_code}: {r.text[:300]}")
        return r.json()


def _with_findings(body: str, findings: list[Finding]) -> str:
    mark = _HEAD_MARK.search(body)
    summary, end = (body[:mark.start()], mark.group(0)) if mark else (body, "")
    listed = "\n".join(f"- `{safe_path(f.file)}:{f.line_start}` {format_comment(f)}" for f in findings)
    return f"{summary}\n\n{listed}"[:MAX_BODY - len(end) - 1] + "\n" + end if end else \
        f"{summary}\n\n{listed}"[:MAX_BODY]


def _alike(a: str, b: str) -> bool:
    x, y = set(_WORD.findall(a.lower())), set(_WORD.findall(b.lower()))
    return bool(x | y) and len(x & y) / len(x | y) >= SAME_TITLE


def already_posted(f: Finding, posted: list[Posted]) -> bool:
    return any(
        p.path == f.file and p.category == f.category.value
        and (f.overlaps(p.start, p.end) or f.overlaps(p.start, p.end, REPEAT_DISTANCE) and _alike(f.title, p.title))
        for p in posted
    )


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
    if f.replacement:
        parts += ["", "```suggestion", f.replacement, "```"]
    agreed = f" · {f.votes} of {f.reviews} reviews agreed" if f.reviews else ""
    parts += ["", f"<sub>ReviewPilot · {f.source.value} · confidence {f.confidence:.2f}{agreed}</sub>"]
    return "\n".join(parts)


AGREEING_VIEWS = 2
AGREEMENT_ALLOWANCE = 0.1


def split_tiers(findings: list[Finding], minimum: Severity,
                min_confidence: float = 0.0) -> tuple[list[Finding], list[Finding]]:
    def shown(f: Finding) -> bool:
        if f.severity.rank < minimum.rank:
            return False
        if (f.reviews or 1) > 1:
            return (f.votes or 0) >= AGREEING_VIEWS and f.confidence >= min_confidence - AGREEMENT_ALLOWANCE
        return f.confidence >= min_confidence
    return [f for f in findings if shown(f)], [f for f in findings if not shown(f)]


def format_summary(result: ReviewResult, repeated: int = 0, notes: list[Finding] | None = None,
                   head: str | None = None, since: str | None = None,
                   fallback: tuple[str, int] | None = None) -> str:
    counts = {c: sum(f.category == c for f in result.findings) for c in Category}
    u = result.usage
    lines = ["### ReviewPilot review", ""]
    if since:
        lines += [f"Reviewed the commits pushed since the last review (`{since[:7]}`).", ""]
    if fallback and fallback[1]:
        lines += [f"The main model failed on {fallback[1]} request(s), which were reviewed by the fallback model "
                  f"`{fallback[0]}` instead.", ""]
    if result.errors:
        lines += [f"{len(result.errors)} part(s) of the change could not be reviewed because the model request "
                  "failed. Push again to retry.", ""]
    if result.units_not_escalated:
        lines += [f"{result.units_not_escalated} part(s) needed a second look, but the stronger model could not be "
                  "reached.", ""]
    if result.over_limit:
        lines += [f"{result.over_limit} more finding(s) are over the comment limit; the most serious are shown.", ""]
    if result.skipped:
        lines += [f"{len(result.skipped)} part(s) of the change were too large to review and were skipped.", ""]
    if result.unread:
        lines += [f"The model's answer on {len(result.unread)} part(s) of the change could not be read in full, so "
                  "findings there may be missing. Push again to retry.", ""]
    if not (result.findings or result.errors or result.unread):
        lines += ["No issues found in the changed lines." if result.units_reviewed else
                  "There was no code to review." if result.skipped else
                  "This change has no files to review.", ""]
    if repeated:
        lines += [f"Already reported in an earlier review, not repeated: {repeated}.", ""]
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
