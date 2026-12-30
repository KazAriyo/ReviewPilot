from __future__ import annotations

import ast
import builtins
import fnmatch
import keyword
import math
import re
import warnings
from collections import Counter, OrderedDict
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path

from .chunker import ReviewUnit, estimate_tokens
from .diff import split_lines

_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", "build", "dist", ".mypy_cache"}
_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_NOT_USER_CODE = set(dir(builtins)) | set(keyword.kwlist)
_DEF_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
MAX_ENCLOSING_LINES = 300
_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
MAX_NEIGHBOUR_LINES = 80
MAX_CALLERS = 4
COMMON_NAME = 40
CLIPPED_LINES = 30
LARGEST_SHARE = 0.4
RARE_NAME = 8
USES_AROUND = 4
NEIGHBOUR_BUDGET = 1.6


@dataclass
class Definition:
    name: str
    path: str
    start: int
    end: int
    source: str
    outline: str = ""


def safe_read(root: Path, rel: str, max_bytes: int = 400_000) -> str | None:
    try:
        p = (root / rel).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file():
            return None
        name = p.name.lower()
        if name.startswith(".env") or name.endswith((".pem", ".key", ".p12")) or name in {"id_rsa", "id_ed25519"}:
            return None
        if p.stat().st_size > max_bytes:
            return None
        return p.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None


TREE_CACHE = 32


def parse(src: str) -> ast.AST | None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            return ast.parse(src)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return None


class RepoIndex:
    def __init__(self, root: str | Path, ignore: list[str] | tuple[str, ...] = (), max_files: int = 3000):
        self.root = Path(root)
        self.ignore = list(ignore)
        self.defs: dict[str, list[Definition]] = {}
        self._sources: dict[str, str] = {}
        self._trees: OrderedDict[str, ast.AST | None] = OrderedDict()
        self._build(max_files)

    def _iter_py(self, max_files: int):
        n = 0
        for p in self.root.rglob("*.py"):
            rel = p.relative_to(self.root)
            if any(part in _SKIP_DIRS for part in rel.parts):
                continue
            if any(fnmatch.fnmatch(rel.as_posix(), pat) for pat in self.ignore):
                continue
            n += 1
            if n > max_files:
                break
            yield p

    def _build(self, max_files: int) -> None:
        for p in self._iter_py(max_files):
            rel = p.relative_to(self.root).as_posix()
            src = safe_read(self.root, rel)
            if src is None:
                continue
            self._sources[rel] = src
            tree = parse(src)
            if tree is None:
                continue
            lines = split_lines(src)
            for node in ast.walk(tree):
                if isinstance(node, _DEF_NODES):
                    start = min([d.lineno for d in node.decorator_list] + [node.lineno])
                    body = "\n".join(lines[start - 1 : node.end_lineno])
                    self.defs.setdefault(node.name, []).append(Definition(node.name, rel, start, node.end_lineno, body))

    @property
    def files(self) -> int:
        return len(self._sources)

    def paths(self) -> list[str]:
        return sorted(self._sources)

    def source(self, rel: str) -> str | None:
        if rel in self._sources:
            return self._sources[rel]
        return safe_read(self.root, rel)

    def lookup(self, name: str) -> list[Definition]:
        return self.defs.get(name, [])

    def _tree(self, rel: str) -> ast.AST | None:
        if rel in self._trees:
            self._trees.move_to_end(rel)
            return self._trees[rel]
        src = self.source(rel)
        tree = parse(src) if src is not None else None
        self._trees[rel] = tree
        if len(self._trees) > TREE_CACHE:
            self._trees.popitem(last=False)
        return tree

    def outer(self, rel: str, line: int) -> list[Definition]:
        tree = self._tree(rel)
        if tree is None:
            return []
        spans = sorted((n for n in ast.walk(tree) if isinstance(n, _DEF_NODES) and n.lineno <= line <= n.end_lineno),
                       key=lambda n: n.end_lineno - n.lineno)[1:]
        lines = split_lines(self.source(rel))
        return [Definition(n.name, rel, n.lineno, n.end_lineno, "\n".join(lines[n.lineno - 1 : n.end_lineno]),
                           _outline(n, lines) if isinstance(n, ast.ClassDef) else "") for n in spans]

    def enclosing(self, rel: str, line: int) -> Definition | None:
        tree = self._tree(rel)
        if tree is None:
            return None
        spans = [n for n in ast.walk(tree) if isinstance(n, _DEF_NODES) and n.lineno <= line <= n.end_lineno]
        if not spans:
            return None
        best = min(spans, key=lambda n: n.end_lineno - n.lineno)
        lines = split_lines(self.source(rel))
        return Definition(best.name, rel, best.lineno, best.end_lineno,
                          "\n".join(lines[best.lineno - 1 : best.end_lineno]))


def _outline(node: ast.ClassDef, lines: list[str]) -> str:
    kept = [f"{node.lineno:>5}  {lines[node.lineno - 1]}"]
    for item in node.body:
        last = item.end_lineno
        if isinstance(item, _DEF_NODES):
            last = item.end_lineno if getattr(item, "name", "") == "__init__" else item.body[0].lineno - 1
        kept += [f"{n:>5}  {lines[n - 1]}" for n in range(item.lineno, min(last, item.lineno + CLIPPED_LINES) + 1)]
    return "\n".join(kept[:MAX_NEIGHBOUR_LINES])


def called_names(unit: ReviewUnit) -> list[str]:
    added = [l.text for h in unit.hunks for l in h.lines if l.kind == "+"]
    defined = {m.group(1) for text in added if (m := _DEF_RE.match(text))}
    names: list[str] = []
    for text in added:
        for m in _CALL_RE.finditer(text):
            n = m.group(1)
            if n not in _NOT_USER_CODE and n not in defined and n not in names:
                names.append(n)
    return names


def _numbered(src: str, start: int) -> str:
    return "\n".join(f"{start + i:>5}  {line}" for i, line in enumerate(split_lines(src)))


def _changed_names(unit: ReviewUnit, index: RepoIndex) -> list[str]:
    names = [m.group(1) for h in unit.hunks for l in h.lines if l.kind == "+" and (m := _DEF_RE.match(l.text))]
    for line in (l for h in unit.hunks for l in h.added_code_lines):
        enclosing = index.enclosing(unit.path, line)
        if enclosing:
            names.append(enclosing.name)
    return [n for n in dict.fromkeys(names) if not (n.startswith("__") and n.endswith("__"))]


def _callers(index: RepoIndex, name: str) -> list[Definition]:
    call = re.compile(rf"(?<!def )(?<!class )\b{re.escape(name)}\s*\(")
    found: list[Definition] = []
    hits = 0
    for path in sorted(index.paths(), key=lambda p: ("test" in p.lower(), p)):
        source = index.source(path) or ""
        for m in call.finditer(source):
            hits += 1
            if hits > COMMON_NAME:
                return []
            around = index.enclosing(path, source.count("\n", 0, m.start()) + 1)
            if around:
                found.append(around)
    return found[:MAX_CALLERS]


def _similar(unit: ReviewUnit, index: RepoIndex, own: set[int]) -> list[Definition]:
    added = [l.text for h in unit.hunks for l in h.lines if l.kind == "+"]
    changed = {w for text in added for w in _NAME_RE.findall(text)} - _NOT_USER_CODE
    here = [d for found in index.defs.values() for d in found if d.path == unit.path
            and d.end - d.start < MAX_NEIGHBOUR_LINES and not d.source.lstrip().startswith("class ")
            and not own & set(range(d.start, d.end + 1))]
    words = {id(d): set(_NAME_RE.findall(d.source)) - _NOT_USER_CODE for d in here}
    seen = Counter(w for found in words.values() for w in found)

    def score(d: Definition) -> float:
        return sum(math.log(1 + len(here) / seen[w]) for w in words[id(d)] & changed) / math.sqrt(1 + len(words[id(d)]))
    return [d for d in sorted(here, key=lambda d: (-score(d), d.start)) if score(d) > 0]


def _uses(unit: ReviewUnit, index: RepoIndex) -> list[tuple[str, Definition]]:
    lines = split_lines(index.source(unit.path) or "")
    places: dict[str, list[int]] = {}
    for number, text in enumerate(lines, 1):
        for name in set(_NAME_RE.findall(text)):
            places.setdefault(name, []).append(number)
    own = unit.commentable_lines
    changed = dict.fromkeys(w for h in unit.hunks for l in h.lines if l.kind == "+" for w in _NAME_RE.findall(l.text))
    rare = [(len(places[n]), n) for n in changed if n not in _NOT_USER_CODE and 1 < len(places.get(n, [])) <= RARE_NAME]
    windows: list[tuple[str, Definition]] = []
    shown: set[int] = set()
    for _, name in sorted(rare):
        for number in places[name]:
            if number in own or number in shown:
                continue
            first, last = max(1, number - USES_AROUND), min(len(lines), number + USES_AROUND)
            shown.update(range(first, last + 1))
            windows.append((f"`{name}` is also used here", Definition(name, unit.path, first, last,
                                                                       "\n".join(lines[first - 1 : last]))))
    return windows


def _around(unit: ReviewUnit, index: RepoIndex) -> list[tuple[str, Definition]]:
    found: dict[int, tuple[str, Definition]] = {}
    for line in (l for h in unit.hunks for l in h.added_code_lines):
        for d in index.outer(unit.path, line):
            title = "outline of the class around the change" if d.outline else "the function around the change"
            found.setdefault(d.start, (title, d))
    return list(found.values())


def _clipped(d: Definition) -> tuple[str, str]:
    if d.outline:
        return d.outline, ""
    lines = split_lines(d.source)
    if len(lines) <= MAX_NEIGHBOUR_LINES:
        return _numbered(d.source, d.start), ""
    return _numbered("\n".join(lines[:CLIPPED_LINES]), d.start), " (beginning only)"


def build_neighbours(unit: ReviewUnit, index: RepoIndex, budget_tokens: int) -> str:
    own = unit.commentable_lines
    names = _changed_names(unit, index)
    wanted = [(f"calls `{name}`", d) for name in names for d in _callers(index, name)]
    wanted += [(f"another `{name}`", d) for name in names for d in index.lookup(name)[:4]]
    wanted += _around(unit, index)
    similar = [("similar code in this file", d) for d in _similar(unit, index, own)]
    called = [(f"definition of `{name}`", d) for name in called_names(unit) for d in index.lookup(name)[:2]]
    wanted += [item for row in zip_longest(_uses(unit, index), similar, called) for item in row if item]
    budget_tokens = int(budget_tokens * NEIGHBOUR_BUDGET)
    parts, used, seen = [], 0, set()
    for title, d in wanted:
        inside = d.path == unit.path and any(d.start <= l <= d.end for l in own) and \
            "around the change" not in title and "also used" not in title
        if inside or (d.path, d.start) in seen:
            continue
        text, note = _clipped(d)
        block = f"# {title}: {d.path} lines {d.start}-{d.end}{note}\n{text}"
        size = estimate_tokens(block)
        if used + size > budget_tokens or size > budget_tokens * LARGEST_SHARE:
            continue
        parts.append(block)
        used += size
        seen.add((d.path, d.start))
    return "\n\n".join(parts)


def build_context(unit: ReviewUnit, index: RepoIndex, budget_tokens: int) -> str:
    parts: list[str] = []
    used = 0
    seen: set[tuple[str, int]] = set()

    def add(title: str, d: Definition) -> bool:
        nonlocal used
        key = (d.path, d.start)
        if key in seen:
            return True
        block = f"# {title}: {d.path} lines {d.start}-{d.end}\n{_numbered(d.source, d.start)}"
        t = estimate_tokens(block)
        if used + t > budget_tokens:
            return False
        parts.append(block)
        used += t
        seen.add(key)
        return True

    for line in (l for h in unit.hunks for l in h.added_code_lines):
        enc = index.enclosing(unit.path, line)
        if enc and enc.end - enc.start < MAX_ENCLOSING_LINES:
            add("enclosing definition (after change)", enc)

    for name in called_names(unit):
        for d in index.lookup(name)[:2]:
            if d.path == unit.path and any(d.start <= l <= d.end for l in unit.commentable_lines):
                continue
            if not add(f"definition of `{name}`", d):
                return "\n\n".join(parts)
    return "\n\n".join(parts)
