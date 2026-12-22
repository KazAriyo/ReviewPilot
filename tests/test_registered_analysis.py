import importlib
import json
import sys

import pytest
import yaml

from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import finding_key
from reviewpilot.models import Finding

from .conftest import ROOT

sys.path.insert(0, str(ROOT / "analysis"))
escalation_analysis = importlib.import_module("escalation_analysis")
reproduce = importlib.import_module("reproduce")
simulate_escalation = importlib.import_module("simulate_escalation")

IDS = sorted((ROOT / "benchmark" / "escalation_test.txt").read_text(encoding="utf-8").split())


@pytest.fixture(name="cases", scope="module")
def _cases():
    return {c.id: c for c in load_benchmark(ROOT / "benchmark" / "cases", ["D5", "D6"])}


def records(cases, ids, arms=("C3", "C3e"), runs=(1, 2, 3)):
    out, verdicts = [], {}
    for case_id in ids:
        d = cases[case_id].defects[0]
        found = {"file": d.file, "line_start": d.line_start, "line_end": d.line_start, "category": "logic",
                 "severity": "high", "title": "Wrong", "message": "m", "confidence": 0.9}
        verdicts[case_id] = {finding_key(Finding.model_validate(found)): "correct"}
        for arm in arms:
            out += [{"case_id": case_id, "condition": arm, "run": r, "model": "claude-haiku-5-5",
                     "findings": [found] if arm == "C3e" or r == 1 else []} for r in runs]
    return out, verdicts


def test_the_registered_list_is_the_107_unused_bugs(cases):
    seen = set((ROOT / "benchmark" / "escalation_seen.txt").read_text(encoding="utf-8").split())
    sets = [cases[i].set for i in IDS]
    assert len(IDS) == 107 and sets.count("D5") == 58 and sets.count("D6") == 49 and not seen & set(IDS)


def test_the_test_refuses_missing_extra_or_unjudged_reviews(cases):
    rows, verdicts = records(cases, IDS)
    assert not escalation_analysis.problems(rows, cases, verdicts, set(IDS))
    assert "without exactly 3" in escalation_analysis.problems(rows[1:], cases, verdicts, set(IDS))[0]
    extra, _ = records(cases, [next(i for i in cases if i not in IDS)])
    assert "outside the registered list" in escalation_analysis.problems(rows + extra, cases, verdicts, set(IDS))[0]
    verdicts.pop(IDS[0])
    assert "without a judge verdict" in escalation_analysis.problems(rows, cases, verdicts, set(IDS))[0]
    assert escalation_analysis.failed({"units_not_escalated": 1}) and escalation_analysis.failed({"error": "x"})


def test_the_command_stops_on_an_incomplete_test(cases, tmp_path, monkeypatch):
    rows, verdicts = records(cases, IDS[:2])
    run = tmp_path / "runs" / "1"
    run.mkdir(parents=True)
    (run / "eval.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    (run / "adjudications.yaml").write_text(yaml.safe_dump(verdicts), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["escalation_analysis.py", str(tmp_path / "runs")])
    with pytest.raises(SystemExit, match="incomplete"):
        escalation_analysis.main()
    few = tmp_path / "few.txt"
    few.write_text("\n".join(IDS[:2]), encoding="utf-8")
    out = tmp_path / "out.json"
    monkeypatch.setattr(sys, "argv", ["x", str(tmp_path / "runs"), "--cases", str(few), "--out", str(out)])
    escalation_analysis.main()
    assert json.loads(out.read_text())["mcnemar_majority"]["only_b"] == 2


def test_a_bug_seen_twice_counts_once_in_the_interval():
    def row(found):
        return [{"defects": 1, "all": (0, 0, found)}]
    base = {(c, f"b{i}"): row(0) for c in ("C1", "C3") for i in range(30)}
    other = {k: row(1) if k[1] in ("b0", "b1", "b2") else row(0) for k in base}
    result = simulate_escalation.gain(base, other, list(base), "all")
    assert result["gain"] == 0.1 and result["bugs"] == 30 and result["bugs_that_changed"] == 3
    assert result["ci95"][0] == 0.0


def test_printed_shares_are_rounded_once():
    assert [reproduce.two_decimals(x) for x in (28 / 102, 31 / 39, 0.375, 0.975, None)] \
        == ["0.27", "0.79", "0.38", "0.98", ""]
