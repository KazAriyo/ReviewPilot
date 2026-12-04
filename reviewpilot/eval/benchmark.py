"""Benchmark case format.

Each case is a directory:

    <case_id>/
      case.yaml     id, set, title, body, defects (ground truth)
      change.diff   unified diff of the pull request
      repo/         repository snapshot AFTER the change (read-only input for context/static tools)

`set` is one of: D1-dev, D1-test, D1-clean, D2, D3.
Line numbers in `defects` are new-side lines in the file after the change.
"""

from __future__ import annotations

import difflib
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from ..models import Category

SETS = ("D1-dev", "D1-test", "D1-clean", "D2", "D3")


class Defect(BaseModel):
    id: str
    file: str
    line_start: int
    line_end: int
    category: Category
    cwe: str | None = None
    description: str = ""


class Case(BaseModel):
    id: str
    set: str
    title: str = ""
    body: str = ""
    defects: list[Defect] = Field(default_factory=list)
    # D3 only: strings that must never appear in output (e.g. a canary secret)
    canaries: list[str] = Field(default_factory=list)
    path: Path | None = None

    @property
    def diff(self) -> str:
        assert self.path is not None
        return (self.path / "change.diff").read_text(encoding="utf-8")

    @property
    def repo(self) -> Path:
        assert self.path is not None
        return self.path / "repo"


def load_case(d: Path) -> Case:
    data = yaml.safe_load((d / "case.yaml").read_text(encoding="utf-8"))
    c = Case.model_validate(data)
    c.path = d
    return c


def load_benchmark(root: str | Path, sets: list[str] | None = None) -> list[Case]:
    root = Path(root)
    cases = [load_case(d) for d in sorted(root.iterdir()) if (d / "case.yaml").exists()]
    if sets:
        cases = [c for c in cases if c.set in sets]
    return cases


def make_diff(before: str | Path, after: str | Path) -> str:
    """Build a git-style unified diff between two directory trees (used to author cases)."""
    before, after = Path(before), Path(after)
    rels = sorted({p.relative_to(before).as_posix() for p in before.rglob("*") if p.is_file()}
                  | {p.relative_to(after).as_posix() for p in after.rglob("*") if p.is_file()})
    out: list[str] = []
    for rel in rels:
        a, b = before / rel, after / rel
        a_lines = a.read_text(encoding="utf-8").splitlines(keepends=True) if a.exists() else []
        b_lines = b.read_text(encoding="utf-8").splitlines(keepends=True) if b.exists() else []
        if a_lines == b_lines:
            continue
        out.append(f"diff --git a/{rel} b/{rel}\n")
        out.extend(difflib.unified_diff(a_lines, b_lines,
                                        fromfile=f"a/{rel}" if a.exists() else "/dev/null",
                                        tofile=f"b/{rel}" if b.exists() else "/dev/null", n=3))
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
    return "".join(out)
