import json

from reviewpilot.config import CONDITIONS, Config, ModelConfig
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import MockProvider
from reviewpilot.results import make_record

SMALL = "--- a/m.py\n+++ b/m.py\n@@ -1,0 +1,2 @@\n+def f(x):\n+    return x\n"
BIG = "--- a/m.py\n+++ b/m.py\n@@ -1,0 +1,14 @@\n" + "".join(f"+v{i} = {i}\n" for i in range(14))


def finding(category="logic", confidence=0.9, line=1, title="Wrong value"):
    return {"file": "m.py", "line_start": line, "line_end": line, "category": category, "severity": "high",
            "title": title, "message": "The value is wrong.", "confidence": confidence}


def reply(*items):
    return lambda s, u: json.dumps({"findings": list(items)})


def config(**rule):
    cfg = Config()
    cfg.features.semgrep = False
    cfg.features.context = False
    for k, v in rule.items():
        setattr(cfg.escalation, k, v)
    return cfg


def run(cfg, cheap, strong, diff):
    calls = []
    strong_provider = MockProvider(lambda s, u: calls.append(u) or strong(s, u), name="strong")
    result = Reviewer(cfg, MockProvider(cheap, name="cheap"), escalation=strong_provider).review_diff(diff)
    return result, len(calls)


def test_confident_logic_finding_is_not_escalated():
    result, calls = run(config(on_security=True), reply(finding()), reply(), SMALL)
    assert calls == 0 and result.units_escalated == 0 and len(result.findings) == 1


def test_security_and_doubt_are_escalated_and_replaced():
    for first in (finding("security"), finding(confidence=0.4)):
        result, calls = run(config(on_security=True, mode="replace"), reply(first),
                            reply(finding(title="Stronger view", line=2)), SMALL)
        assert calls == 1 and result.units_escalated == 1
        assert [f.title for f in result.findings] == ["Stronger view"]


def test_union_keeps_both_reviews():
    result, _ = run(config(mode="union"), reply(finding(confidence=0.4)),
                    reply(finding(title="Second issue", line=2)), SMALL)
    assert sorted(f.title for f in result.findings) == ["Second issue", "Wrong value"]


def test_silent_review_escalates_only_when_the_change_is_large_enough():
    _, small = run(config(), reply(), reply(), SMALL)
    result, big = run(config(), reply(), reply(finding(line=3)), BIG)
    _, off = run(config(silent_min_lines=0), reply(), reply(), BIG)
    assert (small, big, off) == (0, 1, 0)
    assert result.units_escalated == 1 and make_record(result)["units_escalated"] == 1
    assert "units_escalated" not in make_record(run(config(), reply(), reply(), SMALL)[0])


def test_escalation_cost_is_added_and_switched_off_without_a_model():
    result, _ = run(config(on_security=True), reply(finding("security")), reply(), SMALL)
    assert result.usage.calls == 2
    assert run(config(), reply(finding("security")), reply(), SMALL)[1] == 0
    cfg = config()
    assert Reviewer(cfg, MockProvider()).escalation is None
    cfg.escalation.model = ModelConfig(provider="mock", name="claude-sonnet-5-5")
    assert Reviewer(cfg, MockProvider()).escalation.name == "claude-sonnet-5-5"


def test_escalating_conditions_use_sonnet_unless_configured():
    cfg = config()
    cfg.features = CONDITIONS["C3e"].model_copy()
    assert Reviewer(cfg, MockProvider()).escalation.name == "claude-sonnet-5-5"
    assert CONDITIONS["C8"].related_tests and CONDITIONS["C8"].history and CONDITIONS["C8"].rich_context
