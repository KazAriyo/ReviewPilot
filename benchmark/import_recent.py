from __future__ import annotations

import argparse
import random
import re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from import_bugsinpy import add_selection_args, buggy_lines, candidate, enclosing_function, write_case

PROJECTS = [
    "psf/requests", "psf/black", "pallets/flask", "pallets/click", "pallets/jinja", "pallets/werkzeug",
    "encode/httpx", "encode/starlette", "encode/uvicorn", "fastapi/fastapi", "fastapi/typer",
    "pydantic/pydantic", "sqlalchemy/sqlalchemy", "scrapy/scrapy", "Textualize/rich", "Textualize/textual",
    "httpie/cli", "sanic-org/sanic", "spotify/luigi", "cookiecutter/cookiecutter", "nvbn/thefuck",
    "yt-dlp/yt-dlp", "pytest-dev/pytest", "pypa/pip", "python-poetry/poetry", "celery/celery",
    "aio-libs/aiohttp", "tornadoweb/tornado", "marshmallow-code/marshmallow", "arrow-py/arrow",
    "dateutil/dateutil", "tqdm/tqdm", "python-attrs/attrs", "pylint-dev/pylint", "mkdocs/mkdocs",
    "jazzband/pip-tools", "pypa/setuptools", "boto/boto3", "ansible/ansible", "django/django",
    "pandas-dev/pandas", "matplotlib/matplotlib", "scikit-learn/scikit-learn", "streamlit/streamlit",
    "python/mypy", "sphinx-doc/sphinx", "mitmproxy/mitmproxy", "beetbox/beets", "borgbackup/borg",
    "pypa/pipenv", "sympy/sympy", "networkx/networkx", "Pylons/pyramid", "falconry/falcon",
    "urllib3/urllib3", "python-jsonschema/jsonschema", "PyGithub/PyGithub", "pypa/packaging", "pypa/build",
    "pypa/hatch", "tox-dev/tox", "Pylons/waitress", "benoitc/gunicorn", "encode/django-rest-framework",
    "python-babel/babel", "lepture/mistune", "Python-Markdown/markdown", "boto/botocore",
    "getsentry/sentry-python", "pytest-dev/pluggy", "pytest-dev/pytest-mock", "HypothesisWorks/hypothesis",
    "more-itertools/more-itertools", "python-trio/trio", "agronholm/anyio", "Delgan/loguru", "python-attrs/cattrs",
    "rq/rq", "pdm-project/pdm", "pre-commit/pre-commit", "PyCQA/flake8", "PyCQA/isort", "asottile/pyupgrade",
    "pygments/pygments", "ipython/ipython", "scrapy/parsel", "scrapy/w3lib", "jupyter/nbformat", "certbot/certbot",
    "wagtail/wagtail", "pallets/quart", "pallets/itsdangerous", "pyinstaller/pyinstaller", "fsspec/filesystem_spec",
    "python-pillow/Pillow", "Textualize/rich-click", "conan-io/conan", "kivy/kivy", "zulip/zulip",
]
FIX = re.compile(r"\b(fix(e[sd])?|bug|crash|regression|incorrect|wrong)\b", re.I)
SKIP = re.compile(r"\b(typo|docs?|documentation|ci|lint|typing|type hints?|mypy|deps?|bump|revert)\b", re.I)
EXCLUDED = {
    "b3fcb15c28": "changes only when a message is logged",
    "5e9c01adaa": "changes only the text of an error message",
    "f801a5e60f": "works around a bug in a third-party library",
    "c804c2026c": "works around a bug in a third-party library",
    "1c5499f58a": "changes only what is printed",
    "dea18eb6b0": "changes only the text of an error message",
    "1374f7915d": "changes only the text of an error message",
    "0744fd993b": "changes only where a warning is reported",
}
TEST = re.compile(r"(^|/)(tests?|testing)(/|_)|(^|/)test_[^/]*\.py$|_test\.py$|conftest\.py$")
DOC = re.compile(r"\.(md|rst|txt)$|(^|/)(changes?|changelog|news|docs?)(/|\.|$)", re.I)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False).stdout


def clone(name: str, root: Path, since: str) -> Path | None:
    dest = root / name.replace("/", "__")
    if not dest.exists():
        r = subprocess.run(["git", "clone", "-q", "--filter=blob:none", f"--shallow-since={since}",
                            f"https://github.com/{name}", str(dest)], capture_output=True, text=True, check=False)
        if r.returncode != 0:
            return None
    return dest


def candidates(repo: Path, since: str, until: str, max_changed: int) -> list[dict]:
    out = []
    log = git(repo, "log", "--first-parent", f"--since={since}", f"--until={until}", "--format=%H%x09%P%x09%cs%x09%s")
    for line in log.splitlines():
        sha, parents, date, subject = line.split("\t", 3)
        parent = parents.split(" ")[0] if parents else ""
        if not parent or not FIX.search(subject) or SKIP.search(subject) or sha[:10] in EXCLUDED:
            continue
        files = git(repo, "diff", "--name-only", parent, sha).split()
        src = [f for f in files if f.endswith(".py") and not TEST.search(f)]
        tests = [f for f in files if TEST.search(f)]
        other = [f for f in files if f not in src and f not in tests and not DOC.search(f)]
        if len(src) != 1 or not tests or other:
            continue
        patch = git(repo, "diff", "-U3", parent, sha, "--", src[0])
        patch = re.sub(r"\A.*?(?=^--- )", "", patch, flags=re.S | re.M)
        if candidate(patch, max_changed):
            out.append({"sha": sha, "parent": parent, "date": date, "subject": subject, "path": src[0],
                        "patch": patch})
    return out


def build(repo: Path, name: str, c: dict, out: Path, set_name: str = "D5", prefix: str = "rec") -> bool:
    buggy = subprocess.run(["git", "-C", str(repo), "show", f"{c['parent']}:{c['path']}"], capture_output=True,
                           text=True, check=False)
    if buggy.returncode != 0:
        return False
    source = buggy.stdout
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / c["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")
        applied = subprocess.run(["patch", "-p1", "--silent", "--no-backup-if-mismatch"], cwd=tmp,
                                 input=c["patch"], text=True, capture_output=True, check=False)
        if applied.returncode != 0:
            return False
    start, end = buggy_lines(c["patch"])
    block = enclosing_function(source, start, end)
    if block is None:
        return False
    first, last, func = block
    lines = source.splitlines(keepends=True)
    without = "".join(lines[: first - 1] + lines[last:])
    pr = re.search(r"#(\d+)", c["subject"])
    ref = f"{name}#{pr.group(1)}" if pr else f"{name}@{c['sha'][:10]}"
    case_id = f"{prefix}-{name.split('/')[1].lower()}-{pr.group(1) if pr else c['sha'][:8]}"
    defect = {"id": "d1", "file": c["path"], "line_start": start, "line_end": end, "category": "logic",
              "any_category": True, "confirm": True, "description": f"Real bug fixed in {ref} ({c['date']})"}
    meta = {"title": f"Add {func}", "body": "",
            "source": f"{ref}, fix {c['sha'][:10]} committed {c['date']}, buggy parent {c['parent'][:10]}",
            "defects": [defect]}
    return write_case(out, case_id, set_name, c["path"], without, source, meta, c["patch"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "cases")
    ap.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()) / "recent-repos")
    ap.add_argument("--since", default="2026-07-01")
    ap.add_argument("--until", default="2026-12-01")
    add_selection_args(ap)
    ap.add_argument("--keep-existing", action="store_true",
                    help="keep the cases already in --out and add new ones until there are --n in total")
    ap.add_argument("--set", dest="set_name", default="D5")
    ap.add_argument("--prefix", default="rec")
    ap.add_argument("--projects", type=Path, help="file of more projects to search, one per line")
    ap.add_argument("--used", type=Path, help="skip every fix already used by a case under this directory")
    args = ap.parse_args()

    args.work.mkdir(parents=True, exist_ok=True)
    pool: dict[str, list[dict]] = defaultdict(list)
    repos: dict[str, Path] = {}
    extra = args.projects.read_text(encoding="utf-8").split() if args.projects else []
    for name in dict.fromkeys(PROJECTS + extra):
        repo = clone(name, args.work, "2026-06-01")
        if repo is None:
            print(f"{name}: clone failed", flush=True)
            continue
        repos[name] = repo
        pool[name] = candidates(repo, args.since, args.until, args.max_changed)
        print(f"{name}: {len(pool[name])} candidates", flush=True)

    have: dict[str, int] = defaultdict(int)
    present: set[str] = set()
    used = {m.group(1) for case in (args.used.glob("*/case.yaml") if args.used else [])
            for m in [re.search(r"fix ([0-9a-f]{10})", case.read_text(encoding="utf-8"))] if m}
    if args.keep_existing:
        for case in args.out.glob(f"{args.prefix}-*/case.yaml"):
            text = case.read_text(encoding="utf-8")
            source = re.search(r"source: ([\w.-]+/[\w.-]+)[#@].*?fix ([0-9a-f]{10})", text)
            if source:
                have[source.group(1)] += 1
                present.add(source.group(2))
    rng = random.Random(args.seed)
    names = sorted(n for n in pool if pool[n])
    rng.shuffle(names)
    for n in names:
        pool[n].sort(key=lambda c: c["sha"])
        rng.shuffle(pool[n])
    built: list[str] = []
    total = len(present)
    for round_ in range(args.per_project):
        for n in names:
            while pool[n] and total < args.n and have[n] <= round_:
                c = pool[n].pop(0)
                if c["sha"][:10] in present or c["sha"][:10] in used:
                    continue
                if build(repos[n], n, c, args.out, args.set_name, args.prefix):
                    have[n] += 1
                    total += 1
                    built.append(f"{n} {c['sha'][:10]} {c['subject'][:60]}")
                    break
    print(f"built {len(built)} cases")
    for b in built:
        print(" ", b)


if __name__ == "__main__":
    main()
