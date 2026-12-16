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


def config():
    cfg = Config()
    cfg.features.semgrep = False
    cfg.features.context = False
    return cfg


def run(cfg, cheap, strong, diff):
    calls = []
    strong_provider = MockProvider(lambda s, u: calls.append(u) or strong(s, u), name="strong")
    result = Reviewer(cfg, MockProvider(cheap, name="cheap"), escalation=strong_provider).review_diff(diff)
    return result, len(calls)


def test_confident_findings_are_not_escalated():
    for first in (finding(), finding("security")):
        result, calls = run(config(), reply(first), reply(), SMALL)
        assert calls == 0 and result.units_escalated == 0 and len(result.findings) == 1


def test_doubt_is_escalated_and_both_reviews_are_kept():
    result, calls = run(config(), reply(finding(confidence=0.4)), reply(finding(title="Second issue", line=2)), SMALL)
    assert calls == 1 and result.units_escalated == 1 and result.usage.calls == 2
    assert sorted(f.title for f in result.findings) == ["Second issue", "Wrong value"]


def test_silent_review_escalates_only_when_the_change_is_large_enough():
    _, small = run(config(), reply(), reply(), SMALL)
    result, big = run(config(), reply(), reply(finding(line=3)), BIG)
    assert (small, big) == (0, 1)
    assert result.units_escalated == 1 and make_record(result)["units_escalated"] == 1
    assert "units_escalated" not in make_record(run(config(), reply(), reply(), SMALL)[0])


def test_escalation_is_off_by_default_and_uses_sonnet_when_on():
    cfg = config()
    assert Reviewer(cfg, MockProvider()).escalation is None
    cfg.features = CONDITIONS["C3e"].model_copy()
    assert Reviewer(cfg, MockProvider()).escalation.name == "claude-sonnet-5-5"
    cfg.escalation_model = ModelConfig(provider="mock", name="other")
    assert Reviewer(cfg, MockProvider()).escalation.name == "other"
