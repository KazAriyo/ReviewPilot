from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

TEST = re.compile(r"(^|/)(tests?|testing)(/|_)|(^|/)test_[^/]*\.py$|_test\.py$|conftest\.py$")
EXTRAS = ("test", "tests", "testing", "dev")
REQUIREMENTS = ("requirements/tests.txt", "requirements/test.txt", "requirements-test.txt", "test-requirements.txt",
                "requirements/testing.txt", "requirements-dev.txt", "requirements/dev.txt", "tests/requirements.txt")
SOURCE = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)[#@]\S+, fix (?P<fix>[0-9a-f]+)")


def run(cmd: list[str], cwd: Path | None = None, timeout: int = 1800) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(cmd, 124, e.stdout or "", f"timeout after {timeout}s")


def git(repo: Path, *args: str) -> str:
    return run(["git", "-C", str(repo), *args]).stdout.strip()


def ensure_clone(name: str, root: Path) -> Path:
    dest = root / name.replace("/", "__")
    if not dest.exists():
        run(["git", "clone", "-q", "--filter=blob:none", "--shallow-since=2026-06-01",
             f"https://github.com/{name}", str(dest)])
    return dest


def changed(clone: Path, parent: str, fix: str) -> tuple[list[str], list[str]]:
    files = git(clone, "diff", "--name-only", parent, fix).split()
    return [f for f in files if TEST.search(f)], [f for f in files if f.endswith(".py") and not TEST.search(f)]


def install(venv: Path, tree: Path, python: str, recipe: dict) -> tuple[bool, str]:
    log = []
    r = run(["uv", "venv", "-q", "-p", python, str(venv)])
    log.append(r.stderr[-400:])
    pip = ["uv", "pip", "install", "-q", "-p", str(venv / "bin" / "python")]
    if recipe.get("install"):
        for command in recipe["install"]:
            r = run(pip + command.split(), cwd=tree)
            log.append(r.stderr[-800:])
            if r.returncode:
                return False, "\n".join(log)
    else:
        target = f"{tree}"
        for extra in EXTRAS:
            r = run(pip + ["-e", f"{target}[{extra}]"], cwd=tree)
            if r.returncode == 0:
                break
        else:
            r = run(pip + ["-e", target], cwd=tree)
        log.append(r.stderr[-800:])
        if r.returncode:
            return False, "\n".join(log)
        for req in REQUIREMENTS:
            if (tree / req).exists():
                r = run(pip + ["-r", req], cwd=tree)
                log.append(r.stderr[-400:])
    run(pip + ["pytest", "pytest-timeout"] + recipe.get("extra", []), cwd=tree)
    return True, "\n".join(log)


def pytest(venv: Path, tree: Path, tests: list[str], report: Path, timeout: int) -> dict[str, str]:
    report.unlink(missing_ok=True)
    run([str(venv / "bin" / "python"), "-m", "pytest", "-q", "-p", "no:cacheprovider", "--timeout=120",
         f"--junitxml={report}", *tests], cwd=tree, timeout=timeout)
    outcomes: dict[str, str] = {}
    if not report.exists():
        return outcomes
    for case in ET.parse(report).getroot().iter("testcase"):
        name = f"{case.get('classname')}::{case.get('name')}"
        kinds = {child.tag for child in case}
        outcomes[name] = ("failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds
                          else "passed")
    return outcomes


def validate(case_dir: Path, repos: Path, work: Path, recipes: dict) -> dict:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    m = SOURCE.match(meta["source"])
    name = m["repo"]
    clone = ensure_clone(name, repos)
    fix = git(clone, "rev-parse", m["fix"])
    parent = git(clone, "rev-parse", f"{fix}^")
    tests, sources = changed(clone, parent, fix)
    recipe = recipes.get(name, {})
    result = {"case": meta["id"], "repo": name, "fix": fix, "parent": parent, "tests": tests, "sources": sources}
    tree = work / "trees" / meta["id"]
    venv = work / "venvs" / meta["id"]
    if tree.exists():
        run(["git", "-C", str(clone), "worktree", "remove", "--force", str(tree)])
        shutil.rmtree(tree, ignore_errors=True)
    run(["git", "-C", str(clone), "worktree", "add", "-q", "--detach", str(tree), parent])
    ok, log = install(venv, tree, recipe.get("python", "3.12"), recipe)
    if not ok:
        return {**result, "status": "install_failed", "log": log[-1500:]}
    run(["git", "-C", str(tree), "checkout", fix, "--", *tests])
    selected = recipe.get("tests") or [t for t in tests if t.endswith(".py") and "conftest" not in t]
    before = pytest(venv, tree, selected, work / f"{meta['id']}-before.xml", recipe.get("timeout", 1200))
    run(["git", "-C", str(tree), "checkout", fix, "--", *sources])
    after = pytest(venv, tree, selected, work / f"{meta['id']}-after.xml", recipe.get("timeout", 1200))
    f2p = sorted(t for t, o in before.items() if o == "failed" and after.get(t) == "passed")
    p2p = sorted(t for t, o in before.items() if o == "passed" and after.get(t) == "passed")
    status = "valid" if f2p else ("no_tests_ran" if not before else "no_fail_to_pass")
    return {**result, "status": status, "fail_to_pass": f2p, "pass_to_pass": len(p2p),
            "before_failed": sum(o == "failed" for o in before.values()), "after_failed":
            sum(o == "failed" for o in after.values()), "python": recipe.get("python", "3.12")}


def main() -> None:
    ap = argparse.ArgumentParser(description="Check that each real-bug case has a fail-to-pass developer test")
    ap.add_argument("cases", nargs="+", type=Path)
    ap.add_argument("--repos", type=Path, default=Path("/tmp/recent-repos"))
    ap.add_argument("--work", type=Path, default=Path("/tmp/envwork"))
    ap.add_argument("--recipes", type=Path, default=Path(__file__).parent / "env_recipes.yaml")
    ap.add_argument("--out", type=Path, default=Path("/tmp/envwork/validation.jsonl"))
    args = ap.parse_args()
    recipes = yaml.safe_load(args.recipes.read_text(encoding="utf-8")) if args.recipes.exists() else {}
    (args.work / "trees").mkdir(parents=True, exist_ok=True)
    with args.out.open("a", encoding="utf-8") as out:
        for case in args.cases:
            res = validate(case, args.repos, args.work, recipes or {})
            out.write(json.dumps(res) + "\n")
            out.flush()
            print(res["case"], res["status"], len(res.get("fail_to_pass", [])), flush=True)


if __name__ == "__main__":
    main()
