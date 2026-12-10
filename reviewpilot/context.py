from __future__ import annotations

import ast
import builtins
import fnmatch
import keyword
import re
import subprocess
import warnings
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from .chunker import ReviewUnit, estimate_tokens

_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", "build", "dist", ".mypy_cache"}
_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_NOT_USER_CODE = set(dir(builtins)) | set(keyword.kwlist)
_DEF_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
MAX_ENCLOSING_LINES = 300
MAX_TEST_LINES = 60
OUTLINE_OVER = 40
_ATTR_RE = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)\b(?!\s*\()")
_MEMBER_RE = re.compile(r"^(?:@|(?:async\s+)?def\s|class\s|[A-Za-z_]\w*\s*(?::[^=]+)?=)")
_TEST_PATH = re.compile(r"(^|/)(tests?|testing)/|(^|/)test_[^/]*\.py$|_test\.py$")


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
        except (SyntaxError, ValueError):
            return None


class RepoIndex:
    def __init__(self, root: str | Path, ignore: list[str] | tuple[str, ...] = (), max_files: int = 3000):
        self.root = Path(root)
        self.ignore = list(ignore)
        self.defs: dict[str, list[Definition]] = {}
        self._sources: dict[str, str] = {}
        self._trees: OrderedDict[str, ast.AST | None] = OrderedDict()
        self._calls: dict[str, list[tuple[str, int]]] = {}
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
            lines = src.splitlines()
            for node in ast.walk(tree):
                if isinstance(node, _DEF_NODES):
                    start = min([d.lineno for d in node.decorator_list] + [node.lineno])
                    body = "\n".join(lines[start - 1 : node.end_lineno])
                    self.defs.setdefault(node.name, []).append(Definition(node.name, rel, start, node.end_lineno, body))
                elif isinstance(node, ast.Call):
                    func = node.func
                    called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                    if called:
                        self._calls.setdefault(called, []).append((rel, node.lineno))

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
        lines = self.source(rel).splitlines()
        return Definition(best.name, rel, best.lineno, best.end_lineno,
                          "\n".join(lines[best.lineno - 1 : best.end_lineno]))


    def module_file(self, dotted: str) -> str | None:
        base = dotted.replace(".", "/")
        for prefix in ("", "src/", "lib/"):
            for rel in (f"{prefix}{base}.py", f"{prefix}{base}/__init__.py"):
                if rel in self._sources:
                    return rel
        return None

    def imports(self, rel: str) -> dict[str, str]:
        tree = self._tree(rel)
        package = rel.rsplit("/", 1)[0].replace("/", ".") if "/" in rel else ""
        found: dict[str, str] = {}
        for node in ast.walk(tree) if tree is not None else ():
            if isinstance(node, ast.Import):
                for a in node.names:
                    found[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
            elif isinstance(node, ast.ImportFrom):
                parts = package.split(".") if package else []
                base = ".".join(parts[: len(parts) - node.level + 1] if node.level else [])
                module = ".".join(x for x in (base, node.module or "") if x)
                for a in node.names:
                    found[a.asname or a.name] = f"{module}.{a.name}" if module else a.name
        return found

    def resolve(self, name: str, rel: str) -> list[Definition]:
        candidates = self.lookup(name)
        local = [d for d in candidates if d.path == rel]
        if local:
            return local[:2]
        target = self.imports(rel).get(name)
        if target:
            module, _, symbol = target.rpartition(".")
            for path in filter(None, (self.module_file(module), self.module_file(target))):
                hits = [d for d in candidates if d.path == path and d.name == (symbol or name)]
                if hits:
                    return hits[:1]
        folder = rel.rsplit("/", 1)[0] if "/" in rel else ""

        def closeness(d: Definition) -> int:
            shared = 0
            for a, b in zip(d.path.split("/"), folder.split("/")):
                if a != b:
                    break
                shared += 1
            return -shared
        return sorted(candidates, key=closeness)[:2]

    def callers(self, name: str) -> list[tuple[str, int]]:
        return self._calls.get(name, [])

    def window(self, rel: str, line: int, radius: int) -> Definition | None:
        src = self.source(rel)
        if src is None:
            return None
        lines = src.splitlines()
        enc = self.enclosing(rel, line)
        start = max(line - radius, enc.start if enc else 1)
        end = min(line + radius, enc.end if enc else len(lines))
        return Definition(enc.name if enc else "", rel, start, end, "\n".join(lines[start - 1 : end]))

    def class_outline(self, rel: str, line: int) -> list[Definition]:
        tree = self._tree(rel)
        src = self.source(rel)
        if tree is None or src is None:
            return []
        lines = src.splitlines()
        classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.lineno <= line <= n.end_lineno]
        if not classes:
            return []
        cls = min(classes, key=lambda n: n.end_lineno - n.lineno)
        first = cls.body[0]
        head_end = first.end_lineno if isinstance(first, ast.Expr) and isinstance(
            getattr(first, "value", None), ast.Constant) else cls.lineno
        out = [Definition(cls.name, rel, cls.lineno, head_end, "\n".join(lines[cls.lineno - 1 : head_end]))]
        for node in cls.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "__init__" and not (
                    node.lineno <= line <= node.end_lineno):
                out.append(Definition("__init__", rel, node.lineno, node.end_lineno,
                                      "\n".join(lines[node.lineno - 1 : node.end_lineno])))
        return out

    def constants(self, rel: str, names: set[str]) -> list[Definition]:
        tree = self._tree(rel)
        src = self.source(rel)
        if tree is None or src is None:
            return []
        lines = src.splitlines()
        out = []
        for node in getattr(tree, "body", []):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                hit = [t.id for t in targets if isinstance(t, ast.Name) and t.id in names]
                if hit:
                    out.append(Definition(hit[0], rel, node.lineno, node.end_lineno,
                                          "\n".join(lines[node.lineno - 1 : node.end_lineno])))
        return out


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
    return "\n".join(f"{start + i:>5}  {line}" for i, line in enumerate(src.splitlines()))


def defined_names(unit: ReviewUnit) -> list[str]:
    return [m.group(1) for h in unit.hunks for l in h.lines if l.kind == "+" and (m := _DEF_RE.match(l.text))]


def used_names(unit: ReviewUnit) -> set[str]:
    return {n for h in unit.hunks for l in h.lines if l.kind == "+" for n in re.findall(r"\b[A-Za-z_]\w*\b", l.text)}


def attribute_names(unit: ReviewUnit) -> list[str]:
    names: list[str] = []
    for text in (l.text for h in unit.hunks for l in h.lines if l.kind == "+"):
        for m in _ATTR_RE.finditer(text):
            n = m.group(1)
            if len(n) > 3 and n not in _NOT_USER_CODE and n not in names:
                names.append(n)
    return names


def is_class(d: Definition) -> bool:
    return next((l.lstrip() for l in d.source.splitlines() if not l.lstrip().startswith("@")), "").startswith(
        "class ")


def outline(d: Definition) -> str:
    lines = d.source.splitlines()
    indent = len(lines[0]) - len(lines[0].lstrip()) if lines else 0
    kept = [(d.start + i, line) for i, line in enumerate(lines) if i == 0 or (
        len(line) - len(line.lstrip()) == indent + 4 and _MEMBER_RE.match(line.lstrip()))]
    return "\n".join(f"{n:>5}  {line}" for n, line in kept)


def deep_definitions(unit: ReviewUnit, index: RepoIndex) -> list[tuple[str, Definition]]:
    out = []
    imported = index.imports(unit.path)
    for name in sorted(used_names(unit) & imported.keys()):
        out += [(f"definition of `{name}`", d) for d in index.resolve(name, unit.path)[:1]]
    for name in attribute_names(unit):
        defs = index.lookup(name)
        if len(defs) == 1:
            out.append((f"definition of `.{name}`", defs[0]))
    return out


def build_context(unit: ReviewUnit, index: RepoIndex, budget_tokens: int, rich: bool = False,
                  deep: bool = False) -> str:
    if rich or deep:
        return build_rich_context(unit, index, budget_tokens, deep)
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


def build_rich_context(unit: ReviewUnit, index: RepoIndex, budget_tokens: int, deep: bool = False) -> str:
    parts: list[str] = []
    used = 0
    seen: set[tuple[str, int]] = set()
    own = {l for h in unit.hunks for l in h.added_code_lines}

    def add(title: str, d: Definition | None) -> bool:
        nonlocal used
        if d is None or (d.path, d.start) in seen:
            return True
        if d.path == unit.path and own and d.start <= min(own) and d.end >= max(own) and title.startswith("def"):
            return True
        if deep and is_class(d) and d.end - d.start >= OUTLINE_OVER:
            body, title = outline(d), f"{title} (outline)"
        else:
            body = _numbered(d.source, d.start)
        block = f"# {title}: {d.path} lines {d.start}-{d.end}\n{body}"
        t = estimate_tokens(block)
        if used + t > budget_tokens:
            return False
        parts.append(block)
        used += t
        seen.add((d.path, d.start))
        return True

    edges = sorted(own)[:1] + sorted(own)[-1:]
    for line in edges:
        enc = index.enclosing(unit.path, line)
        if enc and enc.end - enc.start < MAX_ENCLOSING_LINES and not (enc.start <= min(own) and enc.end >= max(own)):
            add("enclosing definition (after change)", enc)
    for name in called_names(unit):
        for d in index.resolve(name, unit.path):
            if d.path == unit.path and any(d.start <= l <= d.end for l in unit.commentable_lines):
                continue
            add(f"definition of `{name}`", d)
    for title, d in deep_definitions(unit, index) if deep else ():
        add(title, d)
    for d in index.constants(unit.path, used_names(unit)):
        add(f"module constant `{d.name}`", d)
    for line in edges[:1]:
        for d in index.class_outline(unit.path, line):
            add(f"class `{d.name}`" if d.name != "__init__" else "constructor of the enclosing class", d)
    for name in defined_names(unit):
        sites = [(r, l) for r, l in index.callers(name) if not (r == unit.path and l in own)]
        sites.sort(key=lambda s: s[0] == unit.path)
        for rel, line in sites[:2]:
            add(f"call site of `{name}`", index.window(rel, line, 6))
    return "\n\n".join(parts)


def is_test_path(rel: str) -> bool:
    return bool(_TEST_PATH.search(rel))


def changed_functions(unit: ReviewUnit, index: RepoIndex) -> list[str]:
    names: list[str] = []
    for line in (l for h in unit.hunks for l in h.added_code_lines):
        enc = index.enclosing(unit.path, line)
        if enc and enc.name not in names:
            names.append(enc.name)
    for name in defined_names(unit):
        if name not in names:
            names.append(name)
    return names


def _test_sites(name: str, stem: str, index: RepoIndex) -> list[tuple[str, int]]:
    sites = [(rel, line) for rel, line in index.callers(name) if is_test_path(rel)]
    sites = [(rel, line) for rel, line in sites if stem in (index.source(rel) or "")]
    sites.sort(key=lambda s: (stem not in Path(s[0]).name, s[0], s[1]))
    return sites


def related_tests(unit: ReviewUnit, index: RepoIndex, budget_tokens: int) -> str:
    stem = Path(unit.path).stem
    parts: list[str] = []
    used = 0
    seen: set[tuple[str, int]] = set()
    for name in changed_functions(unit, index):
        if name.startswith("_") and name.endswith("_"):
            continue
        for rel, line in _test_sites(name, stem, index)[:2]:
            enc = index.enclosing(rel, line)
            d = enc if enc and enc.end - enc.start < MAX_TEST_LINES else index.window(rel, line, 8)
            if d is None or (d.path, d.start) in seen:
                continue
            head = f"# existing test that calls `{name}`: {d.path} lines {d.start}-{d.end}"
            block = f"{head}\n{_numbered(d.source, d.start)}"
            t = estimate_tokens(block)
            if used + t > budget_tokens:
                return "\n\n".join(parts)
            parts.append(block)
            used += t
            seen.add((d.path, d.start))
    return "\n\n".join(parts)


def file_history(root: Path, rel: str, limit: int = 5) -> str:
    if not (root / ".git").exists():
        return ""
    try:
        out = subprocess.run(["git", "-C", str(root), "log", f"-n{limit}", "--format=%h %cs %s", "--", rel],
                             capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    if out.returncode != 0:
        return ""
    return "\n".join(line[:140] for line in out.stdout.splitlines()[:limit])
