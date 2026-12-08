from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from reproduce import load_runs
from witness_analysis import wilson
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import finding_key, score_case
from reviewpilot.models import Finding, WitnessOutcome

NOT_WITNESSED = "not behavioural"


def share(k: int, n: int) -> dict:
    return {"k": k, "n": n, "rate": round(k / n, 3) if n else None, "wilson95": wilson(k, n)}


def classify_findings(records: list[dict], cases: dict, adjudications: dict, exclude: set[str]) -> list[dict]:
    rows = []
    for rec in records:
        if rec.get("condition") != "C6" or "error" in rec or rec["case_id"] in exclude:
            continue
        case, findings = cases[rec["case_id"]], [Finding.model_validate(f) for f in rec.get("findings", [])]
        verdicts, oracle = adjudications.get(case.id, {}), {o["index"]: o["on_fixed"] for o in rec.get("oracle", [])}
        scored = score_case(case, findings, adjudications=verdicts)
        tp, fp = {finding_key(f) for f in scored.tp_findings}, {finding_key(f) for f in scored.false_positives}
        needs_judge = any(d.confirm for d in case.defects)
        for i, f in enumerate(findings):
            key = finding_key(f)
            verdict = verdicts.get(key)
            if not case.defects:
                status = "clean change"
            elif key in tp and (not needs_judge or verdict == "correct"):
                status = "correct"
            elif verdict == "wrong_reason":
                status = "wrong reason"
            elif key in fp:
                status = "no defect near"
            else:
                status = "other"
            rows.append({"case": case.id, "set": case.set, "run": rec.get("run"), "category": f.category.value,
                         "witness": f.witness.value if f.witness else NOT_WITNESSED, "status": status,
                         "on_fixed": oracle.get(i), "file": f.file, "line": f.line_start,
                         "title": f.title, "message": f.message,
                         "test": f.witness_test or ""})
    return rows


def summarise(rows: list[dict], real: set[str]) -> dict:
    out: dict = {}
    false_rows = [r for r in rows if r["status"] in ("clean change", "wrong reason", "no defect near")]
    by_status = defaultdict(lambda: [0, 0])
    for r in false_rows:
        if r["witness"] == NOT_WITNESSED:
            continue
        by_status[r["status"]][0] += r["witness"] == "witnessed"
        by_status[r["status"]][1] += 1
    out["false_witness_by_kind"] = {k: share(*v) for k, v in sorted(by_status.items())}
    by_set = defaultdict(lambda: [0, 0])
    for r in false_rows:
        if r["witness"] != NOT_WITNESSED:
            by_set[r["set"]][0] += r["witness"] == "witnessed"
            by_set[r["set"]][1] += 1
    out["false_witness_by_set"] = {k: share(*v) for k, v in sorted(by_set.items())}
    precision = {}
    for outcome in ("witnessed", "broken", "refuted", "timeout", NOT_WITNESSED):
        group = [r for r in rows if r["set"] in real and r["witness"] == outcome and r["status"] != "other"]
        precision[outcome] = share(sum(r["status"] == "correct" for r in group), len(group))
    out["real_bug_precision_by_witness_outcome"] = precision
    confirmed = [r for r in rows if r["set"] in real and r["status"] == "correct" and r["witness"] == "witnessed"
                 and r["on_fixed"]]
    out["validity_of_witnesses_on_confirmed_findings"] = share(
        sum(r["on_fixed"] == WitnessOutcome.REFUTED.value for r in confirmed), len(confirmed))
    wrong = [r for r in rows if r["set"] in real and r["status"] in ("wrong reason", "no defect near")
             and r["witness"] == "witnessed" and r["on_fixed"]]
    out["witnesses_on_false_findings_that_pass_on_fix"] = share(
        sum(r["on_fixed"] == WitnessOutcome.REFUTED.value for r in wrong), len(wrong))
    out["counts"] = dict(Counter(f"{r['status']} / {r['witness']}" for r in rows).most_common())
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Exploratory analysis of witness-gated review (not pre-registered)")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--bench", type=Path, default=Path(__file__).resolve().parents[1] / "benchmark" / "cases")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--real", default="D5")
    ap.add_argument("--exclude", type=Path)
    ap.add_argument("--sample", type=Path, help="write a random sample of false witnessed findings (seed 2026)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    records, adjudications = load_runs(args.runs)
    rows = classify_findings([r for r in records if r.get("model") == args.model],
                             {c.id: c for c in load_benchmark(args.bench)}, adjudications,
                             set(args.exclude.read_text(encoding="utf-8").split()) if args.exclude else set())
    if args.sample:
        false_witnessed = [r for r in rows if r["witness"] == "witnessed"
                           and r["status"] in ("clean change", "wrong reason", "no defect near")]
        sample = random.Random(2026).sample(false_witnessed, min(40, len(false_witnessed)))
        args.sample.write_text("".join(json.dumps(r) + "\n" for r in sample), encoding="utf-8")
    report = json.dumps(summarise(rows, set(args.real.split(","))), indent=1)
    print(report)
    if args.out is not None:
        args.out.write_text(report, encoding="utf-8")


main()
