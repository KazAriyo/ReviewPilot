from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

from reviewpilot.witness import module_names

TEST = re.compile(r"(^|/)(tests?|testing)(/|_)|(^|/)test_[^/]*\.py$|_test\.py$|conftest\.py$")
EXTRAS = ("test", "tests", "testing", "dev")
REQUIREMENTS = ("requirements/tests.txt", "requirements/test.txt", "requirements-test.txt", "test-requirements.txt",
                "requirements/testing.txt", "requirements-dev.txt", "requirements/dev.txt", "tests/requirements.txt")
SOURCE = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)[#@]\S+, fix (?P<fix>[0-9a-f]+)")
SEEDED = re.compile(r"^Seeded into (?P<repo>[\w.-]+/[\w.-]+)@(?P<sha>[0-9a-f]+)")
CHANGED = re.compile(r"^\+\+\+ b/(\S+\.py)$", re.M)
MOVED = {"jakubroztocil/httpie": "httpie/cli", "huge-success/sanic": "sanic-org/sanic"}


def run(cmd: list[str], cwd: Path | None = None, timeout: int = 1800) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(cmd, 124, e.stdout or "", f"timeout after {timeout}s")


def git(repo: Path, *args: str) -> str:
    return run(["git", "-C", str(repo), *args]).stdout.strip()


def ensure_clone(name: str, root: Path, full: bool = False) -> Path:
    name = MOVED.get(name, name)
    dest = root / (name.replace("/", "__") + ("-full" if full else ""))
    if not dest.exists():
        depth = [] if full else ["--shallow-since=2026-06-01"]
        run(["git", "clone", "-q", "--filter=blob:none", *depth, f"https://github.com/{name}", str(dest)])
    return dest


def commit_day(clone: Path, sha: str) -> str:
    return git(clone, "show", "-s", "--format=%cs", sha)


def changed(clone: Path, parent: str, fix: str) -> tuple[list[str], list[str]]:
    files = git(clone, "diff", "--name-only", parent, fix).split()
    return [f for f in files if TEST.search(f)], [f for f in files if f.endswith(".py") and not TEST.search(f)]


TESTISH = ("test", "tests", "testing", "dev", "develop")
TOOLS = ("setuptools", "wheel", "pip", "hatchling", "flit-core", "poetry-core", "pdm-backend", "setuptools-scm",
         "hatch-vcs", "cython", "maturin", "scikit-build-core", "meson-python", "versioneer", "hatch-fancy-pypi-readme",
         "pytest", "pytest-timeout")


def project_meta(tree: Path) -> tuple[list[str], list[str]]:
    path = tree / "pyproject.toml"
    if not path.exists():
        return [], []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return [], []
    extras = [e for e in data.get("project", {}).get("optional-dependencies", {}) if e in TESTISH]
    groups = [g for g in data.get("dependency-groups", {}) if g in TESTISH]
    return extras, groups


def install(venv: Path, tree: Path, python: str, recipe: dict, cutoff: str = "") -> tuple[bool, str]:
    log = []
    target = tree / recipe.get("subdir", "")
    if recipe.get("apt") and shutil.which("sudo"):
        run(["sudo", "apt-get", "install", "-y", "-qq", *recipe["apt"]])
    if recipe.get("submodules"):
        run(["git", "-C", str(tree), "submodule", "update", "--init", "--recursive", "--depth", "1"])
    r = run(["uv", "venv", "-q", "-p", python, str(venv)])
    log.append(r.stderr[-400:])
    pip = ["uv", "pip", "install", "-q", "-p", str(venv / "bin" / "python")]
    if cutoff and not recipe.get("no_cutoff"):
        cutoff = max(cutoff, recipe.get("cutoff_floor", cutoff))
        pip += ["--exclude-newer", f"{cutoff}T23:59:59Z"]
        pip += [arg for tool in TOOLS for arg in ("--exclude-newer-package", f"{tool}=2026-12-07T00:00:00Z")]
    if recipe.get("install"):
        for command in recipe["install"]:
            r = run(pip + command.split(), cwd=target)
            log.append(r.stderr[-800:])
            if r.returncode:
                return False, "\n".join(log)
    else:
        extras, groups = project_meta(target)
        spec = f"{target}[{','.join(extras)}]" if extras else str(target)
        r = run(pip + ["-e", spec] + [arg for g in groups for arg in ("--group", g)], cwd=target)
        log.append(r.stderr[-800:])
        if r.returncode and (extras or groups):
            r = run(pip + ["-e", str(target)], cwd=target)
            log.append(r.stderr[-800:])
        if r.returncode:
            return False, "\n".join(log)
        for req in REQUIREMENTS:
            if (target / req).exists():
                r = run(pip + ["-r", req], cwd=target)
                log.append(r.stderr[-400:])
    run(pip + ["pytest", "pytest-timeout"] + recipe.get("extra", []), cwd=target)
    return True, "\n".join(log)


def pytest(venv: Path, cwd: Path, tests: list[str], report: Path, timeout: int,
           args: list[str] | None = None) -> tuple[dict[str, str], str]:
    report.unlink(missing_ok=True)
    r = run([str(venv / "bin" / "python"), "-m", "pytest", "-q", "-p", "no:cacheprovider", "--timeout=120",
             "-o", "addopts=", *(args or []), f"--junitxml={report}", *tests], cwd=cwd, timeout=timeout)
    outcomes: dict[str, str] = {}
    if report.exists():
        for case in ET.parse(report).getroot().iter("testcase"):
            name = f"{case.get('classname')}::{case.get('name')}"
            kinds = {child.tag for child in case}
            outcomes[name] = ("failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds
                              else "passed")
    return outcomes, (r.stdout + r.stderr)[-2000:]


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
    worktree(clone, tree, parent)
    ok, log = install(venv, tree, recipe.get("python", "3.12"), recipe, commit_day(clone, fix))
    if not ok:
        return {**result, "status": "install_failed", "log": log[-1500:]}
    run(["git", "-C", str(tree), "checkout", fix, "--", *tests])
    sub = recipe.get("subdir", "")
    cwd = tree / sub
    selected = recipe.get("tests") or [t[len(sub) + 1:] if sub and t.startswith(sub + "/") else t for t in tests
                                       if t.endswith(".py") and "conftest" not in t
                                       and (not sub or t.startswith(sub + "/"))]
    args = recipe.get("pytest_args", [])
    timeout = recipe.get("timeout", 1200)
    before, before_tail = pytest(venv, cwd, selected, work / f"{meta['id']}-before.xml", timeout, args)
    run(["git", "-C", str(tree), "checkout", fix, "--", *sources])
    after, after_tail = pytest(venv, cwd, selected, work / f"{meta['id']}-after.xml", timeout, args)
    f2p = sorted(t for t, o in before.items() if o == "failed" and after.get(t) == "passed")
    p2p = sorted(t for t, o in before.items() if o == "passed" and after.get(t) == "passed")
    status = "valid" if f2p else ("no_tests_ran" if not before else "no_fail_to_pass")
    out = {**result, "status": status, "fail_to_pass": f2p, "pass_to_pass": len(p2p),
           "before_failed": sum(o == "failed" for o in before.values()),
           "after_failed": sum(o == "failed" for o in after.values()), "python": recipe.get("python", "3.12")}
    if status != "valid":
        out["before_tail"] = before_tail[-1200:]
        out["after_tail"] = after_tail[-600:]
    return out


def worktree(clone: Path, tree: Path, sha: str) -> None:
    if tree.exists():
        run(["git", "-C", str(clone), "worktree", "remove", "--force", str(tree)])
        shutil.rmtree(tree, ignore_errors=True)
    run(["git", "-C", str(clone), "worktree", "add", "-q", "--detach", str(tree), sha])


def importable(venv: Path, tree: Path, path: str) -> bool:
    for module in module_names(path):
        r = run([str(venv / "bin" / "python"), "-c", f"import {module}"], cwd=tree, timeout=300)
        if r.returncode == 0:
            return True
    return False


def prepare_real(case_dir: Path, repos: Path, work: Path, recipes: dict) -> dict:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    m = SOURCE.match(meta["source"])
    clone = ensure_clone(m["repo"], repos)
    fix = git(clone, "rev-parse", m["fix"])
    parent = git(clone, "rev-parse", f"{fix}^")
    _, sources = changed(clone, parent, fix)
    recipe = recipes.get(m["repo"], {})
    tree, fixed = work / "trees" / meta["id"], work / "fixed" / meta["id"]
    worktree(clone, tree, parent)
    worktree(clone, fixed, parent)
    run(["git", "-C", str(fixed), "checkout", fix, "--", *sources])
    venv = work / "venvs" / meta["id"]
    ok, log = install(venv, tree, recipe.get("python", "3.12"), recipe, commit_day(clone, fix))
    entry = {"python": str(venv / "bin" / "python"), "root": str(tree), "fixed_root": str(fixed)}
    return {"case": meta["id"], "ok": ok and importable(venv, tree, sources[0]), "entry": entry, "log": log[-800:]}


def prepare_seeded(case_dir: Path, repos: Path, work: Path, recipes: dict) -> dict:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    m = SEEDED.match(meta["source"])
    clone = ensure_clone(m["repo"], repos, full=True)
    sha = git(clone, "rev-parse", m["sha"])
    recipe = recipes.get("host:" + MOVED.get(m["repo"], m["repo"]), {})
    tree = work / "trees" / meta["id"]
    worktree(clone, tree, sha)
    shutil.copytree(case_dir / "repo", tree, dirs_exist_ok=True)
    entry = {"python": "", "root": str(tree)}
    fix = case_dir / "fix.diff"
    if fix.exists():
        fixed = work / "fixed" / meta["id"]
        shutil.rmtree(fixed, ignore_errors=True)
        shutil.copytree(tree, fixed, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        applied = run(["patch", "-p1", "--silent", "--no-backup-if-mismatch", "-i", str(fix.resolve())], cwd=fixed)
        if applied.returncode == 0:
            entry["fixed_root"] = str(fixed)
    venv = work / "venvs" / f"host-{m['repo'].replace('/', '__')}-{sha[:10]}"
    ok, log = True, ""
    if not (venv / "bin" / "python").exists():
        ok, log = install(venv, tree, recipe.get("python", "3.8"), recipe, commit_day(clone, sha))
    entry["python"] = str(venv / "bin" / "python")
    paths = CHANGED.findall((case_dir / "change.diff").read_text(encoding="utf-8"))
    ok = ok and all(importable(venv, tree, path) for path in paths)
    return {"case": meta["id"], "ok": ok, "entry": entry, "log": log[-800:]}


def prepare(case_dir: Path, repos: Path, work: Path, recipes: dict) -> dict:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    source = meta.get("source") or ""
    if not source:
        entry = {"python": sys.executable, "root": str((case_dir / "repo").resolve())}
        return {"case": meta["id"], "ok": True, "entry": entry, "log": ""}
    if SEEDED.match(source):
        return prepare_seeded(case_dir, repos, work, recipes)
    return prepare_real(case_dir, repos, work, recipes)


def main() -> None:
    ap = argparse.ArgumentParser(description="Check that each real-bug case has a fail-to-pass developer test")
    ap.add_argument("cases", nargs="+", type=Path)
    ap.add_argument("--repos", type=Path, default=Path("/tmp/recent-repos"))
    ap.add_argument("--work", type=Path, default=Path("/tmp/envwork"))
    ap.add_argument("--recipes", type=Path, default=Path(__file__).parent / "env_recipes.yaml")
    ap.add_argument("--out", type=Path, default=Path("/tmp/envwork/validation.jsonl"))
    ap.add_argument("--prepare", action="store_true", help="build environments and write an execution map")
    ap.add_argument("--exec-map", type=Path, default=Path("/tmp/envwork/exec-map.json"))
    args = ap.parse_args()
    recipes = yaml.safe_load(args.recipes.read_text(encoding="utf-8")) if args.recipes.exists() else {}
    for sub in ("trees", "fixed", "venvs"):
        (args.work / sub).mkdir(parents=True, exist_ok=True)
    if args.prepare:
        mapping = json.loads(args.exec_map.read_text(encoding="utf-8")) if args.exec_map.exists() else {}
        for case in args.cases:
            res = prepare(case, args.repos, args.work, recipes or {})
            if res["ok"]:
                mapping[res["case"]] = res["entry"]
            print("PREPARED" if res["ok"] else "UNPREPARED", res["case"], res["log"][-300:] if not res["ok"] else "",
                  flush=True)
        args.exec_map.write_text(json.dumps(mapping, indent=1), encoding="utf-8")
        return
    with args.out.open("a", encoding="utf-8") as out:
        for case in args.cases:
            res = validate(case, args.repos, args.work, recipes or {})
            out.write(json.dumps(res) + "\n")
            out.flush()
            print(res["case"], res["status"], len(res.get("fail_to_pass", [])), flush=True)


if __name__ == "__main__":
    main()
