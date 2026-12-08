import json

import httpx
import pytest

from reviewpilot.chunker import ReviewUnit
from reviewpilot.diff import FilePatch
from reviewpilot.config import CONDITIONS, Config, Features, ModelConfig, tune_model
from reviewpilot.eval.benchmark import Case
from reviewpilot.eval.runner import run_llm_condition
from reviewpilot.prompt import DELIBERATE, SYSTEM_PROMPT, WRITTEN_ANALYSIS, build_review_prompt
from reviewpilot.providers import AccountError, AnthropicProvider, ProviderError
from reviewpilot.validate import parse_findings


def test_conditions_separate_thinking_from_the_deliberate_prompt():
    assert CONDITIONS["C7a"].think == "medium" and not CONDITIONS["C7a"].deliberate
    assert CONDITIONS["C7b"].deliberate and CONDITIONS["C7b"].think is None
    assert CONDITIONS["C7c"].rich_context and not CONDITIONS["C7c"].deliberate and CONDITIONS["C7c"].think is None
    assert CONDITIONS["C7"].deliberate and CONDITIONS["C7"].think == "medium" and CONDITIONS["C7"].rich_context
    assert all(CONDITIONS[c].context and CONDITIONS[c].semgrep for c in ("C7", "C7a", "C7b", "C7c"))
    assert not any(CONDITIONS[c].rich_context for c in ("C3", "C7a", "C7b"))


def test_tune_model_sets_effort_and_room_for_reasoning():
    base = ModelConfig(name="claude-haiku-5-5", temperature=0.0)
    thinking = tune_model(base, Features(think="medium"))
    assert thinking.reasoning_effort == "medium" and thinking.max_output_tokens >= 16000
    assert thinking.timeout_s >= 240 and base.reasoning_effort is None
    written = tune_model(base, Features(deliberate=True))
    assert written.reasoning_effort is None and written.max_output_tokens == 6000
    chosen = tune_model(ModelConfig(reasoning_effort="high"), Features(think="medium"))
    assert chosen.reasoning_effort == "high"
    local = tune_model(ModelConfig(provider="ollama", name="gpt-oss:20b", reasoning_effort="low"),
                       Features(deliberate=True))
    assert local.max_output_tokens == 6000
    assert tune_model(base, Features()) == base


def test_anthropic_adaptive_thinking_request_and_usage(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k-test")
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return httpx.Response(200, json={
            "content": [{"type": "thinking", "thinking": "trace"}, {"type": "text", "text": '{"findings": []}'}],
            "usage": {"input_tokens": 100, "output_tokens": 900, "output_tokens_details": {"thinking_tokens": 800}}})

    cfg = ModelConfig(name="claude-haiku-5-5", temperature=0.0, reasoning_effort="medium")
    c = AnthropicProvider(cfg, client=httpx.Client(transport=httpx.MockTransport(handler))).complete("s", "u")
    assert bodies[0]["thinking"] == {"type": "adaptive"} and bodies[0]["output_config"] == {"effort": "medium"}
    assert "temperature" not in bodies[0]
    assert c.text == '{"findings": []}' and c.usage.thinking_tokens == 800 and c.usage.output_tokens == 900


def test_deliberate_prompt_and_written_analysis():
    unit = ReviewUnit(FilePatch("a.py"))
    plain = build_review_prompt(unit)
    assert plain.system == SYSTEM_PROMPT
    thinking = build_review_prompt(unit, deliberate=True)
    assert DELIBERATE in thinking.system and WRITTEN_ANALYSIS not in thinking.system
    written = build_review_prompt(unit, deliberate=True, written=True)
    assert written.system.endswith(WRITTEN_ANALYSIS)


def test_analysis_field_is_ignored_when_parsing():
    text = json.dumps({"analysis": "walked every branch", "findings": [
        {"file": "a.py", "line_start": 3, "line_end": 3, "category": "logic", "severity": "high", "title": "t",
         "message": "m", "confidence": 0.9}]})
    findings, dropped = parse_findings(text, "a.py", {3})
    assert len(findings) == 1 and not dropped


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
