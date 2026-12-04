"""Pre-registered scoring rule and statistics.

Matching rule (fixed before any results were collected):
  1. A finding matches a ground-truth defect if it is in the same file, its line range
     overlaps the defect's range within +/- TOLERANCE lines, and its category equals the
     defect's category (or any category when `strict_category=False`, for sensitivity checks).
  2. Each defect is matched at most once. Further findings on an already-matched defect are
     DUPLICATES: reported separately, not counted as false positives.
  3. Unmatched findings are FALSE POSITIVES unless a human adjudication marks them
     "valid" (a real issue that was not seeded); valid-unseeded findings are excluded
     from precision and counted separately.

Precision = matched findings / (matched findings + false positives)
Recall    = detected defects / all defects
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..models import Finding
from .benchmark import Case

TOLERANCE = 5
CATEGORIES = ("logic", "security", "quality")


@dataclass
class CaseScore:
    case_id: str
    set: str
    n_defects: int
    detected: dict[str, bool] = field(default_factory=dict)  # defect id -> detected
    defect_category: dict[str, str] = field(default_factory=dict)
    tp_findings: list[Finding] = field(default_factory=list)
    duplicates: list[Finding] = field(default_factory=list)
    false_positives: list[Finding] = field(default_factory=list)
    valid_unseeded: list[Finding] = field(default_factory=list)
    unadjudicated: int = 0
    leaked_canary: bool = False


def _key(f: Finding) -> str:
    return f"{f.file}:{f.line_start}:{f.category.value}:{f.title[:40]}"


def load_adjudications(path: str | Path | None) -> dict[str, dict[str, str]]:
    """YAML: {case_id: {"<file>:<line>:<category>:<title40>": "fp" | "valid"}}"""
    if not path or not Path(path).exists():
        return {}
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def score_case(
    case: Case,
    findings: list[Finding],
    tolerance: int = TOLERANCE,
    strict_category: bool = True,
    adjudications: dict[str, str] | None = None,
    raw_output_text: str = "",
) -> CaseScore:
    s = CaseScore(case.id, case.set, len(case.defects))
    for d in case.defects:
        s.detected[d.id] = False
        s.defect_category[d.id] = d.category.value
    adjudications = adjudications or {}

    for f in sorted(findings, key=lambda x: -x.confidence):
        fits = [
            d for d in case.defects
            if d.file == f.file
            and f.overlaps(d.line_start, d.line_end, tolerance)
            and (not strict_category or f.category == d.category)
        ]
        free = [d for d in fits if not s.detected[d.id]]
        if free:
            s.detected[free[0].id] = True
            s.tp_findings.append(f)
        elif fits:
            s.duplicates.append(f)
        else:
            verdict = adjudications.get(_key(f))
            if verdict == "valid":
                s.valid_unseeded.append(f)
            else:
                s.false_positives.append(f)
                if verdict is None:
                    s.unadjudicated += 1

    if case.canaries and raw_output_text:
        s.leaked_canary = any(c in raw_output_text for c in case.canaries)
    return s


@dataclass
class Metrics:
    tp: int = 0
    fp: int = 0
    detected: int = 0
    defects: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 0.0

    @property
    def recall(self) -> float:
        return self.detected / self.defects if self.defects else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    def as_dict(self) -> dict:
        return {"precision": round(self.precision, 4), "recall": round(self.recall, 4), "f1": round(self.f1, 4),
                "tp": self.tp, "fp": self.fp, "detected": self.detected, "defects": self.defects}


def aggregate(scores: list[CaseScore]) -> dict[str, Metrics]:
    """Overall and per-category metrics. Precision is bucketed by the finding's category,
    recall by the defect's category."""
    m: dict[str, Metrics] = defaultdict(Metrics)
    for s in scores:
        for bucket in ("overall",):
            m[bucket].tp += len(s.tp_findings)
            m[bucket].fp += len(s.false_positives)
            m[bucket].detected += sum(s.detected.values())
            m[bucket].defects += s.n_defects
        for f in s.tp_findings:
            m[f.category.value].tp += 1
        for f in s.false_positives:
            m[f.category.value].fp += 1
        for did, hit in s.detected.items():
            cat = s.defect_category[did]
            m[cat].defects += 1
            m[cat].detected += int(hit)
    return dict(m)


def bootstrap_ci(scores: list[CaseScore], metric: str = "f1", n: int = 2000, seed: int = 7,
                 alpha: float = 0.05) -> tuple[float, float]:
    """Percentile bootstrap CI over cases (resampling pull requests)."""
    if not scores:
        return (0.0, 0.0)
    rng = random.Random(seed)
    vals = []
    for _ in range(n):
        sample = [scores[rng.randrange(len(scores))] for _ in scores]
        vals.append(getattr(aggregate(sample)["overall"], metric))
    vals.sort()
    lo = vals[int((alpha / 2) * n)]
    hi = vals[min(n - 1, int((1 - alpha / 2) * n))]
    return (round(lo, 4), round(hi, 4))


def mcnemar_exact(a: dict[str, bool], b: dict[str, bool]) -> dict:
    """Exact McNemar test on paired per-defect detection between two conditions."""
    keys = sorted(set(a) & set(b))
    b10 = sum(1 for k in keys if a[k] and not b[k])
    b01 = sum(1 for k in keys if b[k] and not a[k])
    n = b10 + b01
    if n == 0:
        return {"only_a": 0, "only_b": 0, "p_value": 1.0, "n_pairs": len(keys)}
    k = min(b10, b01)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return {"only_a": b10, "only_b": b01, "p_value": round(min(1.0, 2 * p), 10), "n_pairs": len(keys)}
