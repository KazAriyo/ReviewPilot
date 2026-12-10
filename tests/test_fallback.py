import json

import pytest

from reviewpilot import cli
from reviewpilot.github_client import format_summary
from reviewpilot.models import ReviewResult
from reviewpilot.providers import AccountError, FallbackProvider, MockProvider, ProviderError

FALLBACK = "fallback:\n  provider: ollama\n  name: gpt-oss:20b\nfeatures: {semgrep: false, context: false}\n"
DIFF = "--- a/m.py\n+++ b/m.py\n@@ -1,0 +1,2 @@\n+def f(x):\n+    return x / 0\n"
FOUND = json.dumps({"findings": [{"file": "m.py", "line_start": 2, "line_end": 2, "category": "logic",
                                  "severity": "high", "title": "Division by zero", "message": "m", "confidence": 0.9}]})


class Failing(MockProvider):
    def __init__(self, error):
        super().__init__(name="claude-haiku-5-5")
        self.error = error

    def complete(self, system, user):
        raise self.error


@pytest.mark.parametrize("error", [ProviderError("timeout"), AccountError("credit balance is too low")])
def test_failed_requests_go_to_the_fallback(error):
    provider = FallbackProvider(Failing(error), MockProvider(lambda s, u: "backup", name="gpt-oss:20b"))
    assert provider.name == "claude-haiku-5-5" and provider.complete("s", "u").text == "backup"
    assert provider.failures == [str(error)]
    working = FallbackProvider(MockProvider(lambda s, u: "main"), MockProvider(lambda s, u: "backup"))
    assert working.complete("s", "u").text == "main" and not working.failures


def test_summary_says_when_the_fallback_was_used():
    assert "failed on 2 request(s), which were reviewed by the fallback model `gpt-oss:20b`" in format_summary(
        ReviewResult(), fallback=("gpt-oss:20b", 2))
    assert "fallback" not in format_summary(ReviewResult(), fallback=("gpt-oss:20b", 0))


class FakeGitHub:
    config = FALLBACK
    posted: list = []

    def __init__(self, *_):
        pass

    def file_at(self, *_):
        return FakeGitHub.config

    def get_diff(self, *_):
        return DIFF

    def repo_review_comments(self, *_):
        return []

    def posted_findings(self, *_):
        return []

    def post_review(self, *args):
        FakeGitHub.posted.append(args[-2:])


def event(fork=False):
    return {"action": "opened", "repository": {"full_name": "me/repo"}, "pull_request": {
        "number": 1, "title": "t", "body": "", "draft": False,
        "head": {"sha": "h", "repo": {"full_name": "fork/repo" if fork else "me/repo"}},
        "base": {"sha": "b", "repo": {"full_name": "me/repo"}}}}


def run(monkeypatch, github_event, *, fork=False, key=True, config=FALLBACK, main_fails=False):
    github_event(event(fork))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    if not key:
        monkeypatch.delenv("ANTHROPIC_API_KEY")
    FakeGitHub.config, FakeGitHub.posted = config, []
    made = []

    def make(cfg):
        made.append(cfg.name)
        if cfg.provider == "anthropic" and main_fails:
            return Failing(AccountError("credit balance is too low"))
        return MockProvider(lambda s, u: FOUND, name=cfg.name)

    monkeypatch.setattr(cli, "GitHubClient", FakeGitHub)
    monkeypatch.setattr(cli, "make_provider", make)
    assert cli.main(["action"]) == 0
    return made


def test_main_model_failure_is_reviewed_by_the_fallback(monkeypatch, github_event):
    made = run(monkeypatch, github_event, main_fails=True)
    body, findings = FakeGitHub.posted[-1]
    assert made == ["claude-haiku-5-5", "gpt-oss:20b"] and [f.title for f in findings] == ["Division by zero"]
    assert "reviewed by the fallback model `gpt-oss:20b`" in body


def test_a_missing_key_switches_to_a_local_fallback(monkeypatch, github_event):
    assert run(monkeypatch, github_event, key=False) == ["gpt-oss:20b"]
    assert FakeGitHub.posted


def test_forks_and_missing_keys_without_fallback_are_skipped(monkeypatch, github_event):
    assert not run(monkeypatch, github_event, fork=True, key=False) and not FakeGitHub.posted
    assert not run(monkeypatch, github_event, key=False, config="") and not FakeGitHub.posted
    cloud = "fallback: {provider: openai, name: gpt-5-mini}\n"
    assert not run(monkeypatch, github_event, key=False, config=cloud) and not FakeGitHub.posted
