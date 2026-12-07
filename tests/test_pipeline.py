import json

import pytest

from reviewpilot.agent import ToolBox
from reviewpilot.chunker import make_units
from reviewpilot.config import CONDITIONS, Config
from reviewpilot.context import RepoIndex, build_context, called_names
from reviewpilot.diff import parse_unified_diff
from reviewpilot.eval.benchmark import load_case
from reviewpilot.github_client import format_summary
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import MockProvider, ProviderError
from reviewpilot.results import make_record

from .conftest import findings_json


def _cfg(cond="C1"):
    cfg = Config()
    cfg.features = CONDITIONS[cond].model_copy()
    return cfg


def test_reviewer_returns_validated_findings(simple_diff):
    def responder(_system, user):
        if "app/calc.py" in user:
            return findings_json({"file": "app/calc.py", "line_start": 5, "category": "logic", "severity": "medium",
                                  "title": "Possible ZeroDivisionError", "message": "b can be 0", "confidence": 0.8})
        return findings_json({"file": "app/new.py", "line_start": 2, "category": "security", "severity": "high",
                              "title": "Command injection", "message": "os.system with variable", "cwe": "CWE-78",
                              "confidence": 0.9})

    res = Reviewer(_cfg(), MockProvider(responder)).review_diff(simple_diff, "t", "b")
    assert [(f.file, f.line_start, f.category.value) for f in res.findings] == [
        ("app/calc.py", 5, "logic"), ("app/new.py", 2, "security")]
    assert res.units_reviewed == 2 and res.usage.calls == 2


def test_threshold_and_max_comments(simple_diff):
    resp = findings_json(*[
        {"file": "app/calc.py", "line_start": n, "category": c, "title": f"t{n}{c}", "message": "m",
         "confidence": conf}
        for n, c, conf in [(3, "logic", 0.1), (4, "quality", 0.9), (5, "security", 0.95)]
    ])
    cfg = _cfg()
    cfg.max_comments = 1
    provider = MockProvider(lambda s, u: resp if "calc" in u else '{"findings": []}')
    res = Reviewer(cfg, provider).review_diff(simple_diff)
    assert len(res.findings) == 1 and res.findings[0].category.value == "security"


def test_verification_pass_drops_rejected(simple_diff):
    def responder(system, user):
        if "strict second reviewer" in system:
            return json.dumps({"verdicts": [{"index": 0, "keep": False, "reason": "speculative"}]})
        if "app/calc.py" in user:
            return findings_json({"file": "app/calc.py", "line_start": 5, "category": "logic", "title": "x",
                                  "message": "m"})
        return '{"findings": []}'

    res = Reviewer(_cfg("C4"), MockProvider(responder)).review_diff(simple_diff)
    assert res.findings == []
    assert any(d["reason"] == "verifier_rejected" for d in res.dropped)


def test_context_includes_callee_definition(cases_dir):
    case = load_case(cases_dir / "ex-sec-sqli")
    seen = {}

    def responder(_system, user):
        seen["user"] = user
        return '{"findings": []}'

    Reviewer(_cfg("C2"), MockProvider(responder), repo_root=case.repo).review_diff(case.diff)
    assert "UNTRUSTED CONTEXT" in seen["user"]
    assert "def search_products" in seen["user"]


def test_semgrep_hints_reach_the_prompt(cases_dir):
    case = load_case(cases_dir / "ex-sec-sqli")
    seen = {}
    Reviewer(_cfg("C3"), MockProvider(lambda s, u: seen.setdefault("u", u) and '{"findings": []}'),
             repo_root=case.repo).review_diff(case.diff)
    assert "sql-injection-string-built-query" in seen["u"]


def test_agent_loop_uses_tools_then_answers(cases_dir):
    case = load_case(cases_dir / "ex-logic-none")
    steps = []

    def responder(system, user):
        if "read-only tools" not in system:
            raise AssertionError("agent addendum missing")
        if "TOOL_RESULT" not in user:
            steps.append("tool")
            args = {"path": "shopapp/orders.py", "start_line": 1, "end_line": 5}
            return json.dumps({"tool": "read_file", "args": args})
        steps.append("answer")
        assert "COUPONS" in user
        return findings_json({"file": "shopapp/orders.py", "line_start": 23, "category": "logic",
                              "title": "Missing None check", "message": "unknown coupon", "confidence": 0.9})

    res = Reviewer(_cfg("C5"), MockProvider(responder), repo_root=case.repo).review_diff(case.diff)
    assert steps == ["tool", "answer"]
    assert len(res.findings) == 1 and res.tool_calls == 1


def test_agent_tools_cannot_escape_repo(cases_dir):
    case = load_case(cases_dir / "ex-logic-none")
    (case.repo / ".env").write_text("SECRET=1")
    try:
        tb = ToolBox(case.repo, None)
        assert tb.call("read_file", {"path": "../../../../etc/passwd"}).startswith("error")
        assert tb.call("read_file", {"path": ".env"}).startswith("error")
        assert tb.call("delete_file", {"path": "x"}).startswith("error: unknown tool")
    finally:
        (case.repo / ".env").unlink()


def test_agent_step_budget_is_enforced(cases_dir):
    case = load_case(cases_dir / "ex-logic-none")
    calls = []

    def responder(_system, user):
        calls.append(1)
        if "Tool budget exhausted" in user:
            return '{"findings": []}'
        return json.dumps({"tool": "search_symbol", "args": {"name": "apply_coupon"}})

    cfg = _cfg("C5")
    cfg.agent_max_steps = 3
    res = Reviewer(cfg, MockProvider(responder), repo_root=case.repo).review_diff(case.diff)
    assert len(calls) == 5
    assert res.tool_calls == 3


def test_context_skips_names_defined_in_the_diff_and_ignored_paths(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "app" / "util.py").write_text("def helper(x):\n    return x * 2\n")
    (tmp_path / "fixtures" / "copy.py").write_text("def paginate(items):\n    return items\n")
    main = "from app.util import helper\n\n\ndef paginate(items):\n    return helper(items)\n"
    (tmp_path / "app" / "main.py").write_text(main)
    diff = ("diff --git a/app/main.py b/app/main.py\n--- /dev/null\n+++ b/app/main.py\n@@ -0,0 +1,5 @@\n"
            "+from app.util import helper\n+\n+\n+def paginate(items):\n+    return helper(items)\n")
    unit = make_units(parse_unified_diff(diff), 6000)[0]
    assert called_names(unit) == ["helper"]
    ctx = build_context(unit, RepoIndex(tmp_path, ["fixtures/**"]), 2000)
    assert "def helper" in ctx and "fixtures/copy.py" not in ctx


def test_failed_unit_does_not_stop_the_review(simple_diff):
    def responder(_system, user):
        if "app/new.py" in user:
            raise ProviderError("HTTP 529: overloaded")
        return findings_json({"file": "app/calc.py", "line_start": 5, "category": "logic", "title": "x",
                              "message": "m"})

    res = Reviewer(_cfg(), MockProvider(responder)).review_diff(simple_diff)
    assert [f.file for f in res.findings] == ["app/calc.py"]
    assert len(res.errors) == 1 and "529" in res.errors[0]
    assert "could not be reviewed" in format_summary(res)
    assert "No issues found" not in format_summary(res)
    assert "error" in make_record(res)


def test_every_unit_failing_raises(simple_diff):
    def responder(_system, _user):
        raise ProviderError("HTTP 401: invalid key")

    with pytest.raises(ProviderError):
        Reviewer(_cfg(), MockProvider(responder)).review_diff(simple_diff)
