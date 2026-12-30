import json

import pytest

from reviewpilot import cli
from reviewpilot.config import Config
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import AccountError, ProviderError

DIFF = "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1,2 @@\n+def half(x):\n+    return x / 2\n"


class Down:
    name = "down"

    def __init__(self, error=ProviderError("HTTP 529")):
        self.error = error

    def complete(self, system, user):
        raise self.error


class FakeGitHub:
    def __init__(self):
        self.reviews = []

    def get_diff(self, repo, number):
        return DIFF

    def posted_findings(self, repo, number):
        return []

    def post_review(self, repo, number, head, summary, findings):
        self.reviews.append((summary, findings))


def event():
    return {"action": "opened", "repository": {"full_name": "a/b"},
            "pull_request": {"number": 1, "title": "t", "body": "", "head": {"sha": "f" * 40}}}


def test_an_outage_is_reported_on_the_pull_request_and_does_not_fail_the_check(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "make_provider", lambda cfg: Down())
    gh = FakeGitHub()
    args = cli.build_parser().parse_args(["action"])
    args.results = None
    assert cli.review_pull_request(event(), Config(), gh, tmp_path, args) == 0
    summary, findings = gh.reviews[0]
    assert "could not be reviewed" in summary and "No issues found" not in summary and findings == []
    assert "reviewpilot:head" not in summary


def test_an_account_problem_still_fails_the_check(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "make_provider", lambda cfg: Down(AccountError("credit balance is too low")))
    args = cli.build_parser().parse_args(["action"])
    args.results = None
    with pytest.raises(AccountError):
        cli.review_pull_request(event(), Config(), FakeGitHub(), tmp_path, args)


def test_an_evaluation_still_counts_an_outage_as_a_failed_review():
    with pytest.raises(ProviderError):
        Reviewer(Config(), Down(), strict=True).review_diff(DIFF)


def test_a_local_review_can_be_read_as_it_would_look_on_github(tmp_path, capsys):
    (tmp_path / "c.diff").write_text(DIFF)
    args = ["review", "--diff", str(tmp_path / "c.diff"), "--provider", "demo"]
    assert cli.main([*args, "--format", "markdown"]) == 0
    text = capsys.readouterr().out
    assert "### ReviewPilot review" in text and "`a.py:1`" in text and "Demo comment" in text
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["findings"]


def test_the_version_can_be_shown(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["--version"])
    assert stop.value.code == 0 and capsys.readouterr().out.startswith("reviewpilot 0.")
