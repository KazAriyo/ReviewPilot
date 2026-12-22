from __future__ import annotations

import argparse
import random
from collections import defaultdict
from itertools import product
from pathlib import Path

from common import BENCH, emit
from reproduce import load_runs
from reviewpilot.chunker import make_units
from reviewpilot.diff import parse_unified_diff
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Category, Finding, Severity
from reviewpilot.validate import dedupe

SEED = 2027
CHEAP, STRONG = "claude-haiku-5-5", "claude-sonnet-5-5"
TRAIN = ("D1-test", "D1-clean", "D2", "D2r", "D3")
HOLDOUT = ("D5",)
LINES = (0, 4, 8, 12, 20, 30)
MAX_RATE = 0.4
MAX_PRECISION_LOSS = 0.02
STRONG_ONLY = (None, None, None, "replace")


def code_lines(diff: str) -> int:
    return sum(len(h.added_code_lines) for u in make_units(parse_unified_diff(diff), 6000) for h in u.hunks)


def escalates(rule: tuple, found: list[Finding], lines: int) -> bool:
    if rule == STRONG_ONLY:
        return True
    security, doubt, silent, _ = rule
    if security and any(f.category == Category.SECURITY for f in found):
        return True
    if doubt and any(f.confidence < 0.6 for f in found):
        return True
    return bool(silent) and not found and lines >= silent


def inline(found: list[Finding]) -> list[Finding]:
    return [f for f in found if f.severity.rank >= Severity.MEDIUM.rank and f.confidence >= 0.6]


def pairs(records: list[dict]) -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = defaultdict(lambda: {"cheap": {}, "strong": None})
    for r in records:
        if "error" in r or r.get("condition") not in ("C1", "C3"):
            continue
        key = (r["condition"], r["case_id"])
        if r.get("model") == CHEAP:
            out[key]["cheap"][r.get("run", 1)] = r
        elif r.get("model") == STRONG and r.get("run", 1) == 1:
            out[key]["strong"] = r
    return {k: v for k, v in out.items() if v["strong"] is not None and len(v["cheap"]) >= 3}


def findings(rec: dict) -> list[Finding]:
    return [Finding.model_validate(f) for f in rec.get("findings", [])]


def rows(pool: dict, cases: dict, adjudications: dict, rule: tuple | None) -> dict:
    out = {}
    for key, pair in pool.items():
        case, adj = cases[key[1]], adjudications.get(key[1], {})
        strong = findings(pair["strong"])
        lines = code_lines(case.diff)
        per_run = []
        for run in sorted(pair["cheap"])[:3]:
            rec = pair["cheap"][run]
            cheap = findings(rec)
            cost = rec["usage"]["cost_usd"]
            up = rule is not None and escalates(rule, cheap, lines)
            kept = cheap
            if up:
                kept = strong if rule[3] == "replace" else dedupe(cheap + strong)
                cost += pair["strong"]["usage"]["cost_usd"]
            row = {"defects": len(case.defects), "escalated": up, "cost": cost}
            for tier, chosen in (("all", kept), ("inline", inline(kept))):
                s = score_case(case, chosen, adjudications=adj)
                row[tier] = (len(s.tp_findings), len(s.false_positives), sum(s.confirmed.values()))
            per_run.append(row)
        out[key] = per_run
    return out


def measures(tab: dict, keys: list) -> dict:
    flat = [r for k in keys for r in tab[k]]
    defects = sum(r["defects"] for r in flat)
    out = {"escalation_rate": sum(r["escalated"] for r in flat) / len(flat),
           "cost_per_review": sum(r["cost"] for r in flat) / len(flat)}
    for tier in ("all", "inline"):
        tp, fp, found = (sum(r[tier][i] for r in flat) for i in range(3))
        out[f"{tier}_recall"] = found / defects if defects else 0.0
        out[f"{tier}_precision"] = tp / (tp + fp) if tp + fp else 0.0
    return out


def gain(base: dict, other: dict, keys: list, tier: str, reps: int = 4000, seed: int = SEED) -> dict:
    def found(tab: dict, key) -> float:
        return sum(r[tier][2] for r in tab[key]) / len(tab[key])

    by_bug: dict[str, float] = defaultdict(float)
    for k in keys:
        by_bug[k[1]] += found(other, k) - found(base, k)
    diffs = list(by_bug.values())
    defects = sum(base[k][0]["defects"] for k in keys)
    if not defects:
        return {"gain": 0.0, "ci95": [0.0, 0.0]}
    rng = random.Random(seed)
    boot = sorted(sum(rng.choice(diffs) for _ in diffs) / defects for _ in range(reps))
    return {"gain": round(sum(diffs) / defects, 3), "bugs": len(diffs), "bugs_that_changed": sum(d != 0 for d in diffs),
            "ci95": [round(boot[int(0.025 * reps)], 3), round(boot[int(0.975 * reps) - 1], 3)]}


def label(rule: tuple | None) -> str:
    if rule is None:
        return "cheap only"
    if rule == STRONG_ONLY:
        return "strong only"
    return f"security={rule[0]}, doubt={rule[1]}, silent>={rule[2]}, {rule[3]}"


def rounded(d: dict) -> dict:
    return {k: round(v, 4) for k, v in d.items()}


def choose(results: dict) -> str:
    base = results["cheap only"]["train"]
    allowed = [(name, r["train"]) for name, r in results.items() if name not in ("cheap only", "strong only")
               and r["train"]["escalation_rate"] <= MAX_RATE
               and r["train"]["inline_precision"] >= base["inline_precision"] - MAX_PRECISION_LOSS]
    allowed.sort(key=lambda x: (-round(x[1]["all_recall"], 3), x[1]["escalation_rate"]))
    return allowed[0][0] if allowed else "cheap only"


def load(description: str) -> tuple[argparse.Namespace, dict, dict, dict, dict]:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--bench", type=Path, default=BENCH)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(args.bench)}
    records, adjudications = load_runs(args.runs)
    pool = pairs(records)
    split = {"train": [k for k in pool if cases[k[1]].set in TRAIN],
             "holdout": [k for k in pool if cases[k[1]].set in HOLDOUT]}
    return args, cases, adjudications, pool, split


def main() -> None:
    args, cases, adjudications, pool, split = load("Offline simulation of escalating reviews from Haiku to Sonnet")
    real = {name: [k for k in keys if cases[k[1]].set not in ("D1-test", "D1-clean", "D3")]
            for name, keys in split.items()}
    rules = product((True, False), (True, False), LINES, ("replace", "union"))
    grid = [None, STRONG_ONLY] + [r for r in rules if any(r[:3])]
    tables, results = {}, {}
    for rule in grid:
        name = label(rule)
        tab = rows(pool, cases, adjudications, rule)
        tables[name] = tab
        results[name] = {part: rounded(measures(tab, keys)) for part, keys in split.items() if keys}
        results[name]["real_train"] = rounded(measures(tab, real["train"]))
        results[name]["real_holdout"] = rounded(measures(tab, real["holdout"]))
    chosen = choose(results)
    report = {
        "pairs": {part: len(keys) for part, keys in split.items()},
        "selection": f"highest training recall with escalation rate <= {MAX_RATE} and inline precision "
                     f"no more than {MAX_PRECISION_LOSS} below the cheap model alone",
        "chosen": chosen,
        "cheap_only": results["cheap only"],
        "strong_only": results["strong only"],
        "chosen_results": results[chosen],
        "holdout_real_recall_gain": gain(tables["cheap only"], tables[chosen], real["holdout"], "all"),
        "holdout_real_inline_recall_gain": gain(tables["cheap only"], tables[chosen], real["holdout"], "inline"),
        "train_real_recall_gain": gain(tables["cheap only"], tables[chosen], real["train"], "all"),
        "grid": results,
    }
    emit(report, args.out)


if __name__ == "__main__":
    main()
