from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter
from pathlib import Path

SEED = 2063
RESAMPLES = 5000
KINDS = {"S": "seeded", "J": "judge", "W": "witness"}


def read_labels(path: Path) -> dict[str, str]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["id"]: r["label"] for r in rows}


def kappa(pairs: list[tuple[str, str]]) -> float:
    n = len(pairs)
    if n == 0:
        return float("nan")
    observed = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(first[k] * second[k] for k in set(first) | set(second)) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def interval(pairs: list[tuple[str, str]]) -> list[float]:
    rng = random.Random(SEED)
    values = sorted(kappa(rng.choices(pairs, k=len(pairs))) for _ in range(RESAMPLES))
    values = [v for v in values if not math.isnan(v)]
    return [round(values[int(0.025 * len(values))], 3), round(values[int(0.975 * len(values)) - 1], 3)]


def summary(pairs: list[tuple[str, str]]) -> dict:
    return {"n": len(pairs), "agreement": round(sum(a == b for a, b in pairs) / len(pairs), 3),
            "kappa": round(kappa(pairs), 3), "ci95": interval(pairs)}


def compare(first: dict[str, str], second: dict[str, str], drop_unsure: bool = True) -> dict:
    shared = sorted(set(first) & set(second))
    if drop_unsure:
        shared = [i for i in shared if "unsure" not in (first[i], second[i])]
    pairs = {i: (first[i], second[i]) for i in shared}
    result = {"all": summary(list(pairs.values())) if pairs else {"n": 0}}
    for prefix, kind in KINDS.items():
        subset = [p for i, p in pairs.items() if i.startswith(prefix)]
        if subset:
            result[kind] = summary(subset)
    result["disagreements"] = [i for i, (a, b) in pairs.items() if a != b]
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Cohen's kappa between two human raters' exported labels.")
    ap.add_argument("first", type=Path, help="JSON lines exported from the main labelling page")
    ap.add_argument("second", type=Path, help="JSON lines exported from the second-rater page")
    ap.add_argument("--keep-unsure", action="store_true")
    args = ap.parse_args()
    result = compare(read_labels(args.first), read_labels(args.second), not args.keep_unsure)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
