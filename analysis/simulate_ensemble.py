from __future__ import annotations

import argparse
import random
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Callable

from common import BENCH, emit, load_reviews
from reviewpilot.ensemble import RANK, Agreement, merge_samples
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Finding, Severity

Rule = Callable[[Agreement], bool]
SEED = 2026


def shipped(a: Agreement) -> bool:
    return RANK[a.finding.severity] >= RANK[Severity.MEDIUM] and a.finding.confidence >= 0.6


def support(level: float) -> Rule:
    return lambda a: a.support >= level and RANK[a.finding.severity] >= RANK[Severity.MEDIUM]


RULES: dict[str, Rule] = {
    "severity >= medium, confidence >= 0.6": shipped,
    "majority": lambda a: a.majority,
    "majority, severity >= medium, confidence >= 0.6": lambda a: a.majority and shipped(a),
    **{f"support >= {s}, severity >= medium": support(s) for s in (0.3, 0.4, 0.5, 0.6, 0.7)},
}
MERGES = [(t, s) for t in (0, 3) for s in (0.0, 0.1, 0.2, 0.3, 0.4)]


def samples_by_case(records: list[dict]) -> dict[tuple[str, str], list[list[Finding]]]:
    grouped: dict[tuple[str, str], dict[int, list[Finding]]] = defaultdict(dict)
    for rec in records:
        grouped[(rec["condition"], rec["case_id"])][rec.get("run", 1)] = [
            Finding.model_validate(f) for f in rec.get("findings", [])]
    return {key: [runs[r] for r in sorted(runs)][:3] for key, runs in grouped.items() if len(runs) >= 3}


def table(pool: dict, cases: dict, adjudications: dict, k: int, rule: Rule, merge: tuple[int, float]) -> dict:
    out: dict[tuple[str, str], list[dict]] = {}
    for key, runs in pool.items():
        case, adj = cases[key[1]], adjudications.get(key[1], {})
        rows = []
        for subset in combinations(range(3), k):
            merged = merge_samples([runs[i] for i in subset], *merge)
            row = {"defects": len(case.defects), "comments": len(merged)}
            tiers = (("all", [a.finding for a in merged]), ("inline", [a.finding for a in merged if rule(a)]))
            for tier, kept in tiers:
                s = score_case(case, kept, adjudications=adj)
                row[tier] = (len(s.tp_findings), len(s.false_positives), sum(s.confirmed.values()))
            rows.append(row)
        out[key] = rows
    return out


def measures(tab: dict, keys: list) -> dict:
    rows = [r for key in keys for r in tab[key]]
    defects = sum(r["defects"] for r in rows)
    out = {"comments": sum(r["comments"] for r in rows) / len(rows)}
    for tier in ("all", "inline"):
        tp, fp, found = (sum(r[tier][i] for r in rows) for i in range(3))
        out[f"{tier}_precision"] = tp / (tp + fp) if tp + fp else 0.0
        out[f"{tier}_recall"] = found / defects if defects else 0.0
        out[f"{tier}_fp_per_change"] = fp / len(rows)
    return out


def interval(tab: dict, keys: list, reps: int) -> dict:
    rng = random.Random(SEED)
    draws = defaultdict(list)
    for _ in range(reps):
        for name, value in measures(tab, [rng.choice(keys) for _ in keys]).items():
            draws[name].append(value)
    return {n: [round(sorted(v)[int(0.025 * reps)], 3), round(sorted(v)[int(0.975 * reps) - 1], 3)]
            for n, v in draws.items()}


def paired(base: dict, other: dict, keys: list, tier: str, reps: int) -> dict:
    def found(tab: dict, key) -> float:
        return sum(r[tier][2] for r in tab[key]) / len(tab[key])

    diffs = [found(other, key) - found(base, key) for key in keys]
    defects = sum(base[key][0]["defects"] for key in keys)
    rng = random.Random(SEED + 1)
    boot = sorted(sum(rng.choice(diffs) for _ in diffs) / defects for _ in range(reps))
    return {"gain": round(sum(diffs) / defects, 3),
            "ci95": [round(boot[int(0.025 * reps)], 3), round(boot[int(0.975 * reps) - 1], 3)]}


def rounded(d: dict) -> dict:
    return {k: round(v, 3) for k, v in d.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description="Self-consistency ensembles on archived reviews (exploratory)")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--bench", type=Path, default=BENCH)
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--train", default="C1,C2,C3,C4,C5,C6:D2,D2r,D3")
    ap.add_argument("--holdout", default="C6:D5")
    ap.add_argument("--groups", default="seeded=C6:D1-test,D4;clean=C6:D1-clean,D4-clean")
    ap.add_argument("--exclude", type=Path, default=BENCH.parent / "d5_dev.txt")
    ap.add_argument("--reps", type=int, default=2000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases, records, adjudications = load_reviews(args)
    pool = samples_by_case(records)

    def select(spec: str) -> list:
        conditions, sets = (part.split(",") for part in spec.split(":"))
        return sorted(k for k in pool if k[0] in conditions and cases[k[1]].set in sets)

    groups = {"train": select(args.train), "holdout": select(args.holdout)}
    groups.update({name: select(spec) for name, spec in (g.split("=") for g in args.groups.split(";"))})
    single = "severity >= medium, confidence >= 0.6"
    result: dict = {"cases": {g: len(k) for g, k in groups.items()}}

    def evaluate(k: int, rule: str, merge: tuple[int, float]) -> dict:
        return table(pool, cases, adjudications, k, RULES[rule], merge)

    merge_scores = {}
    for merge in MERGES:
        m = measures(evaluate(3, single, merge), groups["train"])
        merge_scores[merge] = m
    best_recall = max(m["all_recall"] for m in merge_scores.values())
    merge = min((mg for mg, m in merge_scores.items() if m["all_recall"] >= best_recall - 0.005),
                key=lambda mg: (merge_scores[mg]["comments"], -mg[1]))
    result["merge_selection"] = {"criterion": "highest training recall of all comments (within 0.005), then fewest "
                                              "comments per review", "chosen": {"tolerance": merge[0],
                                                                                "min_similarity": merge[1]},
                                 "training": {f"tolerance {t}, similarity {s}": rounded(m)
                                              for (t, s), m in merge_scores.items()}}

    tables = {(k, rule): evaluate(k, rule, merge) for k in (1, 2, 3) for rule in RULES if k > 1 or rule == single}
    floor = measures(tables[(1, single)], groups["train"])["inline_precision"]
    eligible = [(k, rule) for (k, rule), tab in tables.items() if k == 3
                and measures(tab, groups["train"])["inline_precision"] >= floor]
    chosen = max(eligible, key=lambda kr: (measures(tables[kr], groups["train"])["inline_recall"],
                                           measures(tables[kr], groups["train"])["inline_precision"]))
    result["rule_selection"] = {"criterion": "k = 3; highest training recall of inline comments among rules whose "
                                             "training inline precision is at least that of one review",
                                "single_review_training_inline_precision": round(floor, 3), "chosen": chosen[1]}

    result["designs"] = {
        f"k={k}: {rule}": {g: {"point": rounded(measures(tab, keys)), "ci95": interval(tab, keys, args.reps)}
                           for g, keys in groups.items() if keys}
        for (k, rule), tab in tables.items()}
    base = tables[(1, single)]
    result["paired_recall_gain_vs_one_review"] = {
        f"k={k}: {rule}": {f"{g}_{tier}": paired(base, tab, groups[g], tier, args.reps)
                           for g in ("train", "holdout") for tier in ("all", "inline")}
        for (k, rule), tab in tables.items() if k > 1}
    emit(result, args.out)


if __name__ == "__main__":
    main()
