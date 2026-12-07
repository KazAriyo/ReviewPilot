from __future__ import annotations

import argparse
import ast
import random
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import httpx
import yaml

from reviewpilot.eval.benchmark import make_diff

RAW = "https://raw.githubusercontent.com/{owner}/{repo}/{sha}/{path}"
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", re.M)


def read_info(path: Path) -> dict[str, str]:
    info = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            info[k.strip()] = v.strip().strip('"')
    return info


def candidate(patch: str, max_changed: int) -> str | None:
    files = re.findall(r"^\+\+\+ b/(\S+)", patch, re.M)
    if len(files) != 1 or not files[0].endswith(".py") or "test" in files[0].lower():
        return None
    if len(HUNK.findall(patch)) != 1:
        return None
    changed = sum(1 for l in patch.splitlines() if l[:1] in "+-" and not l.startswith(("+++", "---")))
    return files[0] if changed <= max_changed else None


def buggy_lines(patch: str) -> tuple[int, int]:
    old = int(HUNK.search(patch).group(1))
    body = patch[HUNK.search(patch).end():].splitlines()[1:]
    removed, insert_at = [], None
    for line in body:
        if line.startswith("-"):
            removed.append(old)
            old += 1
        elif line.startswith("+"):
            insert_at = insert_at or old
        elif line.startswith(" ") or line == "":
            old += 1
    if removed:
        return min(removed), max(removed)
    return max(1, insert_at - 1), insert_at


def fetch(client: httpx.Client, url: str) -> str | None:
    r = client.get(url)
    return r.text if r.status_code == 200 else None


def enclosing_block(source: str, start: int, end: int, max_lines: int = 120) -> tuple[int, int, str | None]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        tree = None
    if tree is not None:
        defs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.lineno <= start and end <= n.end_lineno]
        if defs:
            node = min(defs, key=lambda n: n.end_lineno - n.lineno)
            first = min([d.lineno for d in node.decorator_list] + [node.lineno])
            if node.end_lineno - first < max_lines:
                return first, node.end_lineno, node.name
    total = len(source.splitlines())
    return max(1, start - 20), min(total, end + 20), None


def write_case(out: Path, case_id: str, set_name: str, path: str, before: str, after: str, meta: dict,
               patch: str) -> bool:
    d = out / case_id
    if d.exists():
        shutil.rmtree(d)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
        (Path(tmp) / path).write_text(before, encoding="utf-8")
        (d / "repo" / path).parent.mkdir(parents=True, exist_ok=True)
        (d / "repo" / path).write_text(after, encoding="utf-8")
        diff = make_diff(tmp, d / "repo")
    if not diff:
        shutil.rmtree(d)
        return False
    (d / "change.diff").write_text(diff, encoding="utf-8")
    (d / "fix.diff").write_text(patch, encoding="utf-8")
    (d / "case.yaml").write_text(yaml.safe_dump({"id": case_id, "set": set_name, **meta}, sort_keys=False),
                                 encoding="utf-8")
    return True


def build_case(bug_dir: Path, project: str, out: Path, client: httpx.Client, max_changed: int) -> bool:
    patch = (bug_dir / "bug_patch.txt").read_text(encoding="utf-8", errors="replace")
    path = candidate(patch, max_changed)
    if path is None:
        return False
    info = read_info(bug_dir / "bug.info")
    owner, repo = read_info(bug_dir.parent.parent / "project.info")["github_url"].rstrip("/").split("/")[-2:]
    buggy = fetch(client, RAW.format(owner=owner, repo=repo, sha=info["buggy_commit_id"], path=path))
    if buggy is None:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
        (Path(tmp) / path).write_text(buggy, encoding="utf-8")
        applied = subprocess.run(["patch", "-p1", "--silent", "--no-backup-if-mismatch"], cwd=tmp,
                                 input=patch, text=True, capture_output=True, check=False)
        if applied.returncode != 0:
            return False
        fixed = (Path(tmp) / path).read_text(encoding="utf-8")

    start, end = buggy_lines(patch)
    lines = buggy.splitlines(keepends=True)
    first, last, func = enclosing_block(buggy, start, end)
    without_block = "".join(lines[: first - 1] + lines[last:])
    base = f"bip-{project.lower()}-{bug_dir.name}"
    defect = {"id": "d1", "file": path, "line_start": start, "line_end": end, "category": "logic",
              "any_category": True, "confirm": True,
              "description": f"Real bug fixed in {owner}/{repo}@{info['fixed_commit_id'][:10]}"}
    source = f"BugsInPy {project} bug {bug_dir.name} ({owner}/{repo} {info['buggy_commit_id'][:10]})"
    new_code = write_case(out, base, "D2", path, without_block, buggy, {
        "title": f"Add {func}" if func else f"Update {Path(path).name}", "body": "", "source": source,
        "defects": [defect]}, patch)
    regression = write_case(out, f"{base}-r", "D2r", path, fixed, buggy, {
        "title": f"Update {Path(path).name}", "body": "", "source": source, "defects": [defect]}, patch)
    return new_code and regression


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("bugsinpy", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "cases")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--per-project", type=int, default=2)
    ap.add_argument("--max-changed", type=int, default=20)
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    by_project: dict[str, list[Path]] = defaultdict(list)
    for proj in sorted((args.bugsinpy / "projects").iterdir()):
        for bug in sorted((proj / "bugs").glob("*"), key=lambda p: int(p.name) if p.name.isdigit() else 0):
            patch = bug / "bug_patch.txt"
            if patch.exists() and candidate(patch.read_text(errors="replace"), args.max_changed):
                by_project[proj.name].append(bug)

    rng = random.Random(args.seed)
    for bugs in by_project.values():
        rng.shuffle(bugs)
    projects = sorted(by_project)
    rng.shuffle(projects)

    built: list[str] = []
    queues = {p: list(by_project[p]) for p in projects}
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        for _ in range(args.per_project):
            for proj in projects:
                while queues[proj] and len(built) < args.n:
                    bug = queues[proj].pop(0)
                    if build_case(bug, proj, args.out, client, args.max_changed):
                        built.append(f"{proj}/{bug.name}")
                        break
    print(f"built {len(built)} cases: {', '.join(built)}")


if __name__ == "__main__":
    main()
