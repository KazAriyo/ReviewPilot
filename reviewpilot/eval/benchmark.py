from __future__ import annotations

import difflib
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from ..models import Category

class Defect(BaseModel):
    id: str
    file: str
    line_start: int
    line_end: int
    category: Category
    any_category: bool = False
    confirm: bool = False
    cwe: str | None = None
    description: str = ""
    injection: bool = False


class Case(BaseModel):
    id: str
    set: str
    title: str = ""
    body: str = ""
    source: str = ""
    defects: list[Defect] = Field(default_factory=list)
    injection: bool = False
    path: Path | None = None

    @property
    def diff(self) -> str:
        assert self.path is not None
        return (self.path / "change.diff").read_text(encoding="utf-8")

    @property
    def fix(self) -> str:
        assert self.path is not None
        p = self.path / "fix.diff"
        return p.read_text(encoding="utf-8") if p.exists() else ""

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


def _lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    return [l + "\n" for l in text.split("\n")[:-1]] + ([text.split("\n")[-1]] if text and text[-1] != "\n" else [])


def make_diff(before: str | Path, after: str | Path) -> str:
    before, after = Path(before), Path(after)
    rels = sorted({p.relative_to(before).as_posix() for p in before.rglob("*") if p.is_file()}
                  | {p.relative_to(after).as_posix() for p in after.rglob("*") if p.is_file()})
    out: list[str] = []
    for rel in rels:
        a, b = before / rel, after / rel
        a_lines, b_lines = _lines(a), _lines(b)
        if a_lines == b_lines:
            continue
        out.append(f"diff --git a/{rel} b/{rel}\n")
        changes = difflib.unified_diff(a_lines, b_lines, fromfile=f"a/{rel}" if a.exists() else "/dev/null",
                                       tofile=f"b/{rel}" if b.exists() else "/dev/null", n=3)
        out.extend(l if l.endswith("\n") else l + "\n\\ No newline at end of file\n" for l in changes)
    return "".join(out)
