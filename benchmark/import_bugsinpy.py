from __future__ import annotations

import argparse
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
        fixed_root = Path(tmp) / "fixed"
        (fixed_root / path).parent.mkdir(parents=True)
        (fixed_root / path).write_text(buggy, encoding="utf-8")
        applied = subprocess.run(["patch", "-p1", "--silent", "--no-backup-if-mismatch"], cwd=fixed_root,
                                 input=patch, text=True, capture_output=True, check=False)
        if applied.returncode != 0:
            return False
        case_id = f"bip-{project.lower()}-{bug_dir.name}"
        d = out / case_id
        if d.exists():
            shutil.rmtree(d)
        (d / "repo" / path).parent.mkdir(parents=True)
        (d / "repo" / path).write_text(buggy, encoding="utf-8")
        diff = make_diff(fixed_root, d / "repo")
        if not diff:
            shutil.rmtree(d)
            return False
        (d / "change.diff").write_text(diff, encoding="utf-8")
        (d / "fix.diff").write_text(patch, encoding="utf-8")

    start, end = buggy_lines(patch)
    meta = {
        "id": case_id,
        "set": "D2",
        "title": f"Update {Path(path).name}",
        "body": "",
        "source": f"BugsInPy {project} bug {bug_dir.name} ({owner}/{repo} {info['buggy_commit_id'][:10]})",
        "defects": [{
            "id": "d1", "file": path, "line_start": start, "line_end": end, "category": "logic",
            "any_category": True, "confirm": True, "description": f"Real bug fixed in {owner}/{repo}@{info['fixed_commit_id'][:10]}",
        }],
    }
    (d / "case.yaml").write_text(yaml.safe_dump(meta, sort_keys=False), encoding="utf-8")
    return True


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
