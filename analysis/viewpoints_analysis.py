from __future__ import annotations

import argparse
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

import escalation_analysis as escalation
from common import emit
from escalation_analysis import (CONFIRMED, CONFIRMED_IN, DEFECTS, ROOT, SCORED_IN, TP_IN, failed, majority,
                                 paired_difference, summary)
from reproduce import load_runs
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import finding_key, holm, location_matches, mcnemar_exact, score_case
from reviewpilot.github_client import split_tiers
from reviewpilot.models import Finding, Severity

SEED = 2089
MARGIN = 0.05
ONE, VIEWS, ESCALATED, LARGE = "one review", "three viewpoints", "escalation to Sonnet", "Opus 5.6"
ARMS = {ONE: ("claude-haiku-5-5", "C3", 3), VIEWS: ("claude-haiku-5-5", "C10", 3),
        ESCALATED: ("claude-haiku-5-5", "C3e", 1), LARGE: ("claude-opus-5-6", "C3", 1)}


def findings(record: dict) -> list[Finding]:
    return [Finding.model_validate(f) for f in record["findings"]]


def on_the_code(found: list[Finding]) -> list[Finding]:
    return split_tiers(found, Severity.MEDIUM, escalation.INLINE_CONFIDENCE)[0]


def cells(records: list[dict], cases: dict, verdicts: dict) -> dict[str, dict[str, list[int]]]:
    out: dict = {arm: {} for arm in ARMS}
    for r in records:
        case = cases[r["case_id"]]
        given = verdicts.get(case.id, {})
        every = score_case(case, findings(r), adjudications=given)
        shown = score_case(case, on_the_code(findings(r)), adjudications=given)
        values = (sum(every.confirmed.values()), every.n_defects, len(every.tp_findings),
                  len(every.tp_findings) + len(every.false_positives), len(every.false_positives), 1,
                  sum(shown.confirmed.values()), len(shown.tp_findings),
                  len(shown.tp_findings) + len(shown.false_positives))
        cell = out[r["arm"]].setdefault(case.id, [0] * len(values))
        for i, value in enumerate(values):
            cell[i] += value
    return out


def labelled(records: list[dict]) -> list[dict]:
    names = {(model, condition): arm for arm, (model, condition, _) in ARMS.items()}
    return [{**r, "arm": names[r.get("model"), r.get("condition")]} for r in records
            if (r.get("model"), r.get("condition")) in names and not failed(r)]


def problems(records: list[dict], cases: dict, verdicts: dict, expected: set[str]) -> list[str]:
    found = []
    for arm, (_, _, runs) in ARMS.items():
        count = Counter(r["case_id"] for r in records if r["arm"] == arm)
        wrong = sorted(i for i in expected | set(count) if count[i] != runs * (i in expected))
        if wrong:
            found.append(f"{arm}: {len(wrong)} case(s) without exactly {runs} review(s), such as {wrong[0]}")
    unjudged = {(r["case_id"], finding_key(f)) for r in records if r["case_id"] in expected for f in findings(r)
                if any(d.confirm for d in location_matches(cases[r["case_id"]], f))
                and finding_key(f) not in verdicts.get(r["case_id"], {})}
    if unjudged:
        found.append(f"{len(unjudged)} comment(s) without a judge verdict, such as {min(unjudged)}")
    return found


def compare(table: dict, base: str, num: int, den: int, margin: float = 0.0) -> dict:
    point, ci, draws = paired_difference(table[base], table[VIEWS], num, den, random.Random(SEED))
    return {"difference": point, "ci95": ci, "p": round(sum(d <= -margin for d in draws) / len(draws), 4)}


def analyse(records: list[dict], cases: dict, verdicts: dict) -> dict:
    table = cells(records, cases, verdicts)
    tests = {"H18 finds more than one review": compare(table, ONE, CONFIRMED, DEFECTS),
             "H19 comments on the code stay as precise": compare(table, ONE, TP_IN, SCORED_IN, MARGIN),
             "H20 finds more than escalation": compare(table, ESCALATED, CONFIRMED, DEFECTS),
             "H21 finds more than Opus 5.6": compare(table, LARGE, CONFIRMED, DEFECTS)}
    adjusted = holm({name: t["p"] for name, t in tests.items()})
    votes = {arm: majority([{**r, "condition": arm} for r in records if r["arm"] == arm], cases, verdicts, arm)
             for arm in ARMS}
    rows = {arm: [r for r in records if r["arm"] == arm] for arm in ARMS}
    return {
        "bugs": len(table[VIEWS]),
        "arms": {arm: {**summary(table[arm]), "reviews": len(rows[arm]),
                       "cost": round(statistics.mean(r["usage"]["cost_usd"] for r in rows[arm]), 5),
                       "seconds": round(statistics.median(r["wall_time_s"] for r in rows[arm]), 1),
                       "wrong_comments_on_code": round(sum(c[SCORED_IN] - c[TP_IN] for c in table[arm].values())
                                                       / len(rows[arm]), 3)} for arm in ARMS},
        "hypotheses": {name: {**t, "p_holm": adjusted[name], "supported": adjusted[name] < 0.05}
                       for name, t in tests.items()},
        "on_the_code": {base: compare(table, base, CONFIRMED_IN, DEFECTS) for base in ARMS if base != VIEWS},
        "mcnemar": {base: mcnemar_exact(votes[base], votes[VIEWS]) for base in ARMS if base != VIEWS},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Pre-registered test of three viewpoints (H18 to H21)")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--run", nargs="+", help="use only these run folders")
    ap.add_argument("--cases", type=Path, default=ROOT / "benchmark" / "viewpoints_test.txt")
    ap.add_argument("--rehearsal", action="store_true", help="report problems but carry on; never for the test")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(ROOT / "benchmark" / "cases")}
    expected = set(args.cases.read_text(encoding="utf-8").split())
    records, verdicts = load_runs(args.runs, set(args.run) if args.run else None)
    records = [r for r in labelled(records) if r["case_id"] in expected or not args.rehearsal]
    found = problems(records, cases, verdicts, expected)
    for problem in found:
        print(f"problem: {problem}", file=sys.stderr)
    if found and not args.rehearsal:
        raise SystemExit("The test is incomplete or includes other cases; nothing was computed.")
    emit(analyse(records, cases, verdicts), args.out)


if __name__ == "__main__":
    main()
