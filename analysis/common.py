from __future__ import annotations

import argparse
import json
from pathlib import Path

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
