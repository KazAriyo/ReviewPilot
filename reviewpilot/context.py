from __future__ import annotations

import ast
import builtins
import fnmatch
import keyword
import re
import warnings
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from .chunker import ReviewUnit, estimate_tokens
from .diff import split_lines

_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", "build", "dist", ".mypy_cache"}
_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_NOT_USER_CODE = set(dir(builtins)) | set(keyword.kwlist)
_DEF_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
MAX_ENCLOSING_LINES = 300


@dataclass
class Definition:
    name: str
    path: str
    start: int
    end: int
    source: str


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
