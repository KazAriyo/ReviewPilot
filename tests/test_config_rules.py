import json

from reviewpilot.chunker import make_units
from reviewpilot.config import Config, parse_config
from reviewpilot.diff import parse_unified_diff
from reviewpilot.pipeline import Reviewer
from reviewpilot.prompt import build_review_prompt
from reviewpilot.providers import MockProvider

DIFF = "--- a/m.py\n+++ b/m.py\n@@ -1,0 +1,3 @@\n+def f(x):\n+    y = x\n+    return x / 0\n"


def test_file_filters_follow_extensions_and_ignore_paths():
    cfg = parse_config("ignore_paths: ['legacy/**']\ninclude_extensions: ['.py', '.pyi']\n")
    assert cfg.wants_file("app/a.py") and cfg.wants_file("app/a.pyi")
    assert not cfg.wants_file("legacy/old.py") and not cfg.wants_file("app/readme.md")
    assert not Config().wants_file("app/migrations/0001_initial.py")
    assert parse_config(None) == Config() and parse_config("") == Config()


def test_team_rules_are_trusted_instructions_outside_the_untrusted_fences():
    unit = make_units(parse_unified_diff(DIFF), 6000)[0]
    prompt = build_review_prompt(unit, custom_rules=["Money values must use Decimal, never float."], nonce="n")
    head, _, fenced = prompt.user.partition("<<<UNTRUSTED")
    assert "(from the repository maintainers, trusted):\n- Money values must use Decimal, never float." in head
    assert "Decimal" not in fenced


def test_configured_team_rules_reach_every_review():
    users = []
    cfg = parse_config("custom_rules: ['Every public function needs type hints.']\nfeatures: {semgrep: false}\n")
    Reviewer(cfg, MockProvider(lambda s, u: users.append(u) or json.dumps({"findings": []}))).review_diff(DIFF)
    assert users and "- Every public function needs type hints." in users[0]


def item(line, title):
    return {"file": "m.py", "line_start": line, "line_end": line, "category": "logic", "severity": "high",
            "title": title, "message": "m", "confidence": 0.9}


def test_verifier_removes_findings_it_rejects():
    answers = iter([json.dumps({"findings": [item(3, "Division by zero"), item(2, "Unused variable")]}),
                    json.dumps({"verdicts": [{"index": 0, "keep": True},
                                             {"index": 1, "keep": False, "reason": "y is harmless"}]})])
    cfg = parse_config("features: {semgrep: false, verify: true}\n")
    result = Reviewer(cfg, MockProvider(lambda s, u: next(answers))).review_diff(DIFF)
    assert [f.title for f in result.findings] == ["Division by zero"]
    assert result.dropped[0]["reason"] == "verifier_rejected" and result.usage.calls == 2
    unclear = iter([json.dumps({"findings": [item(3, "Division by zero")]}), "no verdicts"])
    kept = Reviewer(cfg, MockProvider(lambda s, u: next(unclear))).review_diff(DIFF)
    assert [f.title for f in kept.findings] == ["Division by zero"]
