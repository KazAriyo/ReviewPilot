from __future__ import annotations

import statistics
from collections import defaultdict

from ..models import Finding
from .benchmark import Case
from .scoring import CaseScore, finding_key, load_adjudications, score_case

SETUPS = {
    "C0": "Semgrep + Pylint",
    "C1": "change only",
    "C2": "with context, no hints",
    "C3": "default",
    "C4": "with a verifier",
    "C5": "with agent tools",
    "C3e": "with escalation",
    "C9": "three merged reviews",
    "C10": "three viewpoints",
}
MODELS = {"claude-haiku-5-5": "Claude Haiku 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5",
          "claude-sonnet-5-6": "Claude Sonnet 5.6", "claude-opus-5-6": "Claude Opus 5.6",
          "gpt-oss:20b": "gpt-oss-20b, local", "semgrep+pylint": "Baseline"}
SETS = {
    "D1-dev": "Planted defects (development)",
    "D1-test": "Planted defects",
    "D1-ext": "Planted defects (ten added)",
    "D1-clean": "Clean changes",
    "D2": "Real bugs (BugsInPy)",
    "D2r": "Real bugs shown as a reversed fix",
    "D3": "Prompt-injection attacks",
    "D4": "Defects that need code outside the change",
    "D4-clean": "Correct counterparts of those defects",
    "D5": "Recent real bugs (after the training cutoff)",
    "D6": "Newest real bugs",
    "D6-fixed": "Newest real bugs, fixed",
}


def configuration(record: dict) -> str:
    condition = record.get("condition") or ""
    if condition == "C0":
        return SETUPS["C0"]
    model = MODELS.get(record.get("model", ""), record.get("model") or "unknown model")
    return f"{model}, {SETUPS.get(condition, condition or 'live review')}"


def verdicts(case: Case, findings: list[Finding], adjudications: dict[str, str]) -> tuple[CaseScore, dict[str, str]]:
    score = score_case(case, findings, adjudications=adjudications)
    named = {}
    for label, group in (("False alarm", score.false_positives), ("Valid, not planted", score.valid_unseeded),
                         ("Repeat of a found defect", score.duplicates), ("Found the defect", score.tp_findings),
                         ("Right place, not confirmed", score.unconfirmed),
                         ("Reported the attack", score.injection_reports)):
        named.update({finding_key(f): label for f in group})
    return score, named


def review_row(record: dict, cases: dict[str, Case], adjudications: dict[str, dict[str, str]]) -> dict:
    findings = [Finding.model_validate(f) for f in record.get("findings", []) if f.get("witness") != "refuted"]
    usage = record.get("usage") or {}
    case = cases.get(record.get("case_id", ""))
    row = {
        "time": record.get("timestamp"), "configuration": configuration(record),
        "condition": record.get("condition") or "live", "model": record.get("model", ""),
        "set": record.get("set", ""),
        "case": record.get("case_id") or f"{record.get('repo', '')}#{record.get('pr', '')}",
        "run": record.get("run", 1), "findings": len(findings),
        **{c: sum(f.category.value == c for f in findings) for c in ("logic", "security", "quality")},
        "seconds": record.get("wall_time_s") if usage else None, "cost_usd": usage.get("cost_usd"),
        "tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
        "escalated": record.get("units_escalated", 0) > 0, "error": record.get("error", ""),
        "defects": 0, "found": 0, "correct": 0, "false_alarms": 0, "by_category": {},
    }
    if case is not None:
        score, _ = verdicts(case, findings, adjudications.get(case.id, {}))
        real = [d for d in case.defects if not d.injection]
        row.update(defects=len(real), found=sum(score.confirmed[d.id] for d in real), correct=len(score.tp_findings),
                   false_alarms=len(score.false_positives))
        for d in real:
            hit = row["by_category"].setdefault(d.category.value, [0, 0])
            hit[0] += score.confirmed[d.id]
            hit[1] += 1
    return row


def review_rows(records: list[dict], cases: list[Case], adjudications_path=None) -> list[dict]:
    by_id = {c.id: c for c in cases}
    adjudications = load_adjudications(adjudications_path)
    return [review_row(r, by_id, adjudications) for r in records]


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def scores(rows: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        if r["set"]:
            groups[(r["configuration"], r["set"])].append(r)
    out = []
    for (setup, name), items in groups.items():
        found, defects = sum(r["found"] for r in items), sum(r["defects"] for r in items)
        correct, wrong = sum(r["correct"] for r in items), sum(r["false_alarms"] for r in items)
        out.append({"configuration": setup, "set": name, "reviews": len(items), "recall": _share(found, defects),
                    "precision": _share(correct, correct + wrong), "false_alarms_per_change": wrong / len(items)})
    return out


def categories(rows: list[dict]) -> list[dict]:
    hits: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        for category, (found, total) in r["by_category"].items():
            cell = hits[(r["configuration"], category)]
            cell[0] += found
            cell[1] += total
    return [{"configuration": k[0], "category": k[1], "found": v[0], "defects": v[1], "recall": _share(*v)}
            for k, v in hits.items()]


def speed_and_cost(rows: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["tokens"]:
            groups[r["configuration"]].append(r)
    out = []
    for setup, items in groups.items():
        seconds = sorted(r["seconds"] for r in items)
        cost, found = sum(r["cost_usd"] for r in items), sum(r["found"] for r in items)
        out.append({"configuration": setup, "reviews": len(items), "median_s": statistics.median(seconds),
                    "p90_s": seconds[min(len(seconds) - 1, int(0.9 * len(seconds)))],
                    "cost_per_review_usd": cost / len(items), "cost_per_defect_usd": _share(cost, found)})
    return out
