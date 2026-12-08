import json

import httpx

from reviewpilot.chunker import ReviewUnit
from reviewpilot.diff import FilePatch
from reviewpilot.config import CONDITIONS, Features, ModelConfig, tune_model
from reviewpilot.prompt import DELIBERATE, SYSTEM_PROMPT, WRITTEN_ANALYSIS, build_review_prompt
from reviewpilot.providers import AnthropicProvider
from reviewpilot.validate import parse_findings


def test_conditions_separate_thinking_from_the_deliberate_prompt():
    assert CONDITIONS["C7a"].think == "medium" and not CONDITIONS["C7a"].deliberate
    assert CONDITIONS["C7b"].deliberate and CONDITIONS["C7b"].think is None
    assert CONDITIONS["C7"].deliberate and CONDITIONS["C7"].think == "medium"
    assert all(CONDITIONS[c].context and CONDITIONS[c].semgrep for c in ("C7", "C7a", "C7b"))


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
