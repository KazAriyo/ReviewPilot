import sys
from pathlib import Path

import pytest

from reviewpilot import results as store
from reviewpilot.eval import overview
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.models import Finding, ReviewResult, Usage

DATA = Path(__file__).resolve().parents[1] / "dashboard" / "data"


def write(path, escalated):
    finding = Finding(file="a.py", line_start=1, line_end=1, category="logic", title="t", message="m")
    for i, up in enumerate(escalated):
        result = ReviewResult(findings=[finding], model="m", condition="C3", units_reviewed=1, units_escalated=up,
                              usage=Usage(input_tokens=10, output_tokens=5, cost_usd=0.001), wall_time_s=2.0 + i)
        store.append(path, store.make_record(result, repo="me/repo", pr=i))


def open_dashboard(monkeypatch, *args):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setattr(sys, "argv", ["app.py", *args])
    return testing.AppTest.from_file("../dashboard/app.py", default_timeout=120).run()


def test_dashboard_reads_live_review_records(tmp_path, monkeypatch):
    write(tmp_path / "live.jsonl", [1, 0, 0, 0])
    at = open_dashboard(monkeypatch, "--results", str(tmp_path / "live.jsonl"), "--bench", str(tmp_path / "none"))
    assert not at.exception
    assert {m.label: m.value for m in at.metric}["Reviews"] == "4"
    assert any("25% of reviews were escalated" in c.value for c in at.caption)


def test_dashboard_opens_on_the_main_evaluation(monkeypatch):
    at = open_dashboard(monkeypatch)
    shown = {m.label: m.value for m in at.metric}
    assert not at.exception
    assert (shown["Reviews"], shown["Planted defects found"], shown["Real bugs found"]) == ("3,359", "94%", "31%")


def test_published_headline_results_do_not_drift(cases_dir):
    records = list(store.read(DATA / "main-evaluation.jsonl.gz"))
    rows = overview.review_rows(records, load_benchmark(cases_dir), DATA / "main-verdicts.yaml")
    table = {(s["configuration"], s["set"]): s for s in overview.scores(rows)}
    expected = {
        ("Claude Haiku 5.5, default", "D1-test"): (0.942, 0.807),
        ("Semgrep + Pylint", "D1-test"): (0.375, 0.600),
        ("Claude Haiku 5.5, default", "D2"): (0.311, None),
        ("Claude Sonnet 5.5, default", "D2"): (0.433, None),
        ("Semgrep + Pylint", "D2"): (0.067, None),
    }
    for key, (recall, precision) in expected.items():
        assert table[key]["recall"] == pytest.approx(recall, abs=0.0006), key
        if precision:
            assert table[key]["precision"] == pytest.approx(precision, abs=0.0006), key


def test_verdict_names_follow_the_scoring_rule(cases_dir):
    case = next(c for c in load_benchmark(cases_dir) if c.id == "s-l01-chunk")
    d = case.defects[0]
    hit = Finding(file=d.file, line_start=d.line_start, line_end=d.line_end, category=d.category, title="hit",
                  message="m", confidence=0.9)
    again = hit.model_copy(update={"title": "again", "confidence": 0.5})
    wrong = hit.model_copy(update={"title": "wrong", "file": "other.py"})
    score, named = overview.verdicts(case, [hit, again, wrong], {})
    assert score.confirmed[d.id]
    assert {k.rsplit(":", 1)[1]: v for k, v in named.items()} == {
        "hit": "Found the defect", "again": "Repeat of a found defect", "wrong": "False alarm"}


def test_speed_and_categories_cover_only_scored_reviews(tmp_path):
    write(tmp_path / "live.jsonl", [0, 0, 0])
    rows = overview.review_rows(list(store.read(tmp_path / "live.jsonl")), [])
    assert not overview.scores(rows) and not overview.categories(rows)
    speed = overview.speed_and_cost(rows)[0]
    assert (speed["reviews"], speed["median_s"], speed["cost_per_defect_usd"]) == (3, 3.0, None)


def test_other_benchmark_files_and_live_reviews_can_be_read(tmp_path, monkeypatch, cases_dir):
    case = next(c for c in load_benchmark(cases_dir) if c.set == "D5")
    d = case.defects[0]
    finding = Finding(file=d.file, line_start=d.line_start, line_end=d.line_end, category="logic", title="Hit",
                      message="Something is wrong here.")
    result = ReviewResult(findings=[finding], model="claude-haiku-5-5", condition="C3e", units_reviewed=1)
    store.append(tmp_path / "d5.jsonl", store.make_record(result, case_id=case.id, set="D5", run=1))
    at = open_dashboard(monkeypatch, "--results", str(tmp_path / "d5.jsonl"))
    assert not at.exception and not any("no benchmark cases" in i.value for i in at.info)
    assert any(overview.SETS["D5"] in str(s.options) for s in at.selectbox)
    write(tmp_path / "live.jsonl", [0])
    at = open_dashboard(monkeypatch, "--results", str(tmp_path / "live.jsonl"))
    assert not at.exception and any("me/repo" in e.label for e in at.expander)


def test_the_study_tab_shows_the_registered_results(monkeypatch):
    at = open_dashboard(monkeypatch)
    assert "Finding more real bugs" in [t.label for t in at.tabs]
    table = next(d.value for d in at.dataframe if "marked" in d.value.columns)
    found = dict(zip(table["reviewer"], table["found"].round()))
    assert found["One review by Haiku"] == 39 and found["Haiku, then Sonnet when unsure"] == 45


def test_other_results_do_not_show_the_published_study(tmp_path, monkeypatch):
    write(tmp_path / "live.jsonl", [0])
    at = open_dashboard(monkeypatch, "--results", str(tmp_path / "live.jsonl"), "--bench", str(tmp_path / "none"))
    assert "Finding more real bugs" not in [t.label for t in at.tabs]
