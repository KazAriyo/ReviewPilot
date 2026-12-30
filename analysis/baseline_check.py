from __future__ import annotations

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import emit
from reviewpilot.config import Config
from reviewpilot.diff import parse_unified_diff
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Category, Finding, Source
from reviewpilot.pipeline import static_baseline

ROOT = Path(__file__).resolve().parents[1]
RUFF = "F,E7,E9,B,S,BLE,SIM115,PLE,PLW,TRY,ARG,RUF"
SETS = {"50 seeded": ("D1-test", "D1-ext"), "clean changes": ("D1-clean", "D4-clean")}


def output(cmd: list[str], root: Path):
    done = subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=False)
    return json.loads(done.stdout or "null")


def finding(path: str, first: int, last: int, rule: str) -> Finding:
    return Finding(file=path.removeprefix("./"), line_start=max(1, first), line_end=max(1, first, last),
                   category=Category.QUALITY, title=rule[:200], message=rule, source=Source.PYLINT, rule_id=rule)


def stock_tools(case) -> dict[str, list[Finding]]:
    lines = {p.path: p.commentable_lines for p in parse_unified_diff(case.diff)}
    root = Path(case.repo)
    files = [f for f in lines if f.endswith(".py") and (root / f).is_file()]
    found = {"ReviewPilot's baseline (C0)": static_baseline(case.diff, root, Config())}
    bandit = output(["bandit", "-q", "-f", "json", *files], root) or {}
    found["Bandit"] = [finding(r["filename"], min(r["line_range"]), max(r["line_range"]), r["test_id"])
                       for r in bandit.get("results", [])]
    pylint = output(["pylint", "--rcfile=/dev/null", "--output-format=json", "--disable=all", "--enable=E,F,W",
                     "--score=n", "--persistent=n", *files], root) or []
    found["Pylint, every error and warning"] = [
        finding(r["path"], r["line"], r.get("endLine") or r["line"], r["symbol"]) for r in pylint]
    ruff = output(["ruff", "check", "--isolated", "--no-cache", "--output-format=json", f"--select={RUFF}",
                   "--exit-zero", *files], root) or []
    found["Ruff, bug and security rules"] = [
        finding(str(Path(r["filename"]).relative_to(root.resolve())), r["location"]["row"], r["end_location"]["row"],
                r["code"] or "syntax") for r in ruff]
    found = {name: [f for f in items if f.file in lines and
                    any(l in lines[f.file] for l in range(f.line_start, f.line_end + 1))]
             for name, items in found.items()}
    found["All of them together"] = [f for items in found.values() for f in items]
    return found


def main() -> None:
    ap = argparse.ArgumentParser(description="Stock static analysers on the benchmark, matched by location alone")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    cases = load_benchmark(ROOT / "benchmark" / "cases")
    recent = set((ROOT / "benchmark" / "escalation_test.txt").read_text(encoding="utf-8").split())
    groups = {name: [c for c in cases if c.set in sets] for name, sets in SETS.items()}
    groups["107 recent real bugs"] = [c for c in cases if c.id in recent]
    result: dict = {}
    with ThreadPoolExecutor(4) as pool:
        for group, members in groups.items():
            for case, found in zip(members, pool.map(stock_tools, members)):
                for tool, items in found.items():
                    row = result.setdefault(tool, {}).setdefault(group, {"found": 0, "defects": 0, "comments": 0})
                    hits = score_case(case, items, strict_category=False).detected
                    row["found"] += sum(hits.values())
                    row["defects"] += len(hits)
                    row["comments"] += len(items)
    for rows in result.values():
        for row in rows.values():
            row["recall"] = round(row["found"] / row["defects"], 3) if row["defects"] else None
    emit(result, args.out)


if __name__ == "__main__":
    main()
