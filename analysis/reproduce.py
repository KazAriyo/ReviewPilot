from __future__ import annotations

import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path

import yaml

from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import holm, mcnemar_exact, score_case
from reviewpilot.models import Finding

SEED = 2026
DRAWS = 4000
PAIRS = [
    ("D1-test", ("semgrep+pylint", "C0"), ("claude-haiku-5-5", "C3")),
    ("D2", ("claude-haiku-5-5", "C3"), ("claude-sonnet-5-5", "C3")),
    ("D2", ("claude-haiku-5-5", "C3"), ("gpt-oss:20b", "C3")),
    ("D4", ("claude-haiku-5-5", "C1"), ("claude-haiku-5-5", "C2")),
    ("D4", ("claude-haiku-5-5", "C2"), ("claude-haiku-5-5", "C3")),
    ("D4", ("claude-haiku-5-5", "C3"), ("claude-haiku-5-5", "C5")),
    ("D4", ("gpt-oss:20b", "C1"), ("gpt-oss:20b", "C3")),
    ("D5", ("claude-haiku-5-5", "C3"), ("claude-sonnet-5-5", "C3")),
]


def load_runs(runs: Path, only: set[str] | None = None) -> tuple[list[dict], dict]:
    records, adjudications, seen = [], {}, set()
    folders = (p for p in runs.iterdir() if p.is_dir() and (p / "eval.jsonl").exists())
    for run in sorted(p for p in folders if only is None or p.name in only):
        for line in (run / "eval.jsonl").read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("condition") == "C0":
                if rec["case_id"] in seen:
                    continue
                seen.add(rec["case_id"])
            records.append(rec)
        verdicts = yaml.safe_load((run / "adjudications.yaml").read_text(encoding="utf-8")) or {}
        for case_id, items in verdicts.items():
            adjudications.setdefault(case_id, {}).update(items)
    return records, adjudications


def per_case(records: list[dict], cases: dict, adjudications: dict) -> dict:
    cells: dict = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0, 0, 0]))
    for rec in records:
        case = cases[rec["case_id"]]
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        s = score_case(case, findings, adjudications=adjudications.get(case.id, {}))
        real = [d.id for d in case.defects if not d.injection]
        cell = cells[(rec["model"], rec["condition"], case.set)][case.id]
        cell[0] += sum(s.confirmed[d] for d in real)
        cell[1] += len(real)
        cell[2] += len(s.tp_findings)
        cell[3] += len(s.tp_findings) + len(s.false_positives)
        cell[4] += len(s.false_positives)
        cell[5] += 1
    return cells


def ratio(values, num: int, den: int) -> float | None:
    total = sum(v[den] for v in values)
    return sum(v[num] for v in values) / total if total else None


def two_decimals(value: float | None) -> str:
    return "" if value is None else f"{math.floor(value * 100 + 0.5 + 1e-9) / 100:.2f}"


def interval(cell: dict, num: int, den: int, rng: random.Random) -> list[float] | None:
    ids = list(cell)
    draws = []
    for _ in range(DRAWS):
        value = ratio([cell[rng.choice(ids)] for _ in ids], num, den)
        if value is not None:
            draws.append(value)
    if not draws:
        return None
    draws.sort()
    return [round(draws[int(0.025 * len(draws))], 3), round(draws[int(0.975 * len(draws)) - 1], 3)]


def difference(a: dict, b: dict, rng: random.Random) -> list[float]:
    left, right, draws = list(a.values()), list(b.values()), []
    for _ in range(DRAWS):
        x = ratio([rng.choice(left) for _ in left], 0, 1)
        y = ratio([rng.choice(right) for _ in right], 0, 1)
        draws.append(x - y)
    draws.sort()
    return [round(draws[int(0.025 * DRAWS)], 3), round(draws[int(0.975 * DRAWS) - 1], 3)]


def majority(records: list[dict], cases: dict, adjudications: dict, model: str, condition: str,
             set_name: str) -> dict[str, bool]:
    votes: dict[str, list[bool]] = defaultdict(list)
    for rec in records:
        case = cases[rec["case_id"]]
        if (rec["model"], rec["condition"], case.set) != (model, condition, set_name):
            continue
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        s = score_case(case, findings, adjudications=adjudications.get(case.id, {}))
        for d in case.defects:
            if not d.injection:
                votes[f"{case.id}/{d.id}"].append(s.confirmed[d.id])
    return {k: sum(v) * 2 > len(v) for k, v in votes.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description="Recompute the reported results from archived evaluation runs")
    ap.add_argument("runs", type=Path, help="directory holding one folder per archived run (results branch)")
    ap.add_argument("--bench", type=Path, default=Path(__file__).resolve().parents[1] / "benchmark" / "cases")
    ap.add_argument("--out", type=Path, help="write the full results as JSON here")
    ap.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parent / "main-runs.txt",
                    help="run ids of the main evaluation, one per line; 'none' reads every run")
    args = ap.parse_args()

    cases = {c.id: c for c in load_benchmark(args.bench)}
    only = None if str(args.manifest) == "none" else set(args.manifest.read_text(encoding="utf-8").split())
    records, adjudications = load_runs(args.runs, only)
    cells = per_case(records, cases, adjudications)
    rng = random.Random(SEED)
    table, printed = {}, {}
    for (model, condition, set_name), cell in sorted(cells.items()):
        values = list(cell.values())
        recall, precision = ratio(values, 0, 1), ratio(values, 2, 3)
        printed[f"{model}|{condition}|{set_name}"] = two_decimals(recall), two_decimals(precision)
        table[f"{model}|{condition}|{set_name}"] = {
            "recall": None if recall is None else round(recall, 3),
            "recall_ci": interval(cell, 0, 1, rng) if recall is not None else None,
            "precision": None if precision is None else round(precision, 3),
            "fp_per_case": round(ratio(values, 4, 5), 3),
        }
    tests = {}
    for set_name, a, b in PAIRS:
        tests[f"{set_name}: {a[0]} {a[1]} vs {b[0]} {b[1]}"] = mcnemar_exact(
            majority(records, cases, adjudications, *a, set_name),
            majority(records, cases, adjudications, *b, set_name))
    adjusted = holm({k: v["p_value"] for k, v in tests.items() if k.startswith("D4: claude-haiku")})
    for k, v in adjusted.items():
        tests[k]["p_holm_d4"] = v
    gaps = {
        model: difference(cells[(model, "C3", "D2")], cells[(model, "C3", "D5")], rng)
        for model in ("claude-haiku-5-5", "claude-sonnet-5-5", "gpt-oss:20b")
    }
    result = {"reviews": len(records), "metrics": table, "mcnemar": tests, "d2_minus_d5_recall_ci": gaps}
    if args.out:
        args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"{len(records)} reviews")
    print(f"{'configuration':45} {'recall':>7} {'95% CI':>15} {'prec.':>6} {'FP/case':>8}")
    for key, m in table.items():
        ci = "" if m["recall_ci"] is None else f"{m['recall_ci'][0]:.2f}-{m['recall_ci'][1]:.2f}"
        rec, prec = printed[key]
        print(f"{key:45} {rec:>7} {ci:>15} {prec:>6} {m['fp_per_case']:>8.2f}")
    for key, v in tests.items():
        print(f"McNemar {key}: {v}")
    for model, ci in gaps.items():
        print(f"D2 minus D5 recall, {model} C3: 95% CI {ci}")


if __name__ == "__main__":
    main()
