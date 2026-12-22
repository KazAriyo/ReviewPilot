from __future__ import annotations

import re
from dataclasses import dataclass, field

_ESCAPE = re.compile(r"\\(?:([0-3][0-7]{2})|(.))")
_ESCAPED = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}
_HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass
class DiffLine:
    kind: str
    text: str
    new_lineno: int | None


@dataclass
class Hunk:
    header: str
    lines: list[DiffLine] = field(default_factory=list)

    @property
    def new_lines(self) -> set[int]:
        return {l.new_lineno for l in self.lines if l.new_lineno is not None}

    @property
    def added_code_lines(self) -> list[int]:
        return [l.new_lineno for l in self.lines if l.kind == "+" and l.new_lineno and l.text.strip()]

    def render(self) -> str:
        out = [self.header]
        for l in self.lines:
            num = f"{l.new_lineno:>5}" if l.new_lineno is not None else "     "
            out.append(f"{num} {l.kind}{l.text}")
        return "\n".join(out)


@dataclass
class FilePatch:
    path: str
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def commentable_lines(self) -> set[int]:
        return set().union(*(h.new_lines for h in self.hunks))


def split_lines(text: str) -> list[str]:
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [l.removesuffix("\r") for l in lines]


def _unquote(p: str) -> str:
    raw = _ESCAPE.sub(lambda m: chr(int(m[1], 8)) if m[1] else _ESCAPED.get(m[2], m[2]), p[1:-1])
    return raw.encode("latin-1", "replace").decode("utf-8", "replace")


def _strip_prefix(p: str) -> str:
    p = p.split("\t")[0].strip()
    if len(p) > 1 and p[0] == p[-1] == '"':
        p = _unquote(p)
    return p[2:] if p.startswith(("a/", "b/")) else p


def _count(value: str | None) -> int:
    return 1 if value is None else int(value)


def parse_unified_diff(text: str) -> list[FilePatch]:
    files: list[FilePatch] = []
    cur: FilePatch | None = None
    hunk: Hunk | None = None
    new_no = 0
    old_left = new_left = 0

    for raw in split_lines(text):
        inside = hunk is not None and (old_left > 0 or new_left > 0)
        if not inside:
            if raw.startswith("diff --git ") or raw.startswith("Binary files"):
                cur, hunk = None, None
                continue
            if raw.startswith("--- "):
                hunk = None
                continue
            if raw.startswith("+++ "):
                path = _strip_prefix(raw[4:])
                cur = None if path == "/dev/null" else FilePatch(path)
                if cur:
                    files.append(cur)
                hunk = None
                continue
            m = _HUNK_RE.match(raw)
            if m and cur is not None:
                old_left, new_no, new_left = _count(m.group(1)), int(m.group(2)), _count(m.group(3))
                hunk = Hunk(header=raw)
                cur.hunks.append(hunk)
                continue
        if hunk is None or raw.startswith("\\"):
            continue
        kind, body = (raw[:1], raw[1:]) if raw else (" ", "")
        if kind == "-":
            old_left -= 1
            hunk.lines.append(DiffLine("-", body, None))
            continue
        if kind == "+":
            new_left -= 1
        else:
            old_left -= 1
            new_left -= 1
        hunk.lines.append(DiffLine("+" if kind == "+" else " ", body, new_no))
        new_no += 1

    return files
