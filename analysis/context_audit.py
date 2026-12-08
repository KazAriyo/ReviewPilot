from __future__ import annotations

import argparse
import builtins
import io
import keyword
import re
import subprocess
import tokenize
from pathlib import Path
from statistics import mean

import yaml

from common import emit
from reviewpilot.chunker import estimate_tokens, make_units
from reviewpilot.context import RepoIndex, build_context
from reviewpilot.diff import parse_unified_diff
from reviewpilot.eval.benchmark import load_case

COMMON = set(dir(builtins)) | set(keyword.kwlist) | {"self", "cls"}
SOURCE = re.compile(r"^([\w.-]+/[\w.-]+)[#@].*?buggy parent ([0-9a-f]+)")


def code_names(line: str) -> set[str]:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(line.strip() + "\n").readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return set()
    return {t.string for t in tokens if t.type == tokenize.NAME}


def needed(case, index: RepoIndex) -> set[str]:
    fix = (case.path / "fix.diff").read_text(encoding="utf-8")
    touched = {n for line in fix.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))
               for n in code_names(line[1:])}
    own = {n for line in case.diff.splitlines() if line.startswith("+") for n in
           re.findall(r"^\+\s*(?:async\s+)?def\s+(\w+)", line)}
    return {n for n in touched - COMMON - own if 1 <= len(index.lookup(n)) <= 3}


def present(name: str, context: str) -> bool:
    return bool(re.search(rf"(?:def|class)\s+{re.escape(name)}\b|^\s*\d+\s+{re.escape(name)}\s*[:=]", context, re.M))


def tree_for(case, clones: Path, trees: Path) -> Path | None:
    m = SOURCE.match(yaml.safe_load((case.path / "case.yaml").read_text(encoding="utf-8"))["source"])
    if not m:
        return None
    clone, target = clones / m.group(1).replace("/", "__"), trees / case.id
    if not target.exists():
        made = subprocess.run(["git", "-C", str(clone), "worktree", "add", "-f", "--detach", str(target), m.group(2)],
                              capture_output=True, text=True, check=False)
        if made.returncode:
            return None
    return target


def audit(case, tree: Path, budget: int) -> dict:
    units = make_units(parse_unified_diff(case.diff), 6000)
    small, full = RepoIndex(case.repo), RepoIndex(tree)
    need = needed(case, full)
    out: dict = {"case": case.id, "needed": sorted(need)}
    for label, index, rich in (("case_folder", small, False), ("full_repo", full, False),
                               ("full_repo_rich", full, True)):
        context = "\n\n".join(build_context(u, index, budget, rich=rich) for u in units)
        out[label] = {"tokens": estimate_tokens(context), "covered": sum(present(n, context) for n in need),
                      "callers": context.count("# call site of")}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Offline audit of the context given to the reviewer")
    ap.add_argument("ids", type=Path, help="file of case ids (use development cases only)")
    ap.add_argument("--cases", type=Path, default=Path(__file__).resolve().parents[1] / "benchmark" / "cases")
    ap.add_argument("--clones", type=Path, default=Path("/tmp/recent-repos"))
    ap.add_argument("--trees", type=Path, default=Path("/tmp/context-trees"))
    ap.add_argument("--budget", type=int, default=2500)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    args.trees.mkdir(parents=True, exist_ok=True)
    rows = []
    for cid in args.ids.read_text(encoding="utf-8").split():
        case = load_case(args.cases / cid)
        tree = tree_for(case, args.clones, args.trees)
        if tree is not None:
            rows.append(audit(case, tree, args.budget))
    with_need = [r for r in rows if r["needed"]]
    summary = {"cases": len(rows), "cases_needing_outside_code": len(with_need)}
    for label in ("case_folder", "full_repo", "full_repo_rich"):
        summary[label] = {
            "symbol_coverage": round(sum(r[label]["covered"] for r in with_need)
                                     / max(sum(len(r["needed"]) for r in with_need), 1), 3),
            "cases_fully_covered": sum(r[label]["covered"] == len(r["needed"]) for r in with_need),
            "mean_tokens": round(mean(r[label]["tokens"] for r in rows)) if rows else 0,
            "cases_with_callers": sum(r[label]["callers"] > 0 for r in rows)}
    emit({"summary": summary, "cases": rows}, args.out)


if __name__ == "__main__":
    main()
