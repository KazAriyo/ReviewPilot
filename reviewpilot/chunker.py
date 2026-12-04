"""Split a pull request into review units small enough for the model.

Evidence (Kumar, Bararia & Raj, 2026) shows LLM review quality collapses on large diffs,
so each unit is one file, and files over the token budget are split by hunk.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .diff import FilePatch, Hunk


def estimate_tokens(text: str) -> int:
    """Rough token estimate (about 4 characters per token for code)."""
    return max(1, len(text) // 4)


@dataclass
class ReviewUnit:
    patch: FilePatch
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.patch.path

    def render(self) -> str:
        return "\n".join(h.render() for h in self.hunks)

    @property
    def commentable_lines(self) -> set[int]:
        s: set[int] = set()
        for h in self.hunks:
            s |= {l.new_lineno for l in h.lines if l.new_lineno is not None}
        return s


def make_units(patches: list[FilePatch], max_tokens: int) -> list[ReviewUnit]:
    units: list[ReviewUnit] = []
    for p in patches:
        if not p.hunks:
            continue
        cur = ReviewUnit(patch=p)
        used = 0
        for h in p.hunks:
            t = estimate_tokens(h.render())
            if cur.hunks and used + t > max_tokens:
                units.append(cur)
                cur = ReviewUnit(patch=p)
                used = 0
            cur.hunks.append(h)
            used += t
        if cur.hunks:
            units.append(cur)
    return units
