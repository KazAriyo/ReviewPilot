from __future__ import annotations

import argparse
import random
from itertools import product
from pathlib import Path

from common import BENCH, emit
from reproduce import load_runs
from simulate_escalation import HOLDOUT, TRAIN, code_lines, findings, inline, pairs
from reviewpilot.ensemble import merge_samples
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Category, Finding, Severity
from reviewpilot.validate import dedupe

SEED = 2029
SUPPORT = 0.5
LINES = (0, 4, 8, 12, 20)
MAX_RATE = 0.4
MAX_PRECISION_LOSS = 0.02


def shown(f: Finding) -> bool:
    if f.severity.rank < Severity.MEDIUM.rank:
        return False
    return f.confidence >= 0.6 if f.support is None else f.support >= SUPPORT


def ensemble(runs: list[list[Finding]]) -> list[Finding]:
    return [a.finding.model_copy(update={"votes": a.votes, "support": round(a.support, 3)})
            for a in merge_samples([dedupe(r) for r in runs])]


def escalates(rule: tuple, merged: list[Finding], lines: int) -> bool:
    security, doubt, silent, _ = rule
    if security and any(f.category == Category.SECURITY for f in merged):
        return True
    if doubt and any((f.support or 0) < SUPPORT for f in merged):
        return True
    return bool(silent) and not merged and lines >= silent


def score(case, adj: dict, kept: list[Finding], tier) -> tuple[int, int, int]:
    s = score_case(case, tier(kept), adjudications=adj)
    return len(s.tp_findings), len(s.false_positives), sum(s.confirmed.values())


def rows(pool: dict, cases: dict, adjudications: dict, config) -> dict:
    out = {}
    for key, pair in pool.items():
        case, adj = cases[key[1]], adjudications.get(key[1], {})
        runs = [pair["cheap"][r] for r in sorted(pair["cheap"])[:3]]
        cheap_cost = [r["usage"]["cost_usd"] for r in runs]
        strong, strong_cost = findings(pair["strong"]), pair["strong"]["usage"]["cost_usd"]
        if config == "single":
            per = [(findings(r), c, False, inline) for r, c in zip(runs, cheap_cost)]
        else:
            merged = ensemble([findings(r) for r in runs])
            up = config != "ensemble" and escalates(config, merged, code_lines(case.diff))
            kept = merged
            if up:
                kept = strong if config[3] == "replace" else dedupe(merged + strong)
            per = [(kept, sum(cheap_cost) + (strong_cost if up else 0.0), up, lambda fs: [f for f in fs if shown(f)])]
        out[key] = [{"defects": len(case.defects), "cost": cost, "escalated": up,
                     "all": score(case, adj, kept, lambda fs: fs), "inline": score(case, adj, kept, tier)}
                    for kept, cost, up, tier in per]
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
    return {k: round(v, 4) for k, v in out.items()}


def gain(base: dict, other: dict, keys: list, tier: str, reps: int = 4000) -> dict:
    def found(tab: dict, key) -> float:
        return sum(r[tier][2] for r in tab[key]) / len(tab[key])

    diffs = [found(other, k) - found(base, k) for k in keys]
    defects = sum(base[k][0]["defects"] for k in keys)
    rng = random.Random(SEED)
    boot = sorted(sum(rng.choice(diffs) for _ in diffs) / defects for _ in range(reps))
    return {"gain": round(sum(diffs) / defects, 3),
            "ci95": [round(boot[int(0.025 * reps)], 3), round(boot[int(0.975 * reps) - 1], 3)]}


def label(config) -> str:
    if isinstance(config, str):
        return config
    return f"ensemble, security={config[0]}, doubt={config[1]}, silent>={config[2]}, {config[3]}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Offline simulation of three merged Haiku reviews with escalation")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--bench", type=Path, default=BENCH)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(args.bench)}
    records, adjudications = load_runs(args.runs)
    pool = pairs(records)
    split = {"train": [k for k in pool if cases[k[1]].set in TRAIN],
             "holdout": [k for k in pool if cases[k[1]].set in HOLDOUT]}
    real_train = [k for k in split["train"] if cases[k[1]].set in ("D2", "D2r")]
    grid = ["single", "ensemble"] + [c for c in product((True, False), (True, False), LINES, ("replace", "union"))
                                     if any(c[:3])]
    tables, results = {}, {}
    for config in grid:
        tables[label(config)] = tab = rows(pool, cases, adjudications, config)
        results[label(config)] = {"train": measures(tab, split["train"]), "real_train": measures(tab, real_train),
                                  "holdout": measures(tab, split["holdout"])}
    base = results["single"]["train"]
    allowed = sorted(((n, r["train"]) for n, r in results.items() if n.startswith("ensemble,")
                      and r["train"]["escalation_rate"] <= MAX_RATE
                      and r["train"]["inline_precision"] >= base["inline_precision"] - MAX_PRECISION_LOSS),
                     key=lambda x: (-round(x[1]["all_recall"], 3), x[1]["escalation_rate"]))
    chosen = allowed[0][0] if allowed else "ensemble"
    report = {
        "pairs": {k: len(v) for k, v in split.items()},
        "selection": f"among ensemble-with-escalation rules: highest training recall with escalation rate <= "
                     f"{MAX_RATE} and inline precision no more than {MAX_PRECISION_LOSS} below one Haiku review",
        "chosen": chosen,
        "single": results["single"], "ensemble": results["ensemble"], "chosen_results": results[chosen],
        "holdout_gain_over_single": gain(tables["single"], tables[chosen], split["holdout"], "all"),
        "holdout_inline_gain_over_single": gain(tables["single"], tables[chosen], split["holdout"], "inline"),
        "holdout_gain_over_ensemble": gain(tables["ensemble"], tables[chosen], split["holdout"], "all"),
        "grid": results,
    }
    emit(report, args.out)


if __name__ == "__main__":
    main()
