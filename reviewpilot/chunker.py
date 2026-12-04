from __future__ import annotations

from dataclasses import dataclass, field

from .diff import FilePatch, Hunk


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


@dataclass
class ReviewUnit:
    patch: FilePatch
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.patch.path

    @property
    def commentable_lines(self) -> set[int]:
        return set().union(*(h.new_lines for h in self.hunks))

    def render(self) -> str:
        return "\n".join(h.render() for h in self.hunks)


def make_units(patches: list[FilePatch], max_tokens: int) -> list[ReviewUnit]:
    units: list[ReviewUnit] = []
    for p in patches:
        cur = ReviewUnit(p)
        used = 0
        for h in p.hunks:
            t = estimate_tokens(h.render())
            if cur.hunks and used + t > max_tokens:
                units.append(cur)
                cur, used = ReviewUnit(p), 0
            cur.hunks.append(h)
            used += t
        if cur.hunks:
            units.append(cur)
    return units
