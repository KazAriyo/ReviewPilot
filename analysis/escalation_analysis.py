from __future__ import annotations

import argparse
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from common import emit
from reproduce import load_runs
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import finding_key, holm, location_matches, mcnemar_exact, score_case
from reviewpilot.models import Finding, Severity

SEED = 2053
DRAWS = 4000
MARGIN = 0.05
RUNS = 3
INLINE = (Severity.MEDIUM, Severity.HIGH)
INLINE_CONFIDENCE = 0.6
ROOT = Path(__file__).resolve().parents[1]
CONFIRMED, DEFECTS, TP, SCORED, FP, REVIEWS, CONFIRMED_IN, TP_IN, SCORED_IN = range(9)


def is_inline(f: Finding) -> bool:
    return f.severity in INLINE and f.confidence >= INLINE_CONFIDENCE


def score(records: list[dict], cases: dict, adjudications: dict) -> dict:
    cells: dict = defaultdict(lambda: defaultdict(lambda: [0] * 9))
    for rec in records:
        case = cases[rec["case_id"]]
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        verdicts = adjudications.get(case.id, {})
        every = score_case(case, findings, adjudications=verdicts)
        shown = score_case(case, [f for f in findings if is_inline(f)], adjudications=verdicts)
        values = (sum(every.confirmed.values()), every.n_defects, len(every.tp_findings),
                  len(every.tp_findings) + len(every.false_positives), len(every.false_positives), 1,
                  sum(shown.confirmed.values()), len(shown.tp_findings),
                  len(shown.tp_findings) + len(shown.false_positives))
        cell = cells[rec["condition"]][case.id]
        for i, value in enumerate(values):
            cell[i] += value
    return cells


def ratio(values, num: int, den: int) -> float | None:
    total = sum(v[den] for v in values)
    return sum(v[num] for v in values) / total if total else None


def paired_difference(a: dict, b: dict, num: int, den: int, rng: random.Random) -> tuple[float, list[float], list]:
    ids = sorted(set(a) & set(b))
    point = ratio([b[i] for i in ids], num, den) - ratio([a[i] for i in ids], num, den)
    draws = []
    for _ in range(DRAWS):
        sample = [rng.choice(ids) for _ in ids]
        x, y = ratio([a[i] for i in sample], num, den), ratio([b[i] for i in sample], num, den)
        if x is not None and y is not None:
            draws.append(y - x)
    draws.sort()
    ci = [round(draws[int(0.025 * len(draws))], 3), round(draws[int(0.975 * len(draws)) - 1], 3)]
    return round(point, 3), ci, draws


def compare(base: dict, other: dict, rng: random.Random) -> dict:
    out = {}
    for name, num, den in (("recall", CONFIRMED, DEFECTS), ("recall_inline", CONFIRMED_IN, DEFECTS),
                           ("precision_inline", TP_IN, SCORED_IN)):
        point, ci, draws = paired_difference(base, other, num, den, rng)
        out[name] = {"difference": point, "ci95": ci,
                     "p_superior": round(sum(d <= 0 for d in draws) / len(draws), 4),
                     "p_noninferior": round(sum(d <= -MARGIN for d in draws) / len(draws), 4)}
    return out


def summary(cells: dict) -> dict:
    ids = list(cells)

    def share(num: int, den: int) -> float | None:
        total = sum(cells[i][den] for i in ids)
        return round(sum(cells[i][num] for i in ids) / total, 3) if total else None
    return {"real_recall": share(CONFIRMED, DEFECTS), "real_recall_inline": share(CONFIRMED_IN, DEFECTS),
            "real_precision_all": share(TP, SCORED), "real_precision_inline": share(TP_IN, SCORED_IN)}


def failed(record: dict) -> bool:
    return "error" in record or bool(record.get("units_not_escalated"))


def problems(records: list[dict], cases: dict, adjudications: dict, expected: set[str],
             baseline: str = "C3") -> list[str]:
    found = []
    for arm in (baseline, f"{baseline}e"):
        runs = Counter(r["case_id"] for r in records if r["condition"] == arm)
        short = sorted(i for i in expected if runs[i] != RUNS)
        extra = sorted(set(runs) - expected)
        if short:
            found.append(f"{arm}: {len(short)} case(s) without exactly {RUNS} reviews, such as {short[0]}")
        if extra:
            found.append(f"{arm}: {len(extra)} case(s) outside the registered list, such as {extra[0]}")
    unjudged = {(r["case_id"], finding_key(f)) for r in records if r["case_id"] in expected
                for f in map(Finding.model_validate, r.get("findings", []))
                if any(d.confirm for d in location_matches(cases[r["case_id"]], f))
                and finding_key(f) not in adjudications.get(r["case_id"], {})}
    if unjudged:
        found.append(f"{len(unjudged)} comment(s) without a judge verdict, such as {min(unjudged)}")
    return found


def majority(records: list[dict], cases: dict, adjudications: dict, condition: str) -> dict[str, bool]:
    votes = defaultdict(list)
    for r in records:
        if r["condition"] == condition:
            case = cases[r["case_id"]]
            scored = score_case(case, [Finding.model_validate(f) for f in r.get("findings", [])],
                                adjudications=adjudications.get(case.id, {}))
            for defect, hit in scored.confirmed.items():
                votes[f"{case.id}/{defect}"].append(hit)
    return {k: sum(v) * 2 > len(v) for k, v in votes.items()}


def analyse(records: list[dict], cases: dict, adjudications: dict, real: set[str], seen: set[str],
            baseline: str = "C3") -> dict:
    arm = f"{baseline}e"
    records = [r for r in records if r["case_id"] not in seen and cases[r["case_id"]].set in real]
    cells = score(records, cases, adjudications)
    base, other = cells[baseline], cells[arm]
    block = compare(base, other, random.Random(SEED))
    runs = [r for r in records if r["condition"] == arm]
    units = sum(r.get("units_reviewed", 0) for r in runs)
    tests = {"H16_recall_up": block["recall"]["p_superior"],
             "H17_inline_precision_noninferior": block["precision_inline"]["p_noninferior"]}
    adjusted = holm(tests)
    return {"left_out": len(seen), "cases": len(other), "versus_" + baseline: block,
            "summary": summary(other), "baseline_summary": summary(base),
            "mcnemar_majority": mcnemar_exact(majority(records, cases, adjudications, baseline),
                                              majority(records, cases, adjudications, arm)),
            "unread_reviews": sum(bool(r.get("unread")) for r in records),
            "units_escalated_share": round(sum(r.get("units_escalated", 0) for r in runs) / units, 3)
            if units else None,
            "hypotheses": {k: {"p": p, "p_holm": adjusted[k], "supported": adjusted[k] < 0.05}
                           for k, p in tests.items()}}


def main() -> None:
    ap = argparse.ArgumentParser(description="Pre-registered escalation test: C3e against C3 (H16, H17)")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--run", nargs="+", help="use only these run folders")
    ap.add_argument("--bench", type=Path, default=ROOT / "benchmark" / "cases")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--real", default="D5,D6")
    ap.add_argument("--seen", type=Path, default=ROOT / "benchmark" / "escalation_seen.txt",
                    help="cases left out because the rule was chosen on them")
    ap.add_argument("--cases", type=Path, default=ROOT / "benchmark" / "escalation_test.txt",
                    help="the registered test cases; every one must have three judged reviews in each arm")
    ap.add_argument("--rehearsal", action="store_true", help="report problems but carry on; never for the test")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(args.bench)}
    seen = set(args.seen.read_text(encoding="utf-8").split())
    expected = set(args.cases.read_text(encoding="utf-8").split())
    records, adjudications = load_runs(args.runs, set(args.run) if args.run else None)
    records = [r for r in records if r.get("model") == args.model and not failed(r)
               and r.get("condition") in ("C3", "C3e")]
    found = problems(records, cases, adjudications, expected)
    for problem in found:
        print(f"problem: {problem}", file=sys.stderr)
    if found and not args.rehearsal:
        raise SystemExit("The test is incomplete or includes other cases; nothing was computed.")
    records = [r for r in records if r["case_id"] in expected]
    emit(analyse(records, cases, adjudications, set(args.real.split(",")), seen), args.out)


if __name__ == "__main__":
    main()
