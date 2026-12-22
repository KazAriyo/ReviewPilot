from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import yaml

from reproduce import load_runs

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser(description="Pack the archived main evaluation into the dashboard's data files")
    ap.add_argument("runs", type=Path, help="runs folder of the results branch")
    ap.add_argument("--out", type=Path, default=ROOT / "dashboard" / "data")
    args = ap.parse_args()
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
