from __future__ import annotations

import argparse
import random
import re
import statistics
from pathlib import Path

from common import emit
from escalation_analysis import DEFECTS, ROOT, compare, failed, majority, problems, score, summary
from reproduce import load_runs
from simulate_escalation import code_lines, escalates, findings
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import mcnemar_exact
from reviewpilot.validate import dedupe

SEED = 2053
CUTOFF = "2026-11-01"
RULE = (False, True, 4, "union")
BASE, OTHER = "claude-haiku-5-5", "claude-opus-5-6"


def fixed_on(case) -> str:
    return re.search(r"committed (\d{4}-\d{2}-\d{2})", " ".join(case.source.split())).group(1)


def block(records: list[dict], cases: dict, adjudications: dict, ids: set[str]) -> dict:
    rows = [{**r, "condition": r["model"]} for r in records if r["case_id"] in ids]
    cells = score(rows, cases, adjudications)
    result = {"cases": len(ids), BASE: summary(cells[BASE]), OTHER: summary(cells[OTHER]),
              "difference": compare(cells[BASE], cells[OTHER], random.Random(SEED))}
    base, other = (majority(rows, cases, adjudications, m) for m in (BASE, OTHER))
    result["majority"] = mcnemar_exact(base, other)
    result["found_by_neither"] = sum(not base[k] and not other[k] for k in base)
    assert all(cells[m][i][DEFECTS] for m in (BASE, OTHER) for i in ids)
    return result


def running_cost(records: list[dict]) -> dict:
    out = {}
    for model in (BASE, OTHER):
        rows = [r for r in records if r["model"] == model]
        out[model] = {"reviews": len(rows), "runs": len({r["run"] for r in rows}),
                      "cost_mean": round(statistics.mean(r["usage"]["cost_usd"] for r in rows), 5),
                      "seconds_median": round(statistics.median(r["wall_time_s"] for r in rows), 1),
                      "silent": sum(not r["findings"] for r in rows),
                      "unread": sum(bool(r.get("unread")) for r in rows)}
    return out


def escalated(records: list[dict], cases: dict, adjudications: dict, ids: set[str]) -> dict:
    strong = {r["case_id"]: r for r in records if r["model"] == OTHER}
    sent, cost, merged = 0, 0.0, []
    cheap = [r for r in records if r["model"] == BASE]
    for r in cheap:
        first = findings(r)
        kept = first
        cost += r["usage"]["cost_usd"]
        if escalates(RULE, first, code_lines(cases[r["case_id"]].diff)):
            kept = dedupe(first + findings(strong[r["case_id"]]))
            cost += strong[r["case_id"]]["usage"]["cost_usd"]
            sent += 1
        merged.append({**r, "model": OTHER, "findings": [f.model_dump(mode="json") for f in kept]})
    result = block(cheap + merged, cases, adjudications, ids)
    return {"summary": result[OTHER], "gain_over_haiku": result["difference"], "escalated": round(sent / len(cheap), 3),
            "cost_mean": round(cost / len(cheap), 5)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Exploratory comparison of Claude Opus 5.6 with Haiku 5.5 (C3)")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--run", nargs="+", help="use only these run folders")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(ROOT / "benchmark" / "cases")}
    ids = set((ROOT / "benchmark" / "escalation_test.txt").read_text(encoding="utf-8").split())
    records, adjudications = load_runs(args.runs, set(args.run) if args.run else None)
    records = [r for r in records if r["case_id"] in ids and r.get("condition") == "C3" and not failed(r)
               and r["model"] in (BASE, OTHER)]
    unjudged = [p for p in problems(records, cases, adjudications, ids) if "verdict" in p]
    if unjudged:
        raise SystemExit(unjudged[0])
    late = {i for i in ids if fixed_on(cases[i]) >= CUTOFF}
    emit({"all": block(records, cases, adjudications, ids),
          "fixed_before_november": block(records, cases, adjudications, ids - late),
          "fixed_from_november": block(records, cases, adjudications, late),
          "running": running_cost(records),
          "simulated_escalation_to_opus": escalated(records, cases, adjudications, ids)}, args.out)


if __name__ == "__main__":
    main()
