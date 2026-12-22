from __future__ import annotations

import argparse
from pathlib import Path

from common import BENCH, emit
from escalation_analysis import is_inline
from reproduce import load_runs
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Finding

SETUPS = {"C0": "semgrep+pylint", "C1": "claude-haiku-5-5", "C2": "claude-haiku-5-5", "C3": "claude-haiku-5-5"}


def tally(records: list[dict], cases: dict, adjudications: dict, sets: set[str], keep=lambda f: True, *,
          strict: bool = True, judged: bool = True, category: str | None = None) -> dict:
    found = defects = right = wrong = 0
    for rec in records:
        case = cases[rec["case_id"]]
        if case.set not in sets or (category and all(d.category.value != category for d in case.defects)):
            continue
        findings = [f for f in map(Finding.model_validate, rec.get("findings", [])) if keep(f)]
        s = score_case(case, findings, strict_category=strict,
                       adjudications=adjudications.get(case.id, {}) if judged else {})
        found += sum((s.confirmed if judged else s.detected).values())
        defects += s.n_defects
        right += len(s.tp_findings)
        wrong += len(s.false_positives)
    return {"found": found, "defects": defects, "recall": round(found / defects, 3) if defects else None,
            "right": right, "wrong": wrong, "precision": round(right / (right + wrong), 3) if right + wrong else None}


def views(records: list[dict], cases: dict, adjudications: dict) -> dict:
    def score(sets, *args, **kwargs):
        return tally(records, cases, adjudications, set(sets), *args, **kwargs)
    return {
        "seeded": score(["D1-test"]),
        "seeded_with_clean_changes": score(["D1-test", "D1-clean"]),
        "seeded_any_category": score(["D1-test"], strict=False),
        "seeded_by_category": {c: score(["D1-test"], category=c) for c in ("logic", "security", "quality")},
        "seeded_inline_only": score(["D1-test"], is_inline),
        "real": score(["D2"]),
        "real_location_only": score(["D2"], judged=False),
        "real_inline_only": score(["D2"], is_inline),
        "recent": score(["D5"]),
        "recent_inline_only": score(["D5"], is_inline),
    }


def report(records: list[dict], cases: dict, adjudications: dict) -> dict:
    return {condition: views([r for r in records if r["condition"] == condition and r["model"] == model],
                             cases, adjudications) for condition, model in SETUPS.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description="How the main results change under other scoring choices")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parent / "main-runs.txt")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = {c.id: c for c in load_benchmark(BENCH)}
    records, adjudications = load_runs(args.runs, set(args.manifest.read_text(encoding="utf-8").split()))
    emit(report(records, cases, adjudications), args.out)


if __name__ == "__main__":
    main()
