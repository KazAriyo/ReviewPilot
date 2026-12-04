"""Parse unified diffs (as returned by the GitHub API or `git diff`) into structured patches.

Only the new side (the code after the change) is reviewed, so each hunk keeps the
new-side line number of every line. Those numbers are what GitHub needs to place a
review comment and what the scorer compares against ground truth.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


@dataclass
class DiffLine:
    kind: str  # "+", "-" or " "
    text: str
    new_lineno: int | None  # None for removed lines
    old_lineno: int | None  # None for added lines


@dataclass
class Hunk:
    header: str
    new_start: int
    new_len: int
    lines: list[DiffLine] = field(default_factory=list)

    @property
    def added_lines(self) -> set[int]:
        return {l.new_lineno for l in self.lines if l.kind == "+" and l.new_lineno}

    @property
    def new_range(self) -> tuple[int, int]:
        return self.new_start, max(self.new_start, self.new_start + self.new_len - 1)

    def render(self) -> str:
        """Render the hunk with explicit new-side line numbers for the model."""
        out = [self.header]
        for l in self.lines:
            num = f"{l.new_lineno:>5}" if l.new_lineno is not None else "     "
            out.append(f"{num} {l.kind}{l.text}")
        return "\n".join(out)


@dataclass
class FilePatch:
    path: str
    old_path: str | None
    hunks: list[Hunk] = field(default_factory=list)
    is_deleted: bool = False
    is_binary: bool = False

    @property
    def added_lines(self) -> set[int]:
        s: set[int] = set()
        for h in self.hunks:
            s |= h.added_lines
        return s

    @property
    def commentable_lines(self) -> set[int]:
        """Every new-side line that appears in the diff (added or context)."""
        s: set[int] = set()
        for h in self.hunks:
            s |= {l.new_lineno for l in h.lines if l.new_lineno is not None}
        return s


def _strip_prefix(p: str) -> str:
    p = p.strip()
    if p.startswith(("a/", "b/")):
        return p[2:]
    return p


def parse_unified_diff(text: str) -> list[FilePatch]:
    files: list[FilePatch] = []
    cur: FilePatch | None = None
    hunk: Hunk | None = None
    old_no = new_no = 0
    old_path: str | None = None

    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            cur, hunk, old_path = None, None, None
            continue
        if raw.startswith("Binary files"):
            if cur is not None:
                cur.is_binary = True
            continue
        if raw.startswith("--- "):
            p = raw[4:].split("\t")[0]
            old_path = None if p.strip() == "/dev/null" else _strip_prefix(p)
            hunk = None
            continue
        if raw.startswith("+++ "):
            p = raw[4:].split("\t")[0]
            deleted = p.strip() == "/dev/null"
            path = old_path if deleted else _strip_prefix(p)
            cur = FilePatch(path=path or "", old_path=old_path, is_deleted=deleted)
            files.append(cur)
            hunk = None
            continue
        m = _HUNK_RE.match(raw)
        if m and cur is not None:
            old_no = int(m.group(1))
            new_no = int(m.group(3))
            new_len = int(m.group(4)) if m.group(4) is not None else 1
            hunk = Hunk(header=raw, new_start=new_no, new_len=new_len)
            cur.hunks.append(hunk)
            continue
        if hunk is None:
            continue
        if raw.startswith("\\"):  # "\ No newline at end of file"
            continue
        kind, body = (raw[:1], raw[1:]) if raw else (" ", "")
        if kind == "+":
            hunk.lines.append(DiffLine("+", body, new_no, None))
            new_no += 1
        elif kind == "-":
            hunk.lines.append(DiffLine("-", body, None, old_no))
            old_no += 1
        else:
            hunk.lines.append(DiffLine(" ", body, new_no, old_no))
            new_no += 1
            old_no += 1

    return [f for f in files if f.path and not f.is_deleted and not f.is_binary]
