import json

import httpx
import pytest

from reviewpilot import cli
from reviewpilot.config import Config, ModelConfig
from reviewpilot.eval.benchmark import Case
from reviewpilot.eval.runner import run_llm_condition
from reviewpilot.github_client import (GitHubClient, already_posted, comment_payload, format_comment, format_summary,
                                       split_tiers)
from reviewpilot.models import Finding, ReviewResult, Severity
from reviewpilot.providers import AccountError, AnthropicProvider, OpenAICompatibleProvider, ProviderError


def _finding(**kw):
    base = {"file": "a.py", "line_start": 3, "line_end": 5, "category": "security", "title": "SQLi", "message": "m",
            "suggestion": "use params", "cwe": "CWE-89", "confidence": 0.9}
    base.update(kw)
    return Finding(**base)


def test_comment_payload_multiline_and_single_line():
    p = comment_payload(_finding())
    assert p["line"] == 5 and p["start_line"] == 3 and p["side"] == "RIGHT"
    assert "CWE-89" in p["body"] and "Suggested fix" in p["body"]
    assert "start_line" not in comment_payload(_finding(line_start=4, line_end=4))


def test_summary_never_approves_and_counts():
    r = ReviewResult(findings=[_finding(), _finding(category="logic")], model="m")
    s = format_summary(r)
    assert "| 1 | 1 | 0 |" in s and "No issues" not in s
    assert "No issues found" in format_summary(ReviewResult(model="m", units_reviewed=1))


def test_post_review_uses_comment_event_and_falls_back_on_422():
    sent = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        sent.append(body)
        if len(sent) == 1:
            return httpx.Response(422, json={"message": "line could not be resolved"})
        return httpx.Response(200, json={"id": 1})

    gh = GitHubClient("tok", client=httpx.Client(transport=httpx.MockTransport(handler)))
    gh.post_review("o/r", 1, "sha", "summary", [_finding()])
    assert all(b["event"] == "COMMENT" for b in sent)
    assert "comments" in sent[0] and "comments" not in sent[1] and "a.py:3" in sent[1]["body"]


def test_anthropic_request_shape_usage_and_cost(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k-test")
    captured = {}

    def handler(req):
        captured["headers"] = req.headers
        captured["body"] = json.loads(req.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": '{"findings": []}'}],
                                         "usage": {"input_tokens": 10_000, "output_tokens": 1_000}})

    p = AnthropicProvider(ModelConfig(provider="anthropic", name="claude-haiku-5-5"),
                          client=httpx.Client(transport=httpx.MockTransport(handler)))
    c = p.complete("sys", "user")
    assert captured["headers"]["x-api-key"] == "k-test"
    assert captured["body"]["system"] == "sys" and "temperature" not in captured["body"]
    assert c.usage.cost_usd == pytest.approx(0.0015)


def test_openai_compatible_and_retry(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k2")
    monkeypatch.setattr("time.sleep", lambda *_: None)
    calls = []

    def handler(req):
        calls.append(req)
        if len(calls) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 2}})

    p = OpenAICompatibleProvider(ModelConfig(provider="openai", name="gpt-5-mini"),
                                 client=httpx.Client(transport=httpx.MockTransport(handler)))
    c = p.complete("s", "u")
    assert len(calls) == 2 and str(calls[1].url).endswith("/v1/chat/completions")
    assert calls[1].headers["authorization"] == "Bearer k2"
    assert "max_completion_tokens" in json.loads(calls[1].content)
    assert c.usage.input_tokens == 5


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ProviderError):
        OpenAICompatibleProvider(ModelConfig(provider="gemini", name="gemini-3.8-flash")).complete("s", "u")


def test_action_skips_fork_pr_without_secret(tmp_path, monkeypatch):
    event = {"repository": {"full_name": "me/repo"}, "pull_request": {
        "number": 3, "title": "t", "body": "", "draft": False,
        "head": {"sha": "abc", "repo": {"full_name": "attacker/repo"}},
        "base": {"sha": "base", "repo": {"full_name": "me/repo"}}}}
    path = tmp_path / "event.json"
    path.write_text(json.dumps(event))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(GitHubClient, "file_at", lambda *_: None)
    monkeypatch.setattr(GitHubClient, "get_diff", lambda *_: pytest.fail("a fork must not be reviewed"))
    assert cli.main(["action"]) == 0


def test_action_ignores_pull_request_target(monkeypatch):
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request_target")
    assert cli.main(["action"]) == 0


def test_temperature_sent_only_when_configured(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return httpx.Response(200, json={"content": [], "usage": {}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    AnthropicProvider(ModelConfig(name="m", temperature=0.2), client=client).complete("s", "u")
    assert bodies[-1]["temperature"] == 0.2


def test_posted_findings_are_not_repeated():
    existing = [
        {"path": "a.py", "start_line": 3, "line": 5, "body": format_comment(_finding()),
         "user": {"type": "Bot", "login": "github-actions[bot]"}},
        {"path": "a.py", "line": 9, "body": "a human comment"},
        {"path": "a.py", "line": 20, "body": format_comment(_finding()), "user": {"type": "User", "login": "author"}},
    ]

    def handler(req):
        page = int(req.url.params.get("page", 1))
        return httpx.Response(200, json=existing if page == 1 else [])

    gh = GitHubClient("tok", client=httpx.Client(transport=httpx.MockTransport(handler)))
    posted = gh.posted_findings("o/r", 1)
    assert posted == [("a.py", "security", 3, 5, "SQLi")]
    assert already_posted(_finding(title="Reworded", line_start=5, line_end=7), posted)
    assert not already_posted(_finding(line_start=9, line_end=9), posted)
    assert not already_posted(_finding(category="logic"), posted)
    assert "not repeated: 1." in format_summary(ReviewResult(findings=[_finding()], model="m"), repeated=1)


def test_low_severity_notes_go_to_the_summary_only():
    low, high = _finding(severity="low", title="Minor"), _finding(severity="high", title="Major")
    inline, notes = split_tiers([low, high], Severity.MEDIUM)
    assert inline == [high] and notes == [low]
    s = format_summary(ReviewResult(findings=[low, high], model="m"), notes=notes)
    assert "1 lower-severity note(s)" in s and "`a.py:3` **Minor**" in s
    assert "lower-severity" not in format_summary(ReviewResult(findings=[high], model="m"))
    unsure = _finding(severity="high", confidence=0.4, title="Unsure")
    assert split_tiers([unsure, high], Severity.MEDIUM, 0.6) == ([high], [unsure])


def test_account_problems_stop_the_run(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    credit = {"type": "error", "error": {"type": "invalid_request_error",
                                         "message": "Your credit balance is too low to access the Anthropic API."}}
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(400, json=credit)))
    provider = AnthropicProvider(ModelConfig(name="claude-haiku-5-5"), client=client)
    with pytest.raises(AccountError):
        provider.complete("s", "u")
    bad = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(400, json={"error": "bad field"})))
    with pytest.raises(ProviderError) as other:
        AnthropicProvider(ModelConfig(name="m"), client=bad).complete("s", "u")
    assert not isinstance(other.value, AccountError)

    case_dir = tmp_path / "case"
    (case_dir / "repo").mkdir(parents=True)
    (case_dir / "repo" / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (case_dir / "change.diff").write_text("diff --git a/a.py b/a.py\n--- /dev/null\n+++ b/a.py\n@@ -0,0 +1,2 @@\n"
                                          "+def f():\n+    return 1\n", encoding="utf-8")
    cfg = Config()
    cfg.features.semgrep = False
    out = tmp_path / "res.jsonl"
    with pytest.raises(AccountError):
        run_llm_condition([Case(id="a1", set="D6", path=case_dir)], cfg, provider, "C3", 1, out,
                          progress=lambda m: None)
    assert not out.exists()


def test_an_evaluation_can_raise_the_output_limit(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr("reviewpilot.cli.make_provider", lambda cfg: seen.append(cfg.max_output_tokens))
    monkeypatch.setattr("reviewpilot.cli.run_llm_condition", lambda *a, **k: None)
    args = ["eval", "run", "--bench", str(tmp_path), "--condition", "C3", "--out", str(tmp_path / "r.jsonl")]
    assert cli.main(args) == 0 and cli.main([*args, "--max-output-tokens", "16000"]) == 0
    assert seen == [4000, 16000]
