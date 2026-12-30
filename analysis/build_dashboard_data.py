from __future__ import annotations

import argparse
import gzip
import json
import random
import statistics
from pathlib import Path

import yaml

from escalation_analysis import CONFIRMED, CONFIRMED_IN, DEFECTS, SCORED_IN, TP_IN, ratio
from reproduce import load_runs
from viewpoints_analysis import ARMS, cells, labelled

from reviewpilot.eval.benchmark import load_benchmark

ROOT = Path(__file__).resolve().parents[1]

NAMES = {"one review": "One review by Haiku", "three viewpoints": "Three viewpoints by Haiku",
         "escalation to Sonnet": "Haiku, then Sonnet when unsure", "Opus 5.6": "One review by Opus 5.6"}
MEASURES = {"found": (CONFIRMED, DEFECTS), "marked": (CONFIRMED_IN, DEFECTS), "right": (TP_IN, SCORED_IN)}


def study(runs: Path, folders: set[str], listed: Path) -> dict:
    cases = {c.id: c for c in load_benchmark(ROOT / "benchmark" / "cases")}
    ids = sorted(listed.read_text(encoding="utf-8").split())
    records, verdicts = load_runs(runs, folders)
    records = [r for r in labelled(records) if r["case_id"] in ids]
    table = cells(records, cases, verdicts)
    rows = []
    for arm in ARMS:
        mine = [r for r in records if r["arm"] == arm]
        if not mine:
            continue
        row = {"reviewer": NAMES[arm], "reviews": len(mine),
               "cost": statistics.mean(r["usage"]["cost_usd"] for r in mine),
               "seconds": statistics.median(r["wall_time_s"] for r in mine)}
        for name, (top, bottom) in MEASURES.items():
            rng, cell = random.Random(7), table[arm]
            draws = sorted(d for d in (ratio([cell[rng.choice(ids)] for _ in ids], top, bottom) for _ in range(4000))
                           if d is not None)
            row |= {name: ratio([cell[i] for i in ids], top, bottom), f"{name}_low": draws[len(draws) // 40],
                    f"{name}_high": draws[-len(draws) // 40]}
        rows.append(row)
    return {"bugs": len(ids), "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser(description="Pack the archived main evaluation into the dashboard's data files")
    ap.add_argument("runs", type=Path, help="runs folder of the results branch")
    ap.add_argument("--out", type=Path, default=ROOT / "dashboard" / "data")
    ap.add_argument("--study", nargs="+", help="run folders of a study on real bugs; packs only that study")
    ap.add_argument("--cases", type=Path, default=ROOT / "benchmark" / "escalation_test.txt")
    ap.add_argument("--title", default="A second opinion finds more real bugs")
    args = ap.parse_args()
    if args.study:
        packed = {"title": args.title} | study(args.runs, set(args.study), args.cases)
        (args.out / "real-bug-study.json").write_text(json.dumps(packed, indent=1) + "\n", encoding="utf-8")
        print(f"{packed['bugs']} bugs")
        return
    manifest = set((ROOT / "analysis" / "main-runs.txt").read_text(encoding="utf-8").split())
    records, adjudications = load_runs(args.runs, manifest)
    lines = "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records) + "\n"
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "main-evaluation.jsonl.gz").write_bytes(gzip.compress(lines.encode("utf-8"), 9, mtime=0))
    (args.out / "main-verdicts.yaml").write_text(
        yaml.safe_dump(adjudications, sort_keys=True, allow_unicode=True), encoding="utf-8")
    print(f"{len(records)} reviews")


if __name__ == "__main__":
    main()
