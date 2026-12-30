from __future__ import annotations

import argparse
import json
from pathlib import Path


def merge(paths: list[Path], condition: str | None = None, model: str | None = None) -> list[dict]:
    kept: dict[tuple, dict] = {}
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            key = tuple(record.get(k) for k in ("condition", "model", "run", "case_id"))
            if (condition and key[0] != condition) or (model and key[1] != model.removeprefix("ollama/")):
                continue
            if key not in kept or "error" in kept[key]:
                kept[key] = record
    return [r for r in kept.values() if not (condition and "error" in r)]


def main() -> None:
    ap = argparse.ArgumentParser(description="Merge review records, one per case and run, completed reviews first")
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--condition", help="keep only completed reviews under this condition")
    ap.add_argument("--model")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    records = merge(args.files, args.condition, args.model)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    print(f"{len(records)} reviews")


if __name__ == "__main__":
    main()
