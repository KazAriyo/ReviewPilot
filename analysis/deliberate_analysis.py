from __future__ import annotations

import argparse
import random
import statistics
from collections import defaultdict
from pathlib import Path

import yaml

from common import emit
from reproduce import load_runs
from witness_analysis import paired_difference
from reviewpilot.ensemble import merge_samples
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import holm, mcnemar_exact, score_case
from reviewpilot.models import Finding, Severity

SEED = 2027
MARGIN = 0.05
INLINE = (Severity.MEDIUM, Severity.HIGH)
INLINE_CONFIDENCE = 0.6
INLINE_SUPPORT = 0.5
CONFIRMED, DEFECTS, TP, SCORED, FP, REVIEWS, TP_IN, SCORED_IN, FP_IN, FIX_HITS, FIX_HITS_IN, CONFIRMED_IN = range(12)


def fix_regions(bench: Path) -> dict[str, dict]:
    regions = {}
    for path in bench.glob("*-fixed/case.yaml"):
        meta = yaml.safe_load(path.read_text(encoding="utf-8"))
        if meta.get("fix_region"):
            regions[meta["id"]] = meta["fix_region"]
    return regions


def hits(findings: list[Finding], region: dict | None) -> int:
    if not region:
        return 0
    return int(any(f.file == region["file"] and f.overlaps(region["line_start"], region["line_end"], 5)
                   for f in findings))


def is_inline(f: Finding) -> bool:
    if f.severity not in INLINE:
        return False
    return f.confidence >= INLINE_CONFIDENCE if f.support is None else f.support >= INLINE_SUPPORT


def merged(records: list[dict], condition: str) -> list[dict]:
    by_case: dict = defaultdict(dict)
    for rec in records:
        if rec["condition"] == condition:
            by_case[rec["case_id"]][rec.get("run", 1)] = [Finding.model_validate(f) for f in rec.get("findings", [])]
    out = []
    for cid, runs in sorted(by_case.items()):
        if len(runs) < 2:
            continue
        samples = [runs[r] for r in sorted(runs)][:3]
        findings = [a.finding.model_copy(update={"votes": a.votes, "support": round(a.support, 3)})
                    for a in merge_samples(samples)]
        out.append({"case_id": cid, "condition": f"{condition}x3", "run": 1,
                    "findings": [f.model_dump(mode="json") for f in findings]})
    return out


def score(records: list[dict], cases: dict, adjudications: dict, regions: dict) -> tuple[dict, dict]:
    cells: dict = defaultdict(lambda: defaultdict(lambda: [0] * 12))
    votes: dict = defaultdict(lambda: defaultdict(list))
    for rec in records:
        case = cases[rec["case_id"]]
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        inline = [f for f in findings if is_inline(f)]
        verdicts = adjudications.get(case.id, {})
        everything, shown = score_case(case, findings, adjudications=verdicts), score_case(case, inline,
                                                                                           adjudications=verdicts)
        cell = cells[rec["condition"]][case.id]
        for i, value in enumerate((sum(everything.confirmed.values()), everything.n_defects,
                                   len(everything.tp_findings),
                                   len(everything.tp_findings) + len(everything.false_positives),
                                   len(everything.false_positives), 1, len(shown.tp_findings),
                                   len(shown.tp_findings) + len(shown.false_positives), len(shown.false_positives),
                                   hits(findings, regions.get(case.id)), hits(inline, regions.get(case.id)),
                                   sum(shown.confirmed.values()))):
            cell[i] += value
        for d, hit in everything.confirmed.items():
            votes[rec["condition"]][f"{case.id}/{d}"].append(hit)
    return cells, votes


def share(cells: dict, ids: list[str], num: int, den: int) -> float | None:
    total = sum(cells[i][den] for i in ids)
    return round(sum(cells[i][num] for i in ids) / total, 3) if total else None


def summary(cells: dict, cases: dict, groups: dict[str, set[str]]) -> dict:
    def ids(group: str) -> list[str]:
        return [i for i in cells if cases[i].set in groups[group]]
    return {"real_recall": share(cells, ids("real"), CONFIRMED, DEFECTS),
            "real_recall_inline": share(cells, ids("real"), CONFIRMED_IN, DEFECTS),
            "real_precision_all": share(cells, ids("real"), TP, SCORED),
            "real_precision_inline": share(cells, ids("real"), TP_IN, SCORED_IN),
            "fixed_fp_per_change_all": share(cells, ids("fixed"), FP, REVIEWS),
            "fixed_fp_per_change_inline": share(cells, ids("fixed"), FP_IN, REVIEWS),
            "fix_region_alarm_rate_all": share(cells, ids("fixed"), FIX_HITS, REVIEWS),
            "fix_region_alarm_rate_inline": share(cells, ids("fixed"), FIX_HITS_IN, REVIEWS),
            "seeded_recall": share(cells, ids("seeded"), CONFIRMED, DEFECTS),
            "clean_fp_per_change": share(cells, ids("clean"), FP, REVIEWS)}


def compare(base: dict, other: dict, cases: dict, groups: dict, rng: random.Random) -> dict:
    out = {}
    for name, group, num, den in (("recall", "real", CONFIRMED, DEFECTS),
                                  ("recall_inline", "real", CONFIRMED_IN, DEFECTS),
                                  ("precision_inline", "real", TP_IN, SCORED_IN),
                                  ("fix_region_alarm_rate_inline", "fixed", FIX_HITS_IN, REVIEWS),
                                  ("fixed_fp_per_change_inline", "fixed", FP_IN, REVIEWS)):
        a = {i: v for i, v in base.items() if cases[i].set in groups[group]}
        b = {i: v for i, v in other.items() if cases[i].set in groups[group]}
        if not set(a) & set(b):
            continue
        point, ci, draws = paired_difference(a, b, num, den, rng)
        worse = draws if name.startswith(("precision", "recall")) else [-d for d in draws]
        out[name] = {"difference": point, "ci95": ci,
                     "p_superior": round(sum(d <= 0 for d in worse) / len(worse), 4),
                     "p_noninferior": round(sum(d <= -MARGIN for d in worse) / len(worse), 4)}
    return out


def costs(records: list[dict]) -> dict:
    by: dict = defaultdict(list)
    for r in records:
        by[r["condition"]].append(r.get("usage", {}))
    return {c: {"cost_per_review_usd": round(statistics.mean(u.get("cost_usd", 0) for u in us), 5),
                "thinking_tokens_per_review": round(statistics.mean(u.get("thinking_tokens", 0) for u in us)),
                "median_latency_s": round(statistics.median(u.get("latency_s", 0) for u in us), 1)}
            for c, us in by.items()}


def analyse(records: list[dict], cases: dict, adjudications: dict, regions: dict, groups: dict,
            baseline: str) -> dict:
    cells, votes = score(records, cases, adjudications, regions)
    rng = random.Random(SEED)
    result: dict = {"reviews": dict(sorted((c, sum(v[REVIEWS] for v in cells[c].values())) for c in cells)),
                    "summary": {c: summary(cells[c], cases, groups) for c in sorted(cells)},
                    "cost": costs(records), "versus_" + baseline: {}}
    for condition in sorted(cells):
        if condition == baseline:
            continue
        block = compare(cells[baseline], cells[condition], cases, groups, rng)
        detected = [{k: sum(v) * 2 > len(v) for k, v in votes[c].items()
                     if cases[k.rsplit("/", 1)[0]].set in groups["real"]} for c in (baseline, condition)]
        block["mcnemar_real"] = mcnemar_exact(*detected)
        result["versus_" + baseline][condition] = block
    return result


def hypotheses(block: dict) -> dict:
    tests = {"H11_recall_up": block.get("recall", {}).get("p_superior"),
             "H12_inline_precision_noninferior": block.get("precision_inline", {}).get("p_noninferior"),
             "H13_fix_region_alarms_noninferior": block.get("fix_region_alarm_rate_inline", {}).get("p_noninferior")}
    return corrected(tests)


def ensemble_hypotheses(block: dict) -> dict:
    return corrected({"H14_recall_up": block.get("recall", {}).get("p_superior"),
                      "H15_inline_precision_noninferior": block.get("precision_inline", {}).get("p_noninferior")})


def escalation_hypotheses(block: dict) -> dict:
    return corrected({"H16_recall_up": block.get("recall", {}).get("p_superior"),
                      "H17_inline_precision_noninferior": block.get("precision_inline", {}).get("p_noninferior")})


def escalation(records: list[dict], cells: dict, cases: dict, groups: dict, seen: set[str], baseline: str) -> dict:
    arm = f"{baseline}e"
    base = {i: v for i, v in cells[baseline].items() if i not in seen}
    other = {i: v for i, v in cells[arm].items() if i not in seen}
    block = compare(base, other, cases, groups, random.Random(2053))
    runs = [r for r in records if r["condition"] == arm and r["case_id"] not in seen]
    units = sum(r.get("units_reviewed", 0) for r in runs)
    return {"left_out": len(seen), "cases": len(other), "versus_" + baseline: block,
            "summary": summary(other, cases, groups), "baseline_summary": summary(base, cases, groups),
            "units_escalated_share": round(sum(r.get("units_escalated", 0) for r in runs) / units, 3)
            if units else None,
            "hypotheses": escalation_hypotheses(block)}


def corrected(tests: dict) -> dict:
    adjusted = holm({k: v for k, v in tests.items() if v is not None})
    return {k: {"p": p, "p_holm": adjusted.get(k), "supported": adjusted.get(k, 1) < 0.05} for k, p in tests.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description="Analysis of deliberate review (C7) against C3")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--bench", type=Path, default=Path(__file__).resolve().parents[1] / "benchmark" / "cases")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--baseline", default="C3")
    ap.add_argument("--primary", default="C7")
    for group, default in (("real", "D5,D6"), ("fixed", "D6-fixed"), ("seeded", "D1-test,D4"),
                           ("clean", "D1-clean,D4-clean")):
        ap.add_argument(f"--{group}", default=default)
    ap.add_argument("--ensemble-real", default="D6", help="real-bug sets for H14 and H15")
    ap.add_argument("--escalation-seen", type=Path,
                    default=Path(__file__).resolve().parents[1] / "benchmark" / "escalation_seen.txt",
                    help="cases left out of H16 and H17")
    ap.add_argument("--only", type=Path, help="restrict to the case ids in this file")
    ap.add_argument("--exclude", type=Path, help="drop the case ids in this file, and their fixed counterparts")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(args.bench)}
    keep = set(args.only.read_text(encoding="utf-8").split()) if args.only else None
    drop = set(args.exclude.read_text(encoding="utf-8").split()) if args.exclude else set()
    drop |= {f"{d}-fixed" for d in drop}
    records, adjudications = load_runs(args.runs)
    records = [r for r in records if r.get("model") == args.model and "error" not in r
               and r.get("condition") != "C0" and r["case_id"] not in drop
               and (keep is None or r["case_id"] in keep)]
    records += merged(records, args.baseline)
    groups = {g: set(getattr(args, g).split(",")) for g in ("real", "fixed", "seeded", "clean")}
    regions = fix_regions(args.bench)
    result = analyse(records, cases, adjudications, regions, groups, args.baseline)
    primary = result["versus_" + args.baseline].get(args.primary)
    if primary:
        result["hypotheses"] = hypotheses(primary)
    narrow = dict(groups, real=set(args.ensemble_real.split(",")))
    cells, _ = score(records, cases, adjudications, regions)
    ensemble = f"{args.baseline}x3"
    if ensemble in cells:
        block = compare(cells[args.baseline], cells[ensemble], cases, narrow, random.Random(2041))
        result["ensemble"] = {"real_sets": sorted(narrow["real"]), "cases": len(cells[ensemble]),
                              "versus_" + args.baseline: block,
                              "summary": summary(cells[ensemble], cases, narrow),
                              "baseline_summary": summary(cells[args.baseline], cases, narrow),
                              "hypotheses": ensemble_hypotheses(block)}
    if f"{args.baseline}e" in cells and args.baseline in cells:
        seen = set(args.escalation_seen.read_text(encoding="utf-8").split())
        result["escalation"] = escalation(records, cells, cases, groups, seen, args.baseline)
    emit(result, args.out)


if __name__ == "__main__":
    main()
