from __future__ import annotations

import argparse
import random
from collections import defaultdict
from pathlib import Path
from typing import Callable

from common import emit, review_args
from reproduce import load_runs
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Category, Finding, Severity

RANK = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2}
Policy = Callable[[list[Finding], list[list[Finding]]], list[Finding]]


def keep_all(findings: list[Finding], _: list[list[Finding]]) -> list[Finding]:
    return findings


def no_quality(findings: list[Finding], _: list[list[Finding]]) -> list[Finding]:
    return [f for f in findings if f.category != Category.QUALITY]


def confident(threshold: float) -> Policy:
    return lambda findings, _: [f for f in findings if f.confidence >= threshold]


def severe(level: Severity) -> Policy:
    return lambda findings, _: [f for f in findings if RANK[f.severity] >= RANK[level]]


def agreed(minimum: int) -> Policy:
    def policy(findings: list[Finding], others: list[list[Finding]]) -> list[Finding]:
        def votes(f: Finding) -> int:
            return 1 + sum(any(o.file == f.file and abs(o.line_start - f.line_start) <= 3 for o in run)
                           for run in others)
        return [f for f in findings if votes(f) >= minimum]
    return policy


def top(k: int) -> Policy:
    def policy(findings: list[Finding], _: list[list[Finding]]) -> list[Finding]:
        order = sorted(findings, key=lambda f: (-RANK[f.severity], -f.confidence))
        return order[:k]
    return policy


def both(first: Policy, second: Policy) -> Policy:
    return lambda findings, others: second(first(findings, others), others)


POLICIES: dict[str, Policy] = {
    "all comments (C3)": keep_all,
    "no quality comments": no_quality,
    "confidence >= 0.7": confident(0.7),
    "confidence >= 0.8": confident(0.8),
    "severity >= medium": severe(Severity.MEDIUM),
    "severity high": severe(Severity.HIGH),
    "in >= 2 of 3 runs": agreed(2),
    "in all 3 runs": agreed(3),
    "top 1 by severity, confidence": top(1),
    "top 2 by severity, confidence": top(2),
    "no quality, confidence >= 0.7": both(no_quality, confident(0.7)),
    "no quality, in >= 2 of 3 runs": both(no_quality, agreed(2)),
}


def per_case(records: list[dict], cases: dict, adjudications: dict, policy: Policy) -> dict[str, list[dict]]:
    by_case: dict[str, dict] = defaultdict(dict)
    for rec in records:
        by_case[rec["case_id"]][rec.get("run", 1)] = [Finding.model_validate(f) for f in rec.get("findings", [])]
    out: dict[str, list[dict]] = defaultdict(list)
    for cid, runs in by_case.items():
        case = cases[cid]
        for run, findings in runs.items():
            others = [f for r, f in runs.items() if r != run]
            kept = policy(findings, others)
            s = score_case(case, kept, adjudications=adjudications.get(cid, {}))
            out[cid].append({"tp": len(s.tp_findings), "fp": len(s.false_positives), "defects": len(case.defects),
                             "found": sum(s.confirmed.values()), "comments": len(kept)})
    return out


def measures(cells: dict[str, list[dict]], cases: dict, real: set[str], seeded: set[str],
             clean: set[str]) -> dict:
    def pool(sets: set[str], ids: list[str]) -> dict:
        rows = [r for cid in ids if cases[cid].set in sets for r in cells[cid]]
        tp, fp = sum(r["tp"] for r in rows), sum(r["fp"] for r in rows)
        found, defects = sum(r["found"] for r in rows), sum(r["defects"] for r in rows)
        return {"precision": tp / (tp + fp) if tp + fp else None, "recall": found / defects if defects else None,
                "fp_per_change": fp / len(rows) if rows else None}
    ids = list(cells)
    return {"real_precision": pool(real, ids)["precision"], "real_recall": pool(real, ids)["recall"],
            "seeded_recall": pool(seeded, ids)["recall"], "seeded_precision": pool(seeded, ids)["precision"],
            "clean_fp_per_change": pool(clean, ids)["fp_per_change"]}


def bootstrap(cells: dict, cases: dict, sets: tuple[set[str], set[str], set[str]], reps: int = 2000) -> dict:
    rng = random.Random(2026)
    ids = list(cells)
    draws = defaultdict(list)
    for _ in range(reps):
        sample = [rng.choice(ids) for _ in ids]
        resampled = {f"{i}#{n}": cells[cid] for n, (i, cid) in enumerate(zip(sample, sample))}
        names = {k: cases[k.split("#")[0]] for k in resampled}
        for key, value in measures(resampled, names, *sets).items():
            if value is not None:
                draws[key].append(value)
    return {k: [round(sorted(v)[int(0.025 * len(v))], 3), round(sorted(v)[int(0.975 * len(v)) - 1], 3)]
            for k, v in draws.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description="Post-hoc comment policies on archived reviews (exploratory)")
    review_args(ap)
    ap.add_argument("--seeded", default="D1-test,D4")
    ap.add_argument("--clean", default="D1-clean,D4-clean")
    ap.add_argument("--exclude", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(args.bench)}
    exclude = set(args.exclude.read_text(encoding="utf-8").split()) if args.exclude else set()
    records, adjudications = load_runs(args.runs)
    records = [r for r in records if r.get("model") == args.model and r.get("condition") == args.condition
               and "error" not in r and r["case_id"] not in exclude]
    sets = (set(args.real.split(",")), set(args.seeded.split(",")), set(args.clean.split(",")))
    result = {}
    for name, policy in POLICIES.items():
        cells = per_case(records, cases, adjudications, policy)
        point = {k: None if v is None else round(v, 3) for k, v in measures(cells, cases, *sets).items()}
        result[name] = {"point": point, "ci95": bootstrap(cells, cases, sets)}
    emit(result, args.out)


if __name__ == "__main__":
    main()
