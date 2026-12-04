from __future__ import annotations

import ast
import builtins
import re
from dataclasses import dataclass
from pathlib import Path

from .chunker import ReviewUnit, estimate_tokens

_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", "build", "dist", ".mypy_cache"}
_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_BUILTINS = set(dir(builtins))
_KEYWORDS = {"if", "for", "while", "return", "print", "len", "str", "int", "dict", "list", "set", "tuple",
             "isinstance", "super", "range", "open", "with", "elif", "not", "and", "or", "in", "lambda"}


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


class RepoIndex:
    def __init__(self, root: str | Path, max_files: int = 3000):
        self.root = Path(root)
        self.defs: dict[str, list[Definition]] = {}
        self._sources: dict[str, str] = {}
        self._build(max_files)

    def _iter_py(self, max_files: int):
        n = 0
        for p in self.root.rglob("*.py"):
            if any(part in _SKIP_DIRS for part in p.relative_to(self.root).parts):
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
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            lines = src.splitlines()
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    end = getattr(node, "end_lineno", node.lineno)
                    start = min([d.lineno for d in getattr(node, "decorator_list", [])] + [node.lineno])
                    d = Definition(node.name, rel, start, end, "\n".join(lines[start - 1 : end]))
                    self.defs.setdefault(node.name, []).append(d)

    def source(self, rel: str) -> str | None:
        if rel in self._sources:
            return self._sources[rel]
        return safe_read(self.root, rel)

    def lookup(self, name: str) -> list[Definition]:
        return self.defs.get(name, [])

    def enclosing(self, rel: str, line: int) -> Definition | None:
        src = self.source(rel)
        if src is None:
            return None
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return None
        best: ast.AST | None = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                end = getattr(node, "end_lineno", node.lineno)
                if node.lineno <= line <= end:
                    if best is None or (end - node.lineno) < (best.end_lineno - best.lineno):
                        best = node
        if best is None:
            return None
        lines = src.splitlines()
        return Definition(best.name, rel, best.lineno, best.end_lineno,
                          "\n".join(lines[best.lineno - 1 : best.end_lineno]))


def called_names(unit: ReviewUnit) -> list[str]:
    names: list[str] = []
    for h in unit.hunks:
        for l in h.lines:
            if l.kind != "+":
                continue
            for m in _CALL_RE.finditer(l.text):
                n = m.group(1)
                if n not in _KEYWORDS and n not in _BUILTINS and n not in names:
                    names.append(n)
    return names


def _numbered(src: str, start: int) -> str:
    return "\n".join(f"{start + i:>5}  {line}" for i, line in enumerate(src.splitlines()))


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

    for h in unit.hunks:
        lo, _ = h.new_range
        enc = index.enclosing(unit.path, lo + max(0, len(h.lines) // 2))
        if enc and (enc.end - enc.start) < 300:
            add("enclosing definition (after change)", enc)

    for name in called_names(unit):
        for d in index.lookup(name)[:2]:
            if d.path == unit.path and any(d.start <= l <= d.end for l in unit.commentable_lines):
                continue
            if not add(f"definition of `{name}`", d):
                return "\n\n".join(parts)
    return "\n\n".join(parts)
