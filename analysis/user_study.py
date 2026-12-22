from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import defaultdict
from itertools import product
from pathlib import Path
from statistics import mean, median, stdev, variance

import yaml
from scipy.stats import t as student, wilcoxon

SEED = 2061
RESAMPLES = 10000
SUS_BENCHMARK = 68
STUDY = Path(__file__).resolve().parent.parent / "study"


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def wilson(hits: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [math.nan, math.nan]
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)]


def t_mean(values: list[float]) -> list[float]:
    half = float(student.ppf(0.975, len(values) - 1)) * stdev(values) / math.sqrt(len(values))
    return [round(mean(values) - half, 1), round(mean(values) + half, 1)]


def by_participant(rows: list[dict], hit, seed: int = SEED) -> list[float] | None:
    people = defaultdict(list)
    for row in rows:
        people[row["participant"]].append(hit(row))
    if len(people) < 2:
        return None
    groups, rng, stats = list(people.values()), random.Random(seed), []
    for _ in range(RESAMPLES):
        drawn = [x for g in rng.choices(groups, k=len(groups)) for x in g]
        stats.append(sum(drawn) / len(drawn))
    stats.sort()
    return [round(stats[int(0.025 * RESAMPLES)], 3), round(stats[int(0.975 * RESAMPLES) - 1], 3)]


def bootstrap_mean(values: list[float], seed: int = SEED) -> list[float]:
    rng = random.Random(seed)
    stats = sorted(mean(rng.choices(values, k=len(values))) for _ in range(RESAMPLES))
    return [round(stats[int(0.025 * RESAMPLES)], 3), round(stats[int(0.975 * RESAMPLES) - 1], 3)]


def sign_flip_p(diffs: list[float]) -> float:
    observed = abs(mean(diffs))
    if len(diffs) <= 16:
        flips = [mean(s * d for s, d in zip(signs, diffs)) for signs in product((1, -1), repeat=len(diffs))]
    else:
        rng = random.Random(SEED)
        flips = [mean(rng.choice((1, -1)) * d for d in diffs) for _ in range(RESAMPLES)]
    return round(sum(abs(f) >= observed - 1e-12 for f in flips) / len(flips), 4)


def adjusted_test(differences: dict[str, float], arrangement: dict[str, frozenset]) -> dict | None:
    groups = defaultdict(list)
    for person, difference in differences.items():
        groups[arrangement[person]].append(difference)
    if len(groups) != 2 or min(map(len, groups.values())) < 2:
        return None
    a, b = groups.values()
    df = len(a) + len(b) - 2
    pooled = ((len(a) - 1) * variance(a) + (len(b) - 1) * variance(b)) / df
    error = math.sqrt(pooled * (1 / len(a) + 1 / len(b))) / 2
    effect = (mean(a) + mean(b)) / 2
    half = float(student.ppf(0.975, df)) * error
    p = 2 * float(student.sf(abs(effect) / error, df)) if error else (1.0 if effect == 0 else 0.0)
    return {"difference": round(effect, 3), "ci95": [round(effect - half, 3), round(effect + half, 3)],
            "p": round(p, 4)}


def paired_test(differences: dict[str, float], arrangement: dict[str, frozenset]) -> dict:
    diffs = list(differences.values())
    nonzero = [d for d in diffs if d != 0]
    p = round(float(wilcoxon(nonzero).pvalue), 4) if len(nonzero) >= 2 else None
    return {"n": len(diffs), "adjusted": adjusted_test(differences, arrangement),
            "mean_difference": round(mean(diffs), 3), "median_difference": round(median(diffs), 3),
            "ci95_mean": bootstrap_mean(diffs), "wilcoxon_p": p, "sign_flip_p": sign_flip_p(diffs)}


def tool_of(tasks: list[dict]) -> dict[tuple[str, str], bool]:
    return {(t["participant"], t["pr"]): t["tool"] == "1" for t in tasks}


def arrangements(tasks: list[dict]) -> dict[str, frozenset]:
    shown = defaultdict(set)
    for t in tasks:
        if t["tool"] == "1":
            shown[t["participant"]].add(t["pr"])
    return {person: frozenset(prs) for person, prs in shown.items()}


def per_participant(rows: list[dict], tool: dict, value) -> dict[str, float]:
    sums = defaultdict(lambda: {True: [], False: []})
    for row in rows:
        sums[row["participant"]][tool[(row["participant"], row["pr"])]].append(value(row))
    return {person: mean(v[True]) - mean(v[False]) for person, v in sorted(sums.items()) if v[True] and v[False]}


def complacency(detections: list[dict], tool: dict, keys: dict) -> dict:
    missed = {d["id"] for pr in keys.values() for d in pr["defects"] if d.get("tool_found") is False}
    split = {True: [], False: []}
    for row in detections:
        if row["defect"] in missed:
            split[tool[(row["participant"], row["pr"])]].append(row["found"] == "1")
    return {"defects_missed_by_tool": len(missed),
            "found_with_tool": [sum(split[True]), len(split[True])],
            "found_without_tool": [sum(split[False]), len(split[False])]}


def comment_shares(ratings: list[dict]) -> dict:
    wrong = [r for r in ratings if r["truth"] == "wrong"]
    right = [r for r in ratings if r["truth"] == "correct"]
    trusted = sum(r["rated"] == "correct" for r in wrong)
    useful = sum(r["useful"] == "useful" for r in right)
    acted = sum(r["action"] in ("fix", "investigate") for r in right)
    return {"over_trust": {"wrong_rated_correct": trusted, "wrong_comments": len(wrong),
                           "ci95": by_participant(wrong, lambda r: r["rated"] == "correct")},
            "useful": {"hits": useful, "n": len(right),
                       "ci95": by_participant(right, lambda r: r["useful"] == "useful")},
            "acted_on": {"hits": acted, "n": len(right),
                         "ci95": by_participant(right, lambda r: r["action"] in ("fix", "investigate"))}}


def sus_score(row: dict) -> float:
    total = 0
    for i in range(1, 11):
        answer = int(row[f"q{i}"])
        total += answer - 1 if i % 2 else 5 - answer
    return total * 2.5


def analyse(data: Path, keys_path: Path) -> dict:
    keys = yaml.safe_load(keys_path.read_text(encoding="utf-8"))
    blank = [d["id"] for pr in keys.values() for d in pr["defects"] if d.get("tool_found") is None]
    if blank:
        raise SystemExit(f"Fill in tool_found in {keys_path.name} first: {', '.join(blank)}")
    tasks = read_csv(data / "tasks.csv")
    detections = read_csv(data / "detections.csv")
    tool = tool_of(tasks)
    sus = [sus_score(r) for r in read_csv(data / "sus.csv")]
    minutes = {flag: [float(t["minutes"]) for t in tasks if (t["tool"] == "1") == flag] for flag in (True, False)}
    found = per_participant(detections, tool, lambda r: float(r["found"] == "1"))
    false_reports = per_participant(tasks, tool, lambda r: float(r["false_reports"]))
    return {
        "participants": len({t["participant"] for t in tasks}),
        "defects_found": paired_test(found, arrangements(tasks)),
        "false_reports": paired_test(false_reports, arrangements(tasks)),
        "minutes": {"with_tool": {"median": median(minutes[True]), "range": [min(minutes[True]), max(minutes[True])]},
                    "without_tool": {"median": median(minutes[False]),
                                     "range": [min(minutes[False]), max(minutes[False])]}},
        "complacency": complacency(detections, tool, keys),
        "comments": comment_shares(read_csv(data / "ratings.csv")),
        "sus": {"mean": round(mean(sus), 1), "ci95": t_mean(sus), "benchmark": SUS_BENCHMARK,
                "mean_at_benchmark": mean(sus) >= SUS_BENCHMARK, "above_benchmark": t_mean(sus)[0] > SUS_BENCHMARK},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyse the ReviewPilot user study with the plan in study/README.md.")
    ap.add_argument("data", type=Path, help="folder with tasks.csv, detections.csv, ratings.csv and sus.csv")
    ap.add_argument("--keys", type=Path, default=STUDY / "answer_keys.yaml")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    result = analyse(args.data, args.keys)
    text = json.dumps(result, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
