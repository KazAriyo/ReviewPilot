from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from reviewpilot.models import Category, Finding

HEDGES = re.compile(r"\b(could|might|may|possibly|potentially|perhaps|consider|unclear|assum\w*|likely|appears?|"
                    r"seems?|if ever|in some cases|edge case)\b", re.I)
ASSERTIONS = re.compile(r"\b(always|never|will|raises?|crash\w*|returns? (?:the )?wrong|incorrect(?:ly)?|"
                        r"off-by-one|instead of)\b", re.I)
CODE = re.compile(r"`([^`\n]{1,80})`")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
KEYWORDS = frozenset("""False None True and as assert async await break class continue def del elif else except
finally for from global if import in is lambda nonlocal not or pass raise return try while with yield self cls
str int float bool list dict set tuple len print isinstance type object""".split())
FEATURES = ("severity", "confidence", "logic", "security", "quality", "has_cwe", "has_suggestion", "log_words",
            "hedges", "assertions", "names", "span", "static_nearby", "position")


def mentioned_names(text: str) -> set[str]:
    names = set()
    for snippet in CODE.findall(text):
        names.update(n for n in NAME.findall(snippet) if n not in KEYWORDS and len(n) > 1)
    return names


@dataclass
class Context:
    code: str = ""
    static_lines: dict[str, set[int]] = field(default_factory=dict)
    changed: dict[str, tuple[int, int]] = field(default_factory=dict)


def features(f: Finding, review: list[Finding], ctx: Context) -> dict[str, float]:
    text = f"{f.title}. {f.message}"
    names = mentioned_names(text)
    code_names = set(NAME.findall(ctx.code))
    grounded = sum(n in code_names for n in names)
    order = sorted(review, key=lambda x: (-x.severity.rank, -x.confidence))
    rank = next((i for i, x in enumerate(order) if x is f), len(order))
    first, last = ctx.changed.get(f.file, (f.line_start, f.line_end))
    width = max(last - first, 1)
    static = ctx.static_lines.get(f.file, set())
    return {
        "severity": float(f.severity.rank),
        "confidence": f.confidence,
        "logic": float(f.category == Category.LOGIC),
        "security": float(f.category == Category.SECURITY),
        "quality": float(f.category == Category.QUALITY),
        "has_cwe": float(bool(f.cwe)),
        "has_suggestion": float(bool(f.suggestion)),
        "log_words": math.log1p(len(text.split())),
        "hedges": float(len(HEDGES.findall(text))),
        "assertions": float(len(ASSERTIONS.findall(text))),
        "names": float(len(names)),
        "grounded": grounded / len(names) if names else 1.0,
        "ungrounded": float(len(names) - grounded),
        "span": math.log1p(f.line_end - f.line_start),
        "rank": float(rank),
        "comments": float(len(review)),
        "static_nearby": float(any(abs(line - f.line_start) <= 3 for line in static)),
        "position": min(max((f.line_start - first) / width, 0.0), 1.0),
    }
