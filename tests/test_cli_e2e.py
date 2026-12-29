import json
import shutil

import pytest

from reviewpilot import cli
from reviewpilot import results as store


@pytest.mark.skipif(shutil.which("semgrep") is None, reason="semgrep not installed")
def test_eval_baseline_run_and_score_end_to_end(cases_dir, tmp_path, capsys):
    out = tmp_path / "res.jsonl"
    assert cli.main(["eval", "baseline", "--bench", str(cases_dir), "--sets", "D1-dev", "--out", str(out)]) == 0
    assert cli.main(["eval", "run", "--bench", str(cases_dir), "--sets", "D1-dev", "--out", str(out),
                     "--condition", "C3", "--runs", "2", "--provider", "mock", "--model", "mock"]) == 0
    summary = tmp_path / "s.json"
    assert cli.main(["eval", "score", "--bench", str(cases_dir), "--sets", "D1-dev", "--out", str(out),
                     "--json", str(summary)]) == 0
    s = json.loads(summary.read_text())
    assert {"C0|semgrep+pylint|run1", "C3|mock|run1", "C3|mock|run2"} <= set(s["conditions"])
    assert s["stability"]["C3|mock"] == 1.0
    assert s["stability"]["C0|semgrep+pylint"] is None
    assert any("C0|semgrep+pylint vs C3|mock" in k for k in s["mcnemar"])
    recs = list(store.read(out))
    assert all("price_snapshot" in r for r in recs)
    assert "| C0 |" in capsys.readouterr().out
    tmpl = tmp_path / "adj.yaml"
    assert cli.main(["eval", "score", "--bench", str(cases_dir), "--sets", "D1-dev", "--out", str(out),
                     "--dump-unmatched", str(tmpl)]) == 0
    assert tmpl.exists()


def test_review_command_prints_json(cases_dir, capsys):
    assert cli.main(["review", "--diff", str(cases_dir / "ex-sec-sqli" / "change.diff"),
                     "--repo", str(cases_dir / "ex-sec-sqli" / "repo"), "--provider", "mock", "--condition", "C2"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["units_reviewed"] == 1 and out["condition"] == "C2"


def test_make_diff_command(tmp_path, capsys):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "x.py").write_text("x = 1\n")
    (tmp_path / "b" / "x.py").write_text("x = 2\n")
    cli.main(["eval", "make-diff", str(tmp_path / "a"), str(tmp_path / "b")])
    assert "+x = 2" in capsys.readouterr().out


def test_eval_run_shards_split_the_cases(cases_dir, tmp_path):
    ids = []
    for k in (1, 2):
        out = tmp_path / f"s{k}.jsonl"
        assert cli.main(["eval", "run", "--bench", str(cases_dir), "--sets", "D1-dev", "--out", str(out),
                         "--condition", "C1", "--runs", "1", "--provider", "mock", "--model", "mock",
                         "--shard", f"{k}/2", "--timeout", "5", "--reasoning-effort", "low",
                         "--max-output-tokens", "16000"]) == 0
        ids.append({r["case_id"] for r in store.read(out)})
    assert ids[0] and ids[1] and not ids[0] & ids[1]


def test_eval_run_only_and_skip_filter_cases(cases_dir, tmp_path):
    keep = tmp_path / "keep.txt"
    keep.write_text("ex-logic-page\nex-sec-sqli\n", encoding="utf-8")
    drop = tmp_path / "drop.txt"
    drop.write_text("ex-sec-sqli\n", encoding="utf-8")
    out = tmp_path / "f.jsonl"
    assert cli.main(["eval", "run", "--bench", str(cases_dir), "--sets", "D1-dev", "--out", str(out),
                     "--condition", "C1", "--runs", "1", "--provider", "mock", "--model", "mock",
                     "--only", str(keep), "--skip", str(drop)]) == 0
    assert [r["case_id"] for r in store.read(out)] == ["ex-logic-page"]


def test_review_explains_a_missing_diff_file(capsys):
    assert cli.main(["review", "--diff", "no-such.diff", "--provider", "demo"]) == 2
    assert "git diff > change.diff" in capsys.readouterr().err
