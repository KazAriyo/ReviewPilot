from __future__ import annotations

import argparse
import json
from pathlib import Path

from reproduce import load_runs
from reviewpilot.eval.benchmark import load_benchmark

BENCH = Path(__file__).resolve().parents[1] / "benchmark" / "cases"


def review_args(ap: argparse.ArgumentParser) -> None:
    for flag, default, kind in (("--bench", BENCH, Path), ("--model", "claude-haiku-5-5", str),
                                ("--condition", "C6", str), ("--real", "D5,D2", str)):
        ap.add_argument(flag, type=kind, default=default)
    ap.add_argument("runs", type=Path)


def emit(result: dict, out: Path | None) -> None:
    text = json.dumps(result, indent=1)
    print(text)
    if out is not None:
        out.write_text(text, encoding="utf-8")


def load_reviews(args: argparse.Namespace, condition: str | None = None) -> tuple[dict, list[dict], dict]:
    cases = {c.id: c for c in load_benchmark(args.bench)}
    exclude = set(args.exclude.read_text(encoding="utf-8").split()) if args.exclude else set()
    records, adjudications = load_runs(args.runs)
    records = [r for r in records if r.get("model") == args.model and "error" not in r
               and r["case_id"] not in exclude and condition in (None, r.get("condition"))]
    return cases, records, adjudications
