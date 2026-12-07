import shutil

import pytest

from reviewpilot.eval.benchmark import Case, Defect, load_benchmark
from reviewpilot.eval.runner import run_baseline, summarise
from reviewpilot.eval.scoring import aggregate, finding_key, bootstrap_ci, mcnemar_exact, score_case
from reviewpilot.config import Config
from reviewpilot.models import Finding


def F(line, cat="security", conf=0.5, file="a.py", title="t"):
    return Finding(file=file, line_start=line, line_end=line, category=cat, title=title, message="m", confidence=conf)


CASE = Case(id="c1", set="D1-test", defects=[
    Defect(id="d1", file="a.py", line_start=10, line_end=10, category="security"),
    Defect(id="d2", file="a.py", line_start=30, line_end=31, category="logic"),
])


def test_match_duplicate_and_false_positive():
    s = score_case(CASE, [F(12, conf=0.9), F(10, conf=0.5), F(50, "quality"), F(31, "logic")])
    assert s.detected == {"d1": True, "d2": True}
    assert len(s.tp_findings) == 2 and len(s.duplicates) == 1 and len(s.false_positives) == 1


def test_tolerance_and_category_strictness():
    assert not score_case(CASE, [F(16)]).detected["d1"]
    assert score_case(CASE, [F(15)]).detected["d1"]
    assert not score_case(CASE, [F(10, "logic")]).detected["d1"]
    assert score_case(CASE, [F(10, "logic")], strict_category=False).detected["d1"]


def test_adjudicated_valid_finding_excluded_from_precision():
    extra = F(50, "quality", title="real but unseeded")
    s = score_case(CASE, [extra], adjudications={finding_key(extra): "valid"})
    assert s.valid_unseeded == [extra] and s.false_positives == [] and s.unadjudicated == 0


def test_aggregate_metrics():
    s = score_case(CASE, [F(10), F(50, "quality")])
    m = aggregate([s])
    assert m["overall"].precision == 0.5 and m["overall"].recall == 0.5
    assert m["security"].recall == 1.0 and m["logic"].recall == 0.0 and m["quality"].precision == 0.0


def test_bootstrap_is_deterministic_and_bounded():
    scores = [score_case(CASE, [F(10)]), score_case(CASE, [F(10), F(30, "logic")])]
    lo, hi = bootstrap_ci(scores)
    assert 0 <= lo <= hi <= 1 and bootstrap_ci(scores) == (lo, hi)


def test_mcnemar_exact():
    a = {str(i): True for i in range(10)}
    b = {str(i): i < 2 for i in range(10)}
    r = mcnemar_exact(a, b)
    assert r["only_a"] == 8 and r["only_b"] == 0 and r["p_value"] == pytest.approx(0.0078125)
    assert mcnemar_exact(a, a)["p_value"] == 1.0


@pytest.mark.skipif(shutil.which("semgrep") is None, reason="semgrep not installed")
def test_static_baseline_on_examples(cases_dir, tmp_path):
    cases = load_benchmark(cases_dir, ["D1-dev"])
    out = tmp_path / "c0.jsonl"
    run_baseline(cases, Config(), out, progress=lambda *_: None)
    s = summarise(out, cases)
    dev = s["conditions"]["C0|semgrep+pylint|run1"]["D1-dev"]
    assert dev["by_category"]["security"]["detected"] >= 3
    assert dev["by_category"]["logic"]["detected"] == 0


def test_any_category_defect_matches_any_finding_category():
    case = Case(id="r", set="D2", defects=[Defect(id="d1", file="a.py", line_start=10, line_end=10,
                                                  category="logic", any_category=True)])
    assert score_case(case, [F(10, "quality")]).detected["d1"]


REAL = Case(id="r", set="D2", defects=[Defect(id="d1", file="a.py", line_start=10, line_end=12, category="logic",
                                              any_category=True, confirm=True)])


def test_real_bug_needs_confirmed_diagnosis():
    hit = F(11, "quality", title="Off-by-one in loop")
    s = score_case(REAL, [hit])
    assert s.detected["d1"] and not s.confirmed["d1"] and s.unconfirmed == [hit]
    s = score_case(REAL, [hit], adjudications={finding_key(hit): "correct"})
    assert s.confirmed["d1"] and s.unconfirmed == []
    s = score_case(REAL, [hit], adjudications={finding_key(hit): "wrong_reason"})
    assert not s.detected["d1"] and s.false_positives == [hit]
    m = aggregate([score_case(REAL, [hit], adjudications={finding_key(hit): "correct"})])["overall"]
    assert m.confirmed_recall == 1.0


def test_wrong_reason_then_correct_finding_on_same_bug():
    wrong = F(10, "quality", conf=0.9, title="Naming")
    right = F(11, "logic", conf=0.5, title="Returns stale value")
    s = score_case(REAL, [wrong, right],
                   adjudications={finding_key(wrong): "wrong_reason", finding_key(right): "correct"})
    assert s.confirmed["d1"] and s.false_positives == [wrong] and s.tp_findings == [right]


def test_judge_labels_location_matches_and_agreement(tmp_path):
    import json as _json
    import yaml
    from reviewpilot import results as store
    from reviewpilot.eval.judge import judge_agreement, run_judge
    from reviewpilot.providers import MockProvider

    d = tmp_path / "r"
    (d / "repo").mkdir(parents=True)
    (d / "case.yaml").write_text(yaml.safe_dump({"id": "r", "set": "D2", "defects": [
        {"id": "d1", "file": "a.py", "line_start": 10, "line_end": 12, "category": "logic",
         "any_category": True, "confirm": True}]}))
    (d / "change.diff").write_text("diff --git a/a.py b/a.py\n")
    (d / "fix.diff").write_text("--- a/a.py\n+++ b/a.py\n")
    from reviewpilot.eval.benchmark import load_benchmark
    cases = load_benchmark(tmp_path)
    res = tmp_path / "res.jsonl"
    near, far = F(11, "logic", title="Real cause"), F(90, "logic", title="Elsewhere")
    store.append(res, {"case_id": "r", "findings": [near.model_dump(mode="json"), far.model_dump(mode="json")]})
    prompts = []

    def responder(system, user):
        prompts.append(user)
        return _json.dumps({"verdict": "correct", "reason": "same bug"})

    adj = tmp_path / "adj.yaml"
    assert run_judge(res, cases, MockProvider(responder, name="judge"), adj, progress=lambda *_: None) == 1
    assert "UNTRUSTED FIX" in prompts[0] and "Real cause" in prompts[0]
    assert yaml.safe_load(adj.read_text()) == {"r": {finding_key(near): "correct"}}
    assert run_judge(res, cases, MockProvider(responder), adj, progress=lambda *_: None) == 0
    human = tmp_path / "human.yaml"
    human.write_text(yaml.safe_dump({"r": {finding_key(near): "correct"}}))
    assert judge_agreement(adj, human) == {"n": 1, "agreement": 1.0, "cohen_kappa": 1.0}
