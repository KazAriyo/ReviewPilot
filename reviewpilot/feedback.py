from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Callable

from .converse import WITHDRAWN
from .ensemble import similarity, terms
from .github_client import is_own
from .models import Category, Finding

_COMMENT = re.compile(r"^\*\*(?P<title>.+?)\*\* · (?P<category>logic|security|quality) · [^\n]*\n\n(?P<message>[^\n]*)")
MAX_SHOWN = 10
MIN_SIMILARITY = 0.4


@dataclass(frozen=True)
class Rejected:
    path: str
    category: Category
    title: str
    message: str
    reason: str

    @property
    def words(self) -> frozenset[str]:
        return terms(Finding(file=self.path, line_start=1, line_end=1, category=self.category, title=self.title,
                             message=self.message))


def rejections(comments: list[dict], team_voted_down: Callable[[dict], bool] | None = None) -> list[Rejected]:
    withdrawn = {c.get("in_reply_to_id") for c in comments if is_own(c) and WITHDRAWN in (c.get("body") or "")}
    out: list[Rejected] = []
    for c in comments:
        if not is_own(c) or c.get("in_reply_to_id"):
            continue
        m = _COMMENT.match(c.get("body") or "")
        if not m:
            continue
        reactions = c.get("reactions") or {}
        down, up = int(reactions.get("-1", 0)), int(reactions.get("+1", 0))
        voted = down > up and team_voted_down is not None and team_voted_down(c)
        reason = "withdrawn after a reply" if c.get("id") in withdrawn else "voted down by the team" if voted else ""
        if reason:
            out.append(Rejected(c.get("path", ""), Category(m["category"]), m["title"], m["message"][:400], reason))
    return out


def similar(finding: Finding, rejected: list[Rejected]) -> Rejected | None:
    words = terms(finding)
    folder = PurePosixPath(finding.file).parent
    return next((r for r in rejected if r.category == finding.category and PurePosixPath(r.path).parent == folder
                 and similarity(words, r.words) >= MIN_SIMILARITY), None)


def feedback_text(rejected: list[Rejected], path: str) -> str:
    ranked = sorted(rejected, key=lambda r: r.path != path)[:MAX_SHOWN]
    return "\n".join(f"- {r.path} · {r.category.value} · {r.title}: {r.message} ({r.reason})" for r in ranked)
