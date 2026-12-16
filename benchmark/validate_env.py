from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml


TEST = re.compile(r"(^|/)(tests?|testing)(/|_)|(^|/)test_[^/]*\.py$|_test\.py$|conftest\.py$")
EXTRAS = ("test", "tests", "testing", "dev")
REQUIREMENTS = ("requirements/tests.txt", "requirements/test.txt", "requirements-test.txt", "test-requirements.txt",
                "requirements/testing.txt", "requirements-dev.txt", "requirements/dev.txt", "tests/requirements.txt",
                "requirements-testing.txt")
SOURCE = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)[#@]\S+, fix (?P<fix>[0-9a-f]+)")
SEEDED = re.compile(r"^Seeded into (?P<repo>[\w.-]+/[\w.-]+)@(?P<sha>[0-9a-f]+)")
CHANGED = re.compile(r"^\+\+\+ b/(\S+\.py)$", re.M)
BIP = re.compile(r"^BugsInPy (?P<project>\S+) bug (?P<bug>\d+) \((?P<repo>[\w.-]+/[\w.-]+) (?P<sha>[0-9a-f]+)\)")
REWRITTEN = "rewritten variant whose code is not in the project history"
FIELD = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
RUNNERS = {"tox": "python -m pytest", "py.test": "python -m pytest", "pytest": "python -m pytest",
           "python3": "python"}
MOVED = {"jakubroztocil/httpie": "httpie/cli", "huge-success/sanic": "sanic-org/sanic"}
ERROR_LINE = re.compile(r"^(E |ERROR|INTERNALERROR> \w+(Error|Exception|Warning)|\w+(Error|Exception):)")
UNITTEST = re.compile(r"^(?P<name>\w+) \((?P<where>[\w.]+)\)")
VERDICT = re.compile(r"\.\.\. (?P<verdict>ok|FAIL|ERROR|skipped|expected failure|unexpected success)")


def module_names(path: str) -> list[str]:
    parts = Path(path).with_suffix("").parts
    names = []
    for start, part in enumerate(parts):
        if part in ("src", "lib"):
            continue
        tail = parts[start:]
        if tail[-1] == "__init__":
            tail = tail[:-1]
        if tail:
            names.append(".".join(tail))
    return names[:2]


def run(cmd: list[str] | str, cwd: Path | None = None, timeout: int = 1800,
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False,
                              env={**os.environ, **env} if env else None, shell=isinstance(cmd, str))
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else e.stdout or ""
        return subprocess.CompletedProcess(cmd, 124, out, f"timeout after {timeout}s")


def recipe_for(recipes: dict, repo: str, case: str) -> dict:
    base, own = recipes.get(repo, {}), recipes.get(case, {})
    merged = {**base, **own}
    merged["extra"] = base.get("extra", []) + own.get("extra", [])
    merged["env"] = {**base.get("env", {}), **own.get("env", {})}
    return merged


def resolve(clone: Path, fix: str) -> tuple[str, str]:
    sha = git(clone, "rev-parse", "--verify", "--quiet", f"{fix}^{{commit}}")
    parent = git(clone, "rev-parse", "--verify", "--quiet", f"{sha}^") if sha else ""
    if not parent:
        run(["git", "-C", str(clone), "fetch", "-q", "--unshallow", "--tags"])
        sha = git(clone, "rev-parse", "--verify", "--quiet", f"{fix}^{{commit}}")
        parent = git(clone, "rev-parse", "--verify", "--quiet", f"{sha}^")
    return sha, parent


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
         "hatch-vcs", "cython", "maturin", "scikit-build-core", "meson-python", "versioneer", "hatch-fancy-pypi-readme")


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


def system(tree: Path, recipe: dict) -> list[str]:
    log = []
    if recipe.get("apt") and shutil.which("sudo"):
        run(["sudo", "apt-get", "update", "-qq"])
        r = run(["sudo", "apt-get", "install", "-y", "-qq", "--no-install-recommends", *recipe["apt"]])
        log.append(r.stderr[-400:])
    if recipe.get("submodules"):
        run(["git", "-C", str(tree), "submodule", "update", "--init", "--recursive", "--depth", "1"])
    return log


def install(venv: Path, tree: Path, python: str, recipe: dict, cutoff: str = "") -> tuple[bool, str]:
    log = system(tree, recipe)
    target = tree / recipe.get("subdir", "")
    env = recipe.get("env") or None
    r = run(["uv", "venv", "-q", "-p", python, str(venv)])
    log.append(r.stderr[-400:])
    pip = ["uv", "pip", "install", "-q", "-p", str(venv / "bin" / "python")]
    if cutoff and not recipe.get("no_cutoff"):
        cutoff = max(cutoff, recipe.get("cutoff_floor", cutoff))
        pip += ["--exclude-newer", f"{cutoff}T23:59:59Z"]
        pip += [arg for tool in TOOLS for arg in ("--exclude-newer-package", f"{tool}=2026-12-07T00:00:00Z")]
        pip += [arg for name, day in recipe.get("later", {}).items()
                for arg in ("--exclude-newer-package", f"{name}={day}T23:59:59Z")]
    if recipe.get("pre"):
        r = run(pip + recipe["pre"], cwd=target, env=env)
        log.append(r.stderr[-400:])
    isolation = ["--no-build-isolation"] if recipe.get("no_build_isolation") else []
    if recipe.get("install"):
        for command in recipe["install"]:
            r = run(pip + isolation + command.split(), cwd=target, env=env)
            log.append(r.stderr[-800:])
            if r.returncode:
                return False, "\n".join(log)
    else:
        for req in REQUIREMENTS:
            if (target / req).exists():
                r = run(pip + ["-r", req], cwd=target, env=env)
                log.append(r.stderr[-400:])
        extras, groups = project_meta(target)
        spec = f"{target}[{','.join(extras)}]" if extras else str(target)
        r = run(pip + isolation + ["-e", spec] + [arg for g in groups for arg in ("--group", g)], cwd=target, env=env)
        log.append(r.stderr[-800:])
        if r.returncode and (extras or groups):
            r = run(pip + isolation + ["-e", str(target)], cwd=target, env=env)
            log.append(r.stderr[-800:])
        if r.returncode:
            return False, "\n".join(log)
    r = run(pip + ["pytest", "pytest-timeout"] + recipe.get("extra", []), cwd=target, env=env)
    log.append(r.stderr[-400:])
    python_bin = str(venv / "bin" / "python")
    for command in recipe.get("setup", []):
        r = run(command.format(python=python_bin), cwd=target, env=env, timeout=900)
        log.append(f"$ {command}: exit {r.returncode}\n{(r.stdout + r.stderr)[-400:]}")
    return True, "\n".join(log)


def import_path(cwd: Path, env: dict[str, str] | None = None) -> dict[str, str]:
    paths = [str(cwd)] + ([str(cwd / "src")] if (cwd / "src").is_dir() else [])
    return {**(env or {}), "PYTHONPATH": os.pathsep.join(paths)}


def pytest(venv: Path, cwd: Path, tests: list[str], report: Path, timeout: int,
           args: list[str] | None = None, env: dict[str, str] | None = None) -> tuple[dict[str, str], str]:
    report.unlink(missing_ok=True)
    r = run([str(venv / "bin" / "python"), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
             *(args if args is not None else ["--timeout=120"]), f"--junitxml={report}", *tests], cwd=cwd,
            timeout=timeout, env=import_path(cwd, env))
    outcomes: dict[str, str] = {}
    if report.exists():
        for case in ET.parse(report).getroot().iter("testcase"):
            name = f"{case.get('classname')}::{case.get('name')}"
            kinds = {child.tag for child in case}
            outcomes[name] = ("failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds
                              else "passed")
    return outcomes, (r.stdout + r.stderr)[-8000:]


def driven(recipe: dict, tests: list[str]) -> list[str]:
    spec = recipe.get("driver")
    if not spec:
        return tests
    data = [t for t in tests if t.startswith(spec["data"])]
    names = [Path(t).stem for t in data]
    rest = [t for t in tests if t not in data]
    if not names:
        return rest
    if spec.get("param"):
        return rest + [f"{spec['runner']}[{n}]" for n in names]
    return rest + [spec["runner"], "-k", " or ".join(names)]


def unittest_outcomes(output: str) -> dict[str, str]:
    outcomes: dict[str, str] = {}
    pending = ""
    for line in output.splitlines():
        head = UNITTEST.match(line)
        if head:
            where = head["where"]
            pending = where if where.endswith("." + head["name"]) else f"{where}::{head['name']}"
        verdict = VERDICT.search(line)
        if pending and verdict:
            kind = verdict["verdict"]
            outcomes[pending] = ("passed" if kind in ("ok", "expected failure") else
                                 "skipped" if kind == "skipped" else "failed")
            pending = ""
    return outcomes


def labels(tests: list[str], strip: str) -> list[str]:
    return [t[len(strip):] if strip and t.startswith(strip) else t for t in tests]


def unittest(venv: Path, cwd: Path, tests: list[str], recipe: dict, timeout: int) -> tuple[dict[str, str], str]:
    names = [t[:-3].replace("/", ".") for t in labels(tests, recipe.get("label_strip", ""))]
    command = recipe["command"].format(python=venv / "bin" / "python", labels=" ".join(names))
    r = run(shlex.split(command), cwd=cwd, timeout=timeout, env=import_path(cwd, recipe.get("env")))
    output = r.stdout + r.stderr
    return unittest_outcomes(output), output[-2000:]


def check(venv: Path, cwd: Path, tests: list[str], recipe: dict, report: Path) -> tuple[dict[str, str], str]:
    timeout = recipe.get("timeout", 1200)
    if recipe.get("command"):
        return unittest(venv, cwd, tests, recipe, timeout)
    return pytest(venv, cwd, tests, report, timeout, ["--timeout=120", *recipe.get("pytest_args", [])],
                  recipe.get("env"))


def validate(case_dir: Path, repos: Path, work: Path, recipes: dict) -> dict:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    if BIP.match(meta["source"]):
        return validate_bugsinpy(case_dir, repos, work)
    m = SOURCE.match(meta["source"])
    name = m["repo"]
    recipe = recipe_for(recipes, name, meta["id"])
    result = {"case": meta["id"], "repo": name}
    if recipe.get("exclude"):
        return {**result, "status": "excluded", "reason": recipe["exclude"]}
    clone = ensure_clone(name, repos, full=recipe.get("full_clone", False))
    fix, parent = resolve(clone, m["fix"])
    tests, sources = changed(clone, parent, fix)
    result.update({"fix": fix, "parent": parent, "tests": tests, "sources": sources})
    tree = work / "trees" / meta["id"]
    venv = work / "venvs" / meta["id"]
    worktree(clone, tree, parent)
    ok, log = install(venv, tree, recipe.get("python", "3.12"), recipe, commit_day(clone, fix))
    if not ok:
        return {**result, "status": "install_failed", "log": log[-1500:]}
    run(["git", "-C", str(tree), "checkout", fix, "--", *tests])
    sub = recipe.get("subdir", "")
    cwd = tree / sub
    selected = recipe.get("tests") or driven(recipe, [t[len(sub) + 1:] if sub and t.startswith(sub + "/") else t
                                                      for t in tests if t.endswith(".py") and "conftest" not in t
                                                      and (not sub or t.startswith(sub + "/"))])
    before, before_tail = check(venv, cwd, selected, recipe, work / f"{meta['id']}-before.xml")
    run(["git", "-C", str(tree), "checkout", fix, "--", *sources])
    after, after_tail = check(venv, cwd, selected, recipe, work / f"{meta['id']}-after.xml")
    f2p = sorted(t for t, o in before.items() if o == "failed" and after.get(t) == "passed")
    p2p = sorted(t for t, o in before.items() if o == "passed" and after.get(t) == "passed")
    status = "valid" if f2p else ("no_tests_ran" if not before else "no_fail_to_pass")
    out = {**result, "status": status, "fail_to_pass": f2p, "pass_to_pass": len(p2p),
           "before_failed": sum(o == "failed" for o in before.values()),
           "after_failed": sum(o == "failed" for o in after.values()), "python": recipe.get("python", "3.12")}
    if status != "valid":
        out["before_tail"] = before_tail[-1200:]
        out["after_tail"] = after_tail[-600:]
        out["errors"] = error_lines(before_tail)
        out["install_log"] = log[-800:]
    return out


def error_lines(output: str) -> list[str]:
    return [line[:300] for line in output.splitlines() if ERROR_LINE.match(line)][:6]


def worktree(clone: Path, tree: Path, sha: str) -> None:
    if tree.exists():
        run(["git", "-C", str(clone), "worktree", "remove", "--force", str(tree)])
        shutil.rmtree(tree, ignore_errors=True)
    run(["git", "-C", str(clone), "worktree", "add", "-q", "--detach", str(tree), sha])


def importable(venv: Path, tree: Path, path: str, extra: list[Path] | None = None) -> tuple[bool, str]:
    errors = []
    env = import_path(tree)
    env["PYTHONPATH"] = os.pathsep.join([env["PYTHONPATH"], *map(str, extra or [])])
    for module in module_names(path):
        r = run([str(venv / "bin" / "python"), "-c", f"import {module}"], cwd=tree, timeout=300, env=env)
        if r.returncode == 0:
            return True, ""
        errors.append(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"import {module} failed")
    return False, "; ".join(errors)


def prepare_real(case_dir: Path, repos: Path, work: Path, recipes: dict) -> dict:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    m = SOURCE.match(meta["source"])
    recipe = recipe_for(recipes, m["repo"], meta["id"])
    if recipe.get("exclude"):
        return {"case": meta["id"], "ok": False, "entry": {}, "log": "excluded: " + recipe["exclude"]}
    clone = ensure_clone(m["repo"], repos, full=recipe.get("full_clone", False))
    fix, parent = resolve(clone, m["fix"])
    _, sources = changed(clone, parent, fix)
    tree, fixed = work / "trees" / meta["id"], work / "fixed" / meta["id"]
    worktree(clone, tree, parent)
    worktree(clone, fixed, parent)
    run(["git", "-C", str(fixed), "checkout", fix, "--", *sources])
    venv = work / "venvs" / meta["id"]
    ok, log = install(venv, tree, recipe.get("python", "3.12"), recipe, commit_day(clone, fix))
    sub = recipe.get("subdir", "")
    paths = [sub, f"{sub}/src"] if sub else []
    entry = {"python": str(venv / "bin" / "python"), "root": str(tree), "fixed_root": str(fixed),
             "fixed_files": sources, "paths": paths}
    if ok:
        _, error = importable(venv, tree, sources[0][len(sub):].lstrip("/") if sub else sources[0],
                              [tree / p for p in paths])
        log += "\n" + error
    return {"case": meta["id"], "ok": ok, "entry": entry, "log": log[-800:]}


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
            entry["fixed_files"] = CHANGED.findall(fix.read_text(encoding="utf-8"))
    venv = work / "venvs" / f"host-{m['repo'].replace('/', '__')}-{sha[:10]}"
    ok, log = True, ""
    day = commit_day(clone, sha)
    if not (venv / "bin" / "python").exists():
        ok, log = install(venv, tree, recipe.get("python", "3.8"), recipe, day)
    own = recipes.get(meta["id"], {}).get("extra", [])
    if ok and own:
        cutoff = max(day, recipe.get("cutoff_floor", day))
        r = run(["uv", "pip", "install", "-q", "-p", str(venv / "bin" / "python"), "--exclude-newer",
                 f"{cutoff}T23:59:59Z", *own])
        log += r.stderr[-400:]
    entry["python"] = str(venv / "bin" / "python")
    for path in CHANGED.findall((case_dir / "change.diff").read_text(encoding="utf-8")):
        if ok:
            ok, error = importable(venv, tree, path)
            log += "\n" + error
    return {"case": meta["id"], "ok": ok, "entry": entry, "log": log[-800:]}


def text_of(path: Path) -> str:
    if not path.exists():
        return ""
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    return data.decode("utf-8", errors="replace")


def bugsinpy(repos: Path, project: str, bug: str) -> dict:
    root = repos / "BugsInPy"
    if not root.exists():
        run(["git", "clone", "-q", "--depth", "1", "https://github.com/soarsmu/BugsInPy", str(root)])
    folder = next(p for p in (root / "projects").iterdir() if p.name.lower() == project.lower())
    bug_dir = folder / "bugs" / bug
    info = dict(FIELD.findall(text_of(bug_dir / "bug.info")))

    def lines(name: str) -> list[str]:
        return [line.strip() for line in text_of(bug_dir / name).splitlines() if line.strip()]

    return {"python": info["python_version"], "buggy": info["buggy_commit_id"], "fixed": info["fixed_commit_id"],
            "run": lines("run_test.sh"), "setup": lines("setup.sh"),
            "requirements": [r for r in lines("requirements.txt") if not r.startswith("pkg-resources")]}


def conda_env(venv: Path, version: str) -> tuple[bool, str]:
    conda = os.environ.get("MAMBA_EXE") or shutil.which("micromamba") or shutil.which("conda")
    if not conda:
        return False, "neither micromamba nor conda is available"
    shutil.rmtree(venv, ignore_errors=True)
    r = subprocess.CompletedProcess([], 1, "", "")
    for spec in (version, ".".join(version.split(".")[:2])):
        r = run([conda, "create", "-y", "-q", "-p", str(venv), "-c", "conda-forge", "--override-channels",
                 f"python={spec}", "pip", "setuptools<60"])
        if r.returncode == 0:
            return True, f"python {spec}"
    return False, r.stderr[-600:]


def install_bugsinpy(venv: Path, tree: Path, meta: dict) -> tuple[bool, str]:
    ok, log = conda_env(venv, meta["python"])
    if not ok:
        return False, log
    bin_dir = venv / "bin"
    env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    pip = [str(bin_dir / "python"), "-m", "pip", "install", "-q"]
    requirements = tree / ".bugsinpy-requirements.txt"
    requirements.write_text("\n".join(meta["requirements"]) + "\n", encoding="utf-8")
    r = run(pip + ["-r", str(requirements)], cwd=tree, env=env)
    if r.returncode:
        failed = [req for req in meta["requirements"] if run(pip + [req], cwd=tree, env=env).returncode]
        log += f"\nrequirements not installed: {failed}"
    requirements.unlink()
    for command in meta["setup"]:
        r = run(command, cwd=tree, env=env, timeout=1800)
        log += f"\n$ {command}: {r.returncode} {r.stderr[-300:]}"
    run(pip + ["pytest"], cwd=tree, env=env)
    return True, log


def bugsinpy_tests(meta: dict) -> tuple[list[str], list[str]]:
    pytest_ids, unittest_ids = [], []
    for line in meta["run"]:
        words = line.split()
        command = " ".join(words[:3]) if words[:3] == ["python", "-m", "pytest"] else words[0]
        if words[:3] in (["python", "-m", "unittest"], ["python3", "-m", "unittest"]):
            unittest_ids += [w for w in words[3:] if not w.startswith("-")]
        elif RUNNERS.get(command, command) == "python -m pytest" or words[:3] == ["python3", "-m", "pytest"]:
            pytest_ids += [w for w in words if "::" in w or w.endswith(".py")]
    return pytest_ids, unittest_ids


def run_bugsinpy(venv: Path, tree: Path, meta: dict, report: Path) -> tuple[dict[str, str], str]:
    pytest_ids, unittest_ids = bugsinpy_tests(meta)
    outcomes, tail = {}, ""
    if pytest_ids:
        outcomes, tail = pytest(venv, tree, pytest_ids, report, 1200, [])
    if unittest_ids:
        r = run([str(venv / "bin" / "python"), "-m", "unittest", "-v", *unittest_ids], cwd=tree, timeout=1200,
                env=import_path(tree))
        outcomes.update(unittest_outcomes(r.stdout + r.stderr))
        tail += (r.stdout + r.stderr)[-2000:]
    return outcomes, tail


def validate_bugsinpy(case_dir: Path, repos: Path, work: Path) -> dict:
    case = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    if case.get("set") == "D2r":
        return {"case": case["id"], "status": "excluded", "reason": REWRITTEN}
    m = BIP.match(case["source"])
    meta = bugsinpy(repos, m["project"], m["bug"])
    clone = ensure_clone(m["repo"], repos, full=True)
    tests, sources = changed(clone, meta["buggy"], meta["fixed"])
    result = {"case": case["id"], "repo": m["repo"], "fix": meta["fixed"], "parent": meta["buggy"], "tests": tests,
              "sources": sources, "python": meta["python"]}
    tree, venv = work / "trees" / case["id"], work / "venvs" / case["id"]
    worktree(clone, tree, meta["buggy"])
    run(["git", "-C", str(tree), "checkout", meta["fixed"], "--", *tests])
    ok, log = install_bugsinpy(venv, tree, meta)
    if not ok:
        return {**result, "status": "install_failed", "log": log[-1500:]}
    before, before_tail = run_bugsinpy(venv, tree, meta, work / f"{case['id']}-before.xml")
    run(["git", "-C", str(tree), "checkout", meta["fixed"], "--", *sources])
    after, after_tail = run_bugsinpy(venv, tree, meta, work / f"{case['id']}-after.xml")
    f2p = sorted(t for t, o in before.items() if o == "failed" and after.get(t) == "passed")
    status = "valid" if f2p else ("no_tests_ran" if not before else "no_fail_to_pass")
    out = {**result, "status": status, "fail_to_pass": f2p,
           "before_failed": sum(o == "failed" for o in before.values()),
           "after_failed": sum(o == "failed" for o in after.values()), "install_log": log[-600:]}
    if status != "valid":
        out["before_tail"] = before_tail[-1200:]
        out["after_tail"] = after_tail[-600:]
    return out


def prepare_bugsinpy(case_dir: Path, repos: Path, work: Path) -> dict:
    case = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    if case.get("set") == "D2r":
        return {"case": case["id"], "ok": False, "entry": {}, "log": "excluded: " + REWRITTEN}
    m = BIP.match(case["source"])
    meta = bugsinpy(repos, m["project"], m["bug"])
    clone = ensure_clone(m["repo"], repos, full=True)
    _, sources = changed(clone, meta["buggy"], meta["fixed"])
    tree, fixed = work / "trees" / case["id"], work / "fixed" / case["id"]
    worktree(clone, tree, meta["buggy"])
    worktree(clone, fixed, meta["buggy"])
    run(["git", "-C", str(fixed), "checkout", meta["fixed"], "--", *sources])
    venv = work / "venvs" / case["id"]
    ok, log = install_bugsinpy(venv, tree, meta)
    entry = {"python": str(venv / "bin" / "python"), "root": str(tree), "fixed_root": str(fixed),
             "fixed_files": sources}
    if ok:
        _, error = importable(venv, tree, sources[0])
        log += "\n" + error
    return {"case": case["id"], "ok": ok, "entry": entry, "log": log[-800:]}


def checkout(case_dir: Path, repos: Path, work: Path, recipes: dict) -> tuple[str, Path | None]:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    source = meta.get("source", "")
    seeded, bip, real = SEEDED.match(source), BIP.match(source), SOURCE.match(source)
    if seeded or bip:
        found = seeded or bip
        clone = ensure_clone(MOVED.get(found["repo"], found["repo"]) if seeded else found["repo"], repos, full=True)
        base = git(clone, "rev-parse", "--verify", "--quiet", f"{found['sha']}^{{commit}}")
    elif real:
        clone = ensure_clone(real["repo"], repos, full=recipe_for(recipes, real["repo"], meta["id"]).get("full_clone",
                                                                                                         False))
        base = resolve(clone, real["fix"])[1]
    else:
        return meta["id"], None
    if not base:
        return meta["id"], None
    tree = work / "review-trees" / meta["id"]
    worktree(clone, tree, base)
    if not tree.exists():
        return meta["id"], None
    shutil.copytree(case_dir / "repo", tree, dirs_exist_ok=True)
    return meta["id"], tree


def prepare(case_dir: Path, repos: Path, work: Path, recipes: dict) -> dict:
    meta = yaml.safe_load((case_dir / "case.yaml").read_text(encoding="utf-8"))
    source = meta.get("source") or ""
    if not source:
        entry = {"python": sys.executable, "root": str((case_dir / "repo").resolve())}
        return {"case": meta["id"], "ok": True, "entry": entry, "log": ""}
    if SEEDED.match(source):
        return prepare_seeded(case_dir, repos, work, recipes)
    if BIP.match(source):
        return prepare_bugsinpy(case_dir, repos, work)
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
    ap.add_argument("--trees", action="store_true", help="check out each case's full repository and write a map")
    ap.add_argument("--repo-map", type=Path, default=Path("/tmp/envwork/repo-map.json"))
    args = ap.parse_args()
    recipes = yaml.safe_load(args.recipes.read_text(encoding="utf-8")) if args.recipes.exists() else {}
    for sub in ("trees", "fixed", "venvs"):
        (args.work / sub).mkdir(parents=True, exist_ok=True)
    if args.trees:
        (args.work / "review-trees").mkdir(parents=True, exist_ok=True)
        trees = {}
        for case in args.cases:
            cid, tree = checkout(case, args.repos, args.work, recipes or {})
            if tree is not None:
                trees[cid] = str(tree)
            print("CHECKED OUT" if tree else "NO TREE", cid, flush=True)
        args.repo_map.write_text(json.dumps(trees, indent=1), encoding="utf-8")
        return
    if args.prepare:
        mapping = json.loads(args.exec_map.read_text(encoding="utf-8")) if args.exec_map.exists() else {}
        for case in args.cases:
            res = prepare(case, args.repos, args.work, recipes or {})
            if res["ok"]:
                mapping[res["case"]] = res["entry"]
            print("PREPARED" if res["ok"] else "UNPREPARED", res["case"], res["log"][-700:] if not res["ok"] else "",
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
