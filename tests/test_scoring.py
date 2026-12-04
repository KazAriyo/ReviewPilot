import shutil

import pytest

from reviewpilot.eval.benchmark import Case, Defect, load_benchmark
from reviewpilot.eval.runner import run_baseline, summarise
from reviewpilot.eval.scoring import _key, aggregate, bootstrap_ci, mcnemar_exact, score_case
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
    assert not score_case(CASE, [F(16)]).detected["d1"]          # 6 lines away > 5
    assert score_case(CASE, [F(15)]).detected["d1"]              # exactly 5 lines away
    assert not score_case(CASE, [F(10, "logic")]).detected["d1"]  # wrong category
    assert score_case(CASE, [F(10, "logic")], strict_category=False).detected["d1"]


def test_adjudicated_valid_finding_excluded_from_precision():
    extra = F(50, "quality", title="real but unseeded")
    s = score_case(CASE, [extra], adjudications={_key(extra): "valid"})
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
    cases = load_benchmark(cases_dir)
    out = tmp_path / "c0.jsonl"
    run_baseline(cases, Config(), out, progress=lambda *_: None)
    s = summarise(out, cases)
    dev = s["conditions"]["C0|semgrep+pylint|run1"]["D1-dev"]
    # static tools find the security and quality examples but not the logic bugs
    assert dev["by_category"]["security"]["detected"] >= 3
    assert dev["by_category"]["logic"]["detected"] == 0
