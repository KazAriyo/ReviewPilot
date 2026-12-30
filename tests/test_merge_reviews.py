import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def record(case, run=1, condition="C3", model="m", **more):
    return {"condition": condition, "model": model, "run": run, "case_id": case, "findings": [], **more}


def write(path, *records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return str(path)


def merged(tmp_path, *args):
    out = tmp_path / "out.jsonl"
    subprocess.run([sys.executable, str(ROOT / "benchmark" / "merge_reviews.py"), *args, "--out", str(out)], check=True,
                   capture_output=True)
    return [json.loads(line) for line in out.read_text().splitlines()]


def test_a_stopped_run_continues_where_it_ended(tmp_path):
    earlier = write(tmp_path / "earlier.jsonl", record("a"), record("b", error="HTTP 429"),
                    record("a", condition="C10"))
    assert merged(tmp_path, earlier, "--condition", "C3", "--model", "m") == [record("a")]


def test_a_repeated_review_replaces_only_a_failed_one(tmp_path):
    earlier = write(tmp_path / "earlier.jsonl", record("a", note="first"), record("b", error="HTTP 429"))
    later = write(tmp_path / "later.jsonl", record("a", note="again"), record("b", note="done"), record("a", run=2))
    found = {(r["case_id"], r["run"]): r.get("note") for r in merged(tmp_path, earlier, later)}
    assert found == {("a", 1): "first", ("b", 1): "done", ("a", 2): None}


def test_a_failure_stays_visible_when_nothing_replaced_it(tmp_path):
    only = write(tmp_path / "only.jsonl", record("a", error="HTTP 529"))
    assert "error" in merged(tmp_path, only)[0]
