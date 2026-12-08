from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml

from reviewpilot.eval.benchmark import make_diff

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.M)


def fixed_lines(patch: str) -> list[int]:
    lines = []
    for head in HUNK.finditer(patch):
        line = int(head[1])
        for raw in patch[head.end():].split("\n")[1:]:
            if raw.startswith("@@") or raw.startswith("diff "):
                break
            if raw.startswith("+"):
                lines.append(line)
            if not raw.startswith("-"):
                line += 1
    return lines


def counterpart(case_dir: Path, out: Path, set_name: str) -> bool:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    path = meta["defects"][0]["file"]
    with tempfile.TemporaryDirectory() as tmp:
        before, after = Path(tmp) / "before", Path(tmp) / "after"
        shutil.copytree(case_dir / "repo", before)
        shutil.copytree(case_dir / "repo", after)
        undo = subprocess.run(["patch", "-p1", "-R", "--silent", "--no-backup-if-mismatch",
                               "-i", str((case_dir / "change.diff").resolve())], cwd=before, check=False)
        fix = subprocess.run(["patch", "-p1", "--silent", "--no-backup-if-mismatch",
                              "-i", str((case_dir / "fix.diff").resolve())], cwd=after, check=False)
        if undo.returncode or fix.returncode:
            return False
        diff = make_diff(before, after)
        target = out / f"{meta['id']}-fixed"
        shutil.rmtree(target, ignore_errors=True)
        (target / "repo").mkdir(parents=True)
        shutil.copytree(after, target / "repo", dirs_exist_ok=True)
    lines = fixed_lines((case_dir / "fix.diff").read_text(encoding="utf-8"))
    (target / "change.diff").write_text(diff, encoding="utf-8")
    fixed_meta = {"id": target.name, "set": set_name, "title": meta["title"], "body": meta.get("body", ""),
                  "source": f"{meta['source']}; the developer's fix applied", "defects": [],
                  "fix_region": {"file": path, "line_start": min(lines, default=1), "line_end": max(lines, default=1)}}
    (target / "case.yaml").write_text(yaml.safe_dump(fixed_meta, sort_keys=False), encoding="utf-8")
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the fixed counterpart of each real-bug case")
    ap.add_argument("--cases", type=Path, default=Path(__file__).parent / "cases")
    ap.add_argument("--prefix", default="new-")
    ap.add_argument("--set", dest="set_name", default="D6-fixed")
    args = ap.parse_args()
    made = [d.name for d in sorted(args.cases.glob(f"{args.prefix}*"))
            if not d.name.endswith("-fixed") and counterpart(d, args.cases, args.set_name)]
    print(f"built {len(made)} fixed counterparts")


if __name__ == "__main__":
    main()
