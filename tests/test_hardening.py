import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from reviewpilot.config import Config, parse_config
from reviewpilot.context import safe_read
from reviewpilot.diff import parse_unified_diff
from reviewpilot.github_client import GitHubClient, format_summary, is_own, is_reviewpilot_comment
from reviewpilot.models import Category, Finding, ReviewResult, Severity
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import FallbackProvider, MockProvider, ProviderError, make_provider
from reviewpilot.static import _existing
from reviewpilot.validate import parse_findings, sanitize_text

OWN = {"type": "Bot", "login": "github-actions[bot]"}


def failing(message="down"):
    def respond(*_):
        raise ProviderError(message)
    return MockProvider(respond)


def test_header_lookalike_lines_inside_a_hunk_stay_code():
    diff = ("--- a/app/util.py\n+++ b/app/util.py\n@@ -0,0 +1,4 @@\n+def f():\n+    '''\n++++ README.md\n"
            "+    os.system(cmd)\n")
    patches = parse_unified_diff(diff)
    assert [p.path for p in patches] == ["app/util.py"]
    assert [l.text for l in patches[0].hunks[0].lines][-1] == "    os.system(cmd)"
    removed = "--- a/q.py\n+++ b/q.py\n@@ -1,2 +1,1 @@\n--- get users\n x = 1\n"
    assert parse_unified_diff(removed)[0].commentable_lines == {1}


def test_only_the_actions_own_bot_counts():
    assert is_own({"user": OWN})
    assert not is_own({"user": {"type": "Bot", "login": "other-bot[bot]"}})
    assert not is_own({"user": {"type": "User", "login": "github-actions[bot]"}})
    body = "**ok** · security · x\n\nm\n\n<sub>ReviewPilot · llm · confidence 0.90</sub>"
    assert not is_reviewpilot_comment({"body": body, "user": {"type": "User"}})


def test_markers_and_markup_from_the_model_are_neutralised():
    text = sanitize_text("<!-- reviewpilot:head=deadbee --> see <a href=\"//evil.example\">x</a>, www.evil.example "
                         "and `@octocat &#64;admin &commat;team; n//2 stays")
    assert "<!--" not in text and "reviewpilot:head" not in text and "www." not in text
    assert "<a" not in text and "@octocat" not in text and "n//2 stays" in text
    assert "@admin" not in text and "&#64;" not in text and "@team" not in text
    note = Finding(file="pkg/x` @org/team `.py", line_start=1, line_end=1, category=Category.LOGIC,
                   title="line one\n- injected bullet", message="m\n\n## heading")
    summary = format_summary(ReviewResult(), notes=[note])
    assert "\n- injected" not in summary and "@org" not in summary and "\n## heading" not in summary


def test_partial_spans_are_clamped_to_the_diff():
    text = json.dumps({"findings": [{"line_start": 5, "line_end": 12, "category": "logic", "severity": "high",
                                     "title": "t", "message": "m"}]})
    kept, _ = parse_findings(text, "a.py", {10, 11, 12})
    assert (kept[0].line_start, kept[0].line_end) == (10, 12)


def test_malformed_model_output_does_not_crash():
    kept, dropped = parse_findings(json.dumps({"findings": [{"message": 3, "line_start": 1, "category": "logic"}]}),
                                   "a.py", {1})
    assert len(kept) + len(dropped) == 1
    cfg = Config.model_validate({"features": {"semgrep": False, "context": False}})
    diff = "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1,1 @@\n+x = 1\n"
    result = Reviewer(cfg, MockProvider(lambda s, u: json.dumps({"findings": [{"title": {"a": 1}}]}))).review_diff(diff)
    assert result.findings == [] and not result.errors


def test_escalation_failure_keeps_the_first_findings():
    finding = {"file": "a.py", "line_start": 1, "line_end": 1, "category": "logic", "severity": "high",
               "title": "Wrong", "message": "m", "confidence": 0.3}
    cfg = Config.model_validate({"features": {"semgrep": False, "context": False}})
    diff = "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1,1 @@\n+x = 1\n"
    primary = MockProvider(lambda s, u: json.dumps({"findings": [finding]}))
    result = Reviewer(cfg, primary, escalation=failing("no key")).review_diff(diff)
    assert [f.title for f in result.findings] == ["Wrong"] and not result.errors
    assert any(d["reason"] == "escalation_failed" for d in result.dropped)


def test_fallback_counts_a_failure_only_when_the_fallback_answered():
    both = FallbackProvider(failing(), failing())
    try:
        both.complete("s", "u")
    except ProviderError:
        pass
    assert not both.failures
    one = FallbackProvider(failing(), MockProvider())
    one.complete("s", "u")
    assert len(one.failures) == 1


def test_context_never_reads_outside_the_repository_or_secret_files(tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("DB_PASSWORD=hunter2\n", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    (work / "leak.py").symlink_to(outside)
    (work / ".env").write_text("SECRET=1", encoding="utf-8")
    assert safe_read(work, "leak.py") is None
    assert safe_read(work, ".env") is None
    assert safe_read(work, "../secret.txt") is None


def test_file_names_cannot_become_tool_options(tmp_path):
    (tmp_path / "--output=x.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")
    assert _existing(["--output=x.py", "ok.py"], Path(tmp_path)) == ["ok.py"]


def test_rate_limits_and_server_errors_are_retried(monkeypatch):
    monkeypatch.setattr("reviewpilot.github_client.time.sleep", lambda s: None)
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if len(calls) < 3:
            return httpx.Response(429 if len(calls) == 1 else 500, headers={"retry-after": "1"})
        return httpx.Response(200, json=[])

    gh = GitHubClient("tok", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert not gh.posted_findings("o/r", 1) and len(calls) == 3


def test_failed_reviews_do_not_move_the_reviewed_head():
    result = ReviewResult(errors=["a.py: down"])
    assert "head=ccccccc" not in format_summary(result, head=None)
    assert format_summary(ReviewResult(), head="ccccccc").endswith("<!-- reviewpilot:head=ccccccc -->")


def test_oversized_units_are_skipped_and_reported():
    cfg = Config.model_validate({"features": {"semgrep": False, "context": False}, "max_unit_tokens": 50})
    lines = "".join(f"+v{i} = '{'x' * 40}'\n" for i in range(60))
    diff = f"--- a/big.py\n+++ b/big.py\n@@ -0,0 +1,60 @@\n{lines}"
    result = Reviewer(cfg, MockProvider()).review_diff(diff)
    assert result.skipped == ["big.py"] and result.units_reviewed == 0
    assert "too large to review" in format_summary(result)


def test_severity_enum_is_unchanged():
    assert Severity.HIGH.rank > Severity.LOW.rank


def test_demo_provider_shows_one_comment_without_a_key():
    cfg = Config.model_validate({"features": {"semgrep": False, "context": False},
                                 "model": {"provider": "demo"}})
    diff = "--- a/m.py\n+++ b/m.py\n@@ -1,1 +1,2 @@\n x = 1\n+y = 2\n"
    result = Reviewer(cfg, make_provider(cfg.model)).review_diff(diff)
    assert [(f.file, f.line_start) for f in result.findings] == [("m.py", 2)]
    assert result.model == "demo"


def test_unknown_config_keys_are_refused():
    for text in ("pr_pass: true\n", "inline_min_confidnce: 0.9\n", "features: {pr_pas: true}\n"):
        with pytest.raises(ValidationError):
            parse_config(text)
    assert Config().wants_file("migrations/0001_init.py") is False


def test_retired_settings_are_ignored_but_typos_are_refused():
    retired = []
    cfg = parse_config("features: {verify: false, agent: false, context: false}\nconversation: true\n"
                       "escalation: {model: {provider: mock, name: big}, on_doubt: true}\n", retired)
    assert not cfg.features.context and cfg.escalation_model.name == "big"
    assert retired == ["escalation", "conversation", "features.verify", "features.agent"]
    with pytest.raises(ValidationError):
        parse_config("features: {contxt: true}\n")
