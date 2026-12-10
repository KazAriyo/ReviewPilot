import json
import sys

import pytest

from reviewpilot import results as store
from reviewpilot.models import Finding, ReviewResult, Usage

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


def write(path, escalated):
    finding = Finding(file="a.py", line_start=1, line_end=1, category="logic", title="t", message="m")
    for i, up in enumerate(escalated):
        result = ReviewResult(findings=[finding], model="m", condition="C3", units_reviewed=1, units_escalated=up,
                              usage=Usage(input_tokens=10, output_tokens=5, cost_usd=0.001), wall_time_s=2.0 + i)
        store.append(path, store.make_record(result, case_id=f"c{i}"))


def run(tmp_path, monkeypatch, escalated):
    path = tmp_path / "eval.jsonl"
    write(path, escalated)
    monkeypatch.setattr(sys, "argv", ["app.py", "--results", str(path), "--bench", str(tmp_path / "none")])
    return AppTest.from_file("../dashboard/app.py", default_timeout=60).run()


def test_dashboard_shows_reviews_and_escalation(tmp_path, monkeypatch):
    at = run(tmp_path, monkeypatch, [1, 0, 0, 0])
    assert not at.exception
    assert dict((m.label, m.value) for m in at.metric)["Reviews"] == "4"
    assert any("25% of reviews were escalated" in c.value for c in at.caption)
    quiet = run(tmp_path / "b", monkeypatch, [0, 0])
    assert not quiet.exception and not any("escalated" in c.value for c in quiet.caption)
    assert json.loads((tmp_path / "eval.jsonl").read_text().splitlines()[0])["units_escalated"] == 1
