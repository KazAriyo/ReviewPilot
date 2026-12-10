import json

import httpx

from reviewpilot import cli
from reviewpilot.chunker import make_units
from reviewpilot.config import Config
from reviewpilot.diff import parse_unified_diff
from reviewpilot.github_client import GitHubClient, format_comment, format_summary
from reviewpilot.models import Finding, ReviewResult
from reviewpilot.pipeline import Reviewer
from reviewpilot.prompt import SUGGEST, build_review_prompt
from reviewpilot.providers import MockProvider
from reviewpilot.validate import parse_findings

DIFF = "--- a/m.py\n+++ b/m.py\n@@ -1,0 +1,3 @@\n+def area(w, h):\n+    return w + h\n+\n"


def reply(**extra):
    item = {"file": "m.py", "line_start": 2, "line_end": 2, "category": "logic", "severity": "high",
            "title": "Adds instead of multiplying", "message": "Area is w * h.", "confidence": 0.9, **extra}
    return json.dumps({"findings": [item]})


def test_replacement_becomes_a_github_suggestion():
    found, _ = parse_findings(reply(replacement="    return w * h\n"), "m.py", {1, 2, 3})
    assert found[0].replacement == "    return w * h"
    body = format_comment(found[0])
    assert "```suggestion\n    return w * h\n```" in body


def test_unsafe_or_misplaced_replacements_are_dropped():
    fence, _ = parse_findings(reply(replacement="x = 1\n```\n@all"), "m.py", {1, 2, 3})
    moved, _ = parse_findings(reply(line_start=9, line_end=9, replacement="x"), "m.py", {7, 8})
    long, _ = parse_findings(reply(replacement="\n".join(["x = 1"] * 31)), "m.py", {1, 2, 3})
    empty, _ = parse_findings(reply(replacement="null"), "m.py", {1, 2, 3})
    secret, _ = parse_findings(reply(replacement="key = 'sk-ant-abcdefghijklmnop'"), "m.py", {1, 2, 3})
    assert [f.replacement for f in fence + moved + long + empty] == [None, None, None, None]
    assert moved[0].line_start == 8 and "[REDACTED]" in secret[0].replacement
    assert "```suggestion" not in format_comment(fence[0])


def test_suggestions_are_requested_only_when_switched_on():
    unit = make_units(parse_unified_diff(DIFF), 6000)[0]
    assert SUGGEST not in build_review_prompt(unit).system
    assert SUGGEST in build_review_prompt(unit, suggest=True).system
    systems = []
    cfg = Config()
    cfg.features.semgrep = False
    cfg.suggest_changes = True
    Reviewer(cfg, MockProvider(lambda s, u: systems.append(s) or reply())).review_diff(DIFF)
    assert SUGGEST in systems[0]


def client(routes):
    def handler(req):
        key = (req.url.path, req.headers.get("accept"))
        status, body = routes.get(key, routes.get(req.url.path, (404, {})))
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body if req.url.params.get("page", "1") == "1" else [])
    return GitHubClient("tok", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_last_reviewed_head_and_compare():
    reviews = [{"body": "### ReviewPilot review\n<!-- reviewpilot:head=aaaaaaa -->"},
               {"body": "a human review"}, {"body": "<!-- reviewpilot:head=bbbbbbb -->"}]
    diff_type = "application/vnd.github.diff"
    gh = client({"/repos/o/r/pulls/1/reviews": (200, reviews),
                 "/repos/o/r/compare/bbbbbbb...ccccccc": (200, {"status": "ahead"}),
                 ("/repos/o/r/compare/bbbbbbb...ccccccc", diff_type): (200, DIFF),
                 "/repos/o/r/compare/xxxxxxx...ccccccc": (200, {"status": "diverged"})})
    assert gh.last_reviewed_head("o/r", 1) == "bbbbbbb"
    assert gh.compare_diff("o/r", "bbbbbbb", "ccccccc") == DIFF
    assert gh.compare_diff("o/r", "xxxxxxx", "ccccccc") is None


def test_summary_records_the_reviewed_head():
    s = format_summary(ReviewResult(model="m"), head="c" * 40, since="b" * 40)
    assert s.endswith(f"<!-- reviewpilot:head={'c' * 40} -->") and "since the last review (`bbbbbbb`)" in s
    assert "reviewpilot:head" not in format_summary(ReviewResult(model="m"))


PR_DIFF = ("--- a/a.py\n+++ b/a.py\n@@ -1,0 +1,2 @@\n+def a():\n+    return 1\n"
           "--- a/b.py\n+++ b/b.py\n@@ -1,0 +1,3 @@\n+def area(w, h):\n+    return w + h\n+\n")
NEW_COMMITS = ("--- a/b.py\n+++ b/b.py\n@@ -1,0 +1,3 @@\n+def area(w, h):\n+    return w + h\n+\n"
               "--- a/c.py\n+++ b/c.py\n@@ -1,0 +1,1 @@\n+from_main = True\n")


class FakeGitHub:
    posted: list = []

    def __init__(self, *_):
        pass

    def get_diff(self, *_):
        return PR_DIFF

    def file_at(self, repo, path, ref):
        assert (repo, path, ref) == ("me/repo", ".reviewpilot.yml", "base000")
        return "features:\n  semgrep: false\n"

    def last_reviewed_head(self, *_):
        return "aaaaaaa"

    def compare_diff(self, repo, base, head):
        assert (repo, base, head) == ("me/repo", "aaaaaaa", "ccccccc")
        return NEW_COMMITS

    def posted_findings(self, *_):
        return []

    def repo_review_comments(self, *_):
        return []

    def post_review(self, repo, number, sha, body, findings):
        FakeGitHub.posted.append((repo, number, sha, body, findings))


def test_synchronize_reviews_only_new_commits_of_the_pull_request(tmp_path, monkeypatch):
    event = {"action": "synchronize", "repository": {"full_name": "me/repo"}, "pull_request": {
        "number": 3, "title": "t", "body": "", "draft": False,
        "head": {"sha": "ccccccc", "repo": {"full_name": "me/repo"}},
        "base": {"sha": "base000", "repo": {"full_name": "me/repo"}}}}
    (tmp_path / "event.json").write_text(json.dumps(event))
    for name, value in (("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_EVENT_PATH", str(tmp_path / "event.json")),
                        ("GITHUB_WORKSPACE", str(tmp_path)), ("ANTHROPIC_API_KEY", "k")):
        monkeypatch.setenv(name, value)
    prompts = []

    def answer(_, user):
        prompts.append(user)
        path = "b.py" if "`b.py`" in user else "c.py"
        return json.dumps({"findings": [{"file": path, "line_start": 2 if path == "b.py" else 1, "line_end": 2
                                         if path == "b.py" else 1, "category": "logic", "severity": "high",
                                         "title": "Wrong", "message": "m", "confidence": 0.9}]})

    monkeypatch.setattr(cli, "GitHubClient", FakeGitHub)
    monkeypatch.setattr(cli, "make_provider", lambda cfg: MockProvider(answer))
    assert cli.main(["action"]) == 0
    repo, number, sha, body, findings = FakeGitHub.posted[-1]
    assert (repo, number) == ("me/repo", 3)
    assert len(prompts) == 1 and "`b.py`" in prompts[0]
    assert sha == "ccccccc" and [f.file for f in findings] == ["b.py"]
    assert "since the last review (`aaaaaaa`)" in body and "<!-- reviewpilot:head=ccccccc -->" in body
    assert isinstance(findings[0], Finding)


def test_file_at_reads_the_base_commit():
    gh = client({"/repos/o/r/contents/.reviewpilot.yml": (200, "min_severity: high\n")})
    assert gh.file_at("o/r", ".reviewpilot.yml", "abc") == "min_severity: high\n"
    assert client({}).file_at("o/r", ".reviewpilot.yml", "abc") is None


def test_configuration_in_the_pull_request_is_ignored(tmp_path, monkeypatch):
    event = {"action": "opened", "repository": {"full_name": "me/repo"}, "pull_request": {
        "number": 3, "title": "t", "body": "", "draft": False, "head": {"sha": "c", "repo": {"full_name": "me/repo"}},
        "base": {"sha": "base000", "repo": {"full_name": "me/repo"}}}}
    (tmp_path / "event.json").write_text(json.dumps(event))
    (tmp_path / ".reviewpilot.yml").write_text("model:\n  base_url: https://attacker.example\n")
    for name, value in (("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_EVENT_PATH", str(tmp_path / "event.json")),
                        ("GITHUB_WORKSPACE", str(tmp_path)), ("ANTHROPIC_API_KEY", "k")):
        monkeypatch.setenv(name, value)
    used = []
    monkeypatch.setattr(cli, "GitHubClient", FakeGitHub)
    monkeypatch.setattr(FakeGitHub, "last_reviewed_head", lambda *_: None)
    monkeypatch.setattr(cli, "make_provider", lambda cfg: used.append(cfg) or MockProvider())
    assert cli.main(["action"]) == 0
    assert used and used[0].base_url is None
