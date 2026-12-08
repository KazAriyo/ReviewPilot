from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from reproduce import load_runs
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import finding_key, holm, mcnemar_exact, score_case
from reviewpilot.models import Finding, WitnessOutcome
from reviewpilot.witness import gate

SEED = 2026
DRAWS = 4000
MARGIN = 0.05
POLICIES = ("none", "balanced", "strict")
WITNESS_RAN = (WitnessOutcome.WITNESSED, WitnessOutcome.REFUTED)


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if not n:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(centre - half, 3), round(centre + half, 3)]


def kappa(pairs: list[tuple[bool, bool]]) -> float | None:
    n = len(pairs)
    if not n:
        return None
    agree = sum(a == b for a, b in pairs) / n
    pa = sum(a for a, _ in pairs) / n
    pb = sum(b for _, b in pairs) / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    return round((agree - expected) / (1 - expected), 3) if expected < 1 else None


def score_views(records: list[dict], cases: dict, adjudications: dict) -> dict:
    cells: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0, 0, 0])))
    votes: dict = defaultdict(lambda: defaultdict(list))
    for rec in records:
        case = cases[rec["case_id"]]
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        for policy in POLICIES:
            s = score_case(case, gate(findings, policy), adjudications=adjudications.get(case.id, {}))
            cell = cells[policy][case.set][case.id]
            cell[0] += sum(s.confirmed.values())
            cell[1] += s.n_defects
            cell[2] += len(s.tp_findings)
            cell[3] += len(s.tp_findings) + len(s.false_positives)
            cell[4] += len(s.false_positives)
            cell[5] += 1
            for d, hit in s.confirmed.items():
                votes[policy][f"{case.id}/{d}"].append(hit)
    return {"cells": cells, "votes": votes}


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


def witness_outcomes(records: list[dict], cases: dict, adjudications: dict, clean_sets: set[str],
                     real_sets: set[str]) -> dict:
    false_positive_witnessed = [0, 0]
    witnessed_true = [0, 0]
    validity = {True: [0, 0], False: [0, 0]}
    agreement: list[tuple[bool, bool]] = []
    counts: dict[str, int] = defaultdict(int)
    for rec in records:
        case = cases[rec["case_id"]]
        verdicts = adjudications.get(case.id, {})
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        oracle = {o["index"]: o["on_fixed"] for o in rec.get("oracle", [])}
        s = score_case(case, findings, adjudications=verdicts)
        needs_judge = any(d.confirm for d in case.defects)
        true_keys = {finding_key(f) for f in s.tp_findings
                     if not needs_judge or verdicts.get(finding_key(f)) == "correct"}
        fp_keys = {finding_key(f) for f in s.false_positives}
        for i, f in enumerate(findings):
            if f.witness is None:
                continue
            counts[f.witness.value] += 1
            key = finding_key(f)
            witnessed = f.witness == WitnessOutcome.WITNESSED
            if case.set in clean_sets or key in fp_keys:
                false_positive_witnessed[0] += witnessed
                false_positive_witnessed[1] += 1
            if witnessed:
                witnessed_true[0] += key in true_keys
                witnessed_true[1] += 1
                if i in oracle:
                    pair = validity[case.set in real_sets]
                    pair[0] += oracle[i] == WitnessOutcome.REFUTED.value
                    pair[1] += 1
            if f.witness in WITNESS_RAN and verdicts.get(key) in ("correct", "wrong_reason") and case.fix:
                executed = witnessed and oracle.get(i) == WitnessOutcome.REFUTED.value
                agreement.append((verdicts[key] == "correct", executed))
    return {
        "outcome_counts": dict(counts),
        "O4_false_witness_rate": _share(false_positive_witnessed),
        "O4b_witness_precision": _share(witnessed_true),
        "O5_witness_validity": _share(validity[True]),
        "O5_other_sets_descriptive": _share(validity[False]),
        "O6_judge_execution_kappa": {"kappa": kappa(agreement), "n": len(agreement)},
    }


def majority(votes: dict, cases: dict, sets: set[str]) -> dict:
    return {k: sum(v) * 2 > len(v) for k, v in votes.items() if cases[k.rsplit("/", 1)[0]].set in sets}


def _share(pair: list[int]) -> dict:
    k, n = pair
    return {"k": k, "n": n, "rate": round(k / n, 3) if n else None, "wilson95": wilson(k, n)}


def analyse(records: list[dict], cases: dict, adjudications: dict, real_sets: set[str], clean_sets: set[str],
            exclude: set[str]) -> dict:
    records = [r for r in records if r.get("condition") == "C6" and r["case_id"] not in exclude]
    errored = Counter(str(r["error"])[:80] for r in records if "error" in r)
    records = [r for r in records if "error" not in r]
    views = score_views(records, cases, adjudications)
    cells = views["cells"]
    rng = random.Random(SEED)
    pooled = {p: {cid: v for s in real_sets for cid, v in cells[p][s].items()} for p in POLICIES}
    clean = {p: {cid: v for s in clean_sets for cid, v in cells[p][s].items()} for p in POLICIES}
    results: dict = {"reviews": len(records), "errored_reviews": dict(errored)}
    for p in POLICIES:
        results[p] = {
            "O1_precision": _round(ratio(list(pooled[p].values()), 2, 3)),
            "O2_confirmed_recall": _round(ratio(list(pooled[p].values()), 0, 1)),
            "O3_fp_per_clean_change": _round(ratio(list(clean[p].values()), 4, 5)),
        }
    for p in ("balanced", "strict"):
        d1, ci1, draws1 = paired_difference(pooled["none"], pooled[p], 2, 3, rng)
        d2, ci2, draws2 = paired_difference(pooled["none"], pooled[p], 0, 1, rng)
        mc = mcnemar_exact(majority(views["votes"]["none"], cases, real_sets),
                           majority(views["votes"][p], cases, real_sets))
        results[f"{p}_vs_none"] = {
            "precision_difference": d1, "precision_ci95": ci1,
            "precision_p_one_sided": round(sum(x <= 0 for x in draws1) / len(draws1), 4),
            "recall_difference": d2, "recall_ci95": ci2,
            "recall_noninferiority_p": round(sum(x <= -MARGIN for x in draws2) / len(draws2), 4),
            "mcnemar": mc,
        }
    primary = results["balanced_vs_none"]
    pvalues = {"H7": primary["precision_p_one_sided"], "H8": primary["recall_noninferiority_p"],
               "McNemar": primary["mcnemar"]["p_value"]}
    adjusted = holm(pvalues)
    outcomes = witness_outcomes(records, cases, adjudications, clean_sets, real_sets)
    o4 = outcomes["O4_false_witness_rate"]
    o6 = outcomes["O6_judge_execution_kappa"]["kappa"]
    results["witness"] = outcomes
    results["hypotheses"] = {
        "H7_precision_up": {"supported": primary["precision_ci95"][0] > 0, "p_holm": adjusted["H7"]},
        "H8_recall_noninferior": {"supported": primary["recall_ci95"][0] > -MARGIN, "p_holm": adjusted["H8"]},
        "H9_false_witness_at_most_0.10": {"supported": bool(o4["wilson95"]) and o4["wilson95"][1] < 0.10},
        "H10_kappa_at_least_0.6": {"supported": o6 is not None and o6 >= 0.6},
        "McNemar_p_holm": adjusted["McNemar"],
    }
    cost = [r.get("usage", {}).get("cost_usd", 0.0) for r in records]
    seconds = [r.get("wall_time_s", 0.0) for r in records]
    results["O7"] = {"cost_per_review_usd": round(statistics.mean(cost), 5) if cost else None,
                     "median_seconds": round(statistics.median(seconds), 1) if seconds else None}
    return results


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 3)


def main() -> None:
    ap = argparse.ArgumentParser(description="Pre-registered analysis of witness-gated review")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--bench", type=Path, default=Path(__file__).resolve().parents[1] / "benchmark" / "cases")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--real", default="D5")
    ap.add_argument("--clean", default="D1-clean,D4-clean")
    ap.add_argument("--exclude", type=Path, help="file of case ids to leave out, one per line (D5-dev)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(args.bench)}
    records, adjudications = load_runs(args.runs)
    records = [r for r in records if r.get("model") == args.model]
    exclude = set(args.exclude.read_text(encoding="utf-8").split()) if args.exclude else set()
    result = analyse(records, cases, adjudications, set(args.real.split(",")), set(args.clean.split(",")), exclude)
    text = json.dumps(result, indent=1)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
