from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Finding, Severity

RANK = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2}
STOP = frozenset("the a an of to in is it this that and or for on be with as by not are if when may can will its "
                 "from at which".split())


@dataclass
class Agreement:
    finding: Finding
    votes: int
    samples: int
    support: float

    @property
    def majority(self) -> bool:
        return 2 * self.votes > self.samples


def terms(f: Finding) -> frozenset[str]:
    text = f"{f.title} {f.message}".lower()
    return frozenset(w for w in re.findall(r"[a-z_][a-z0-9_]+", text) if len(w) > 2 and w not in STOP)


def similarity(a: frozenset[str], b: frozenset[str]) -> float:
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def merge_samples(samples: list[list[Finding]], tolerance: int = 0, min_similarity: float = 0.2) -> list[Agreement]:
    groups: list[list[tuple[int, Finding, frozenset[str]]]] = []
    for index, findings in enumerate(samples):
        for f in findings:
            words = terms(f)
            hits = [g for g in groups if any(
                o.file == f.file and f.overlaps(o.line_start, o.line_end, tolerance)
                and similarity(words, w) >= min_similarity for _, o, w in g)]
            merged = [(index, f, words)]
            for g in hits:
                merged.extend(g)
                groups.remove(g)
            groups.append(merged)
    out = []
    for g in groups:
        best: dict[int, float] = {}
        for index, f, _ in g:
            best[index] = max(best.get(index, 0.0), f.confidence)
        lead = max((f for _, f, _ in g), key=lambda f: (f.confidence, RANK[f.severity]))
        out.append(Agreement(lead, len(best), len(samples), sum(best.values()) / len(samples)))
    out.sort(key=lambda a: (-a.votes, -RANK[a.finding.severity], -a.support))
    return out
