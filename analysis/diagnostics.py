from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from common import emit, review_args
from reproduce import load_runs
from reviewpilot.eval.benchmark import Case, load_benchmark
from reviewpilot.eval.scoring import finding_key, location_matches, score_case
from reviewpilot.models import Finding

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
CONFIRMED = "correct"
FALSE = ("wrong reason", "elsewhere", "clean change")


def changed_lines(diff: str) -> tuple[dict[str, set[int]], dict[str, list[tuple[int, int]]]]:
    added: dict[str, set[int]] = defaultdict(set)
    hunks: dict[str, list[tuple[int, int]]] = defaultdict(list)
    path, line = "", 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else raw[4:]
            continue
        head = HUNK.match(raw)
        if head:
            line = int(head[1])
            hunks[path].append((line, line + max(int(head[2] or 1), 1) - 1))
            continue
        if not path or raw.startswith(("---", "\\")):
            continue
        if raw.startswith("+"):
            added[path].add(line)
            line += 1
        elif raw.startswith(" "):
            line += 1
    return added, hunks


def where(f: Finding, added: dict, hunks: dict) -> str:
    span = set(range(f.line_start - 3, f.line_end + 4))
    if span & added.get(f.file, set()):
        return "changed lines"
    if any(f.overlaps(a, b) for a, b in hunks.get(f.file, [])):
        return "hunk context"
    return "outside the diff"


def status_of(case: Case, f: Finding, scored, verdicts: dict) -> str:
    key = finding_key(f)
    if not case.defects:
        return "clean change"
    if key in {finding_key(x) for x in scored.tp_findings}:
        needs_judge = any(d.confirm for d in case.defects)
        return CONFIRMED if not needs_judge or verdicts.get(key) == "correct" else "unjudged"
    if verdicts.get(key) == "wrong_reason":
        return "wrong reason"
    if key in {finding_key(x) for x in scored.duplicates}:
        return "duplicate"
    return "elsewhere"


def rows_for(records: list[dict], cases: dict, adjudications: dict) -> list[dict]:
    rows = []
    for rec in records:
        if "error" in rec or rec.get("condition") == "C0":
            continue
        case = cases[rec["case_id"]]
        added, hunks = changed_lines(case.diff)
        verdicts = adjudications.get(case.id, {})
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        scored = score_case(case, findings, adjudications=verdicts)
        for f in findings:
            near = bool(location_matches(case, f, 5, False))
            rows.append({"case": case.id, "set": case.set, "model": rec["model"], "run": rec.get("run"),
                         "condition": rec["condition"], "file": f.file, "start": f.line_start, "end": f.line_end,
                         "category": f.category.value, "severity": f.severity.value,
                         "confidence": f.confidence, "where": where(f, added, hunks), "near_defect": near,
                         "status": status_of(case, f, scored, verdicts), "title": f.title})
        for d in case.defects:
            if not scored.confirmed.get(d.id) and not d.injection:
                rows.append({"case": case.id, "set": case.set, "model": rec["model"], "run": rec.get("run"),
                             "condition": rec["condition"], "missed": d.id, "category": d.category.value,
                             "findings_in_case": len(findings),
                             "near_miss": any(location_matches(case, f, 5, False) for f in findings)})
    return rows


def agreement(rows: list[dict]) -> None:
    groups = defaultdict(list)
    for r in rows:
        if "missed" not in r:
            groups[(r["model"], r["condition"], r["case"])].append(r)
    for group in groups.values():
        runs = {r["run"] for r in group}
        for r in group:
            r["agreeing_runs"] = len({o["run"] for o in group if o["file"] == r["file"]
                                      and abs(o["start"] - r["start"]) <= 3}) if len(runs) > 1 else None


def precision_by(rows: list[dict], key: str, sets: set[str]) -> dict:
    table: dict = defaultdict(lambda: [0, 0])
    for r in rows:
        if "missed" in r or r["set"] not in sets or r["status"] in ("duplicate", "unjudged"):
            continue
        table[str(r.get(key))][0] += r["status"] == CONFIRMED
        table[str(r.get(key))][1] += 1
    return {k: {"right": v[0], "comments": v[1], "precision": round(v[0] / v[1], 3)} for k, v in sorted(table.items())}


def misses(rows: list[dict], sets: set[str]) -> dict:
    missed = [r for r in rows if "missed" in r and r["set"] in sets]
    return {"missed": len(missed), "with_a_comment_near_the_defect": sum(r["near_miss"] for r in missed),
            "with_no_comment_at_all": sum(r["findings_in_case"] == 0 for r in missed)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Exploratory error analysis of review comments (not pre-registered)")
    review_args(ap)
    ap.add_argument("--rows", type=Path, help="write one JSON line per comment and per missed defect")
    args = ap.parse_args()
    records, adjudications = load_runs(args.runs)
    records = [r for r in records if r.get("model") == args.model and r.get("condition") == args.condition]
    rows = rows_for(records, {c.id: c for c in load_benchmark(args.bench)}, adjudications)
    agreement(rows)
    real = set(args.real.split(","))
    report = {key: precision_by(rows, key, real)
              for key in ("where", "category", "severity", "agreeing_runs", "status", "near_defect")}
    report["confidence"] = precision_by([{**r, "confidence": round(r["confidence"], 1)} if "confidence" in r else r
                                         for r in rows], "confidence", real)
    report["misses"] = misses(rows, real)
    emit(report, None)
    if args.rows:
        args.rows.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


if __name__ == "__main__":
    main()
