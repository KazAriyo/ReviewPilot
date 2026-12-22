from __future__ import annotations

import argparse
import shlex
import shutil
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MATERIALS = ROOT / "study" / "pull_requests"
CASES = ROOT / "benchmark" / "cases"
WRITTEN = {"P1": ("checkout.py", "demo_app/checkout.py"), "P2": ("store.py", "demo_shop/store.py")}
REAL = {"P3": ("rec-luigi-3491", "luigi/safe_extractor.py"),
        "P4": ("rec-pipenv-6818", "pipenv/utils/dependencies.py")}
README = """# Study repository

Four changes to review. Each is a separate pull request.

`luigi/` is from spotify/luigi (Apache License 2.0) and `pipenv/` is from pypa/pipenv (MIT License).
"""
WORKFLOW = """name: ReviewPilot
on:
  pull_request:
    types: [opened]
permissions:
  contents: read
  pull-requests: write
jobs:
  review:
    if: endsWith(github.head_ref, '-b')
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@{checkout}
        with:
          persist-credentials: false
      - uses: KazAriyo/ReviewPilot@{ref}
        env:
          GITHUB_TOKEN: ${{{{ secrets.GITHUB_TOKEN }}}}
          ANTHROPIC_API_KEY: ${{{{ secrets.ANTHROPIC_API_KEY }}}}
"""


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=Study", "-c", "user.email=study@example.invalid", *args], cwd=repo,
                   check=True, capture_output=True)


def checkout_pin() -> str:
    text = (ROOT / "examples" / "workflow" / "reviewpilot.yml").read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if "actions/checkout@" in l)
    return line.split("actions/checkout@")[1].strip()


def place(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def add_change(name: str, repo: Path) -> None:
    if name in WRITTEN:
        source, target = WRITTEN[name]
        place(MATERIALS / source, repo / target)
    else:
        case, target = REAL[name]
        place(CASES / case / "repo" / target, repo / target)


def base(repo: Path, ref: str) -> None:
    (repo / "README.md").write_text(README, encoding="utf-8")
    workflow = repo / ".github" / "workflows" / "reviewpilot.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text(WORKFLOW.format(checkout=checkout_pin(), ref=ref), encoding="utf-8")
    for package in ("demo_app", "demo_shop"):
        (repo / package).mkdir()
        (repo / package / "__init__.py").write_text("", encoding="utf-8")
    place(ROOT / "demo_app" / "money.py", repo / "demo_app" / "money.py")
    for name, (case, _) in REAL.items():
        add_change(name, repo)
        git(repo, "apply", "-R", str(CASES / case / "change.diff"))


def build(repo: Path, ref: str) -> list[str]:
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    base(repo, ref)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Starting point")
    texts = yaml.safe_load((MATERIALS / "descriptions.yaml").read_text(encoding="utf-8"))
    commands = []
    for name, text in texts.items():
        for copy in ("a", "b"):
            branch = f"{name.lower()}-{copy}"
            git(repo, "checkout", "-q", "-b", branch, "main")
            add_change(name, repo)
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", text["title"], "--date", f"2027-01-04T09:00:0{'ab'.index(copy)}+00:00")
            commands.append(f"gh pr create --base main --head {branch} --title {shlex.quote(text['title'])} "
                            f"--body {shlex.quote(text['body'])}")
    git(repo, "checkout", "-q", "main")
    return commands


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the study repository: a plain copy (-a) and a tool copy (-b) "
                                             "of each pull request")
    ap.add_argument("folder", type=Path, help="new folder for the repository")
    ap.add_argument("--ref", required=True, help="commit of the frozen ReviewPilot release")
    args = ap.parse_args()
    commands = build(args.folder, args.ref)
    script = args.folder.parent / f"{args.folder.name}-open-pull-requests.sh"
    script.write_text("set -e\n" + "\n".join(commands) + "\n", encoding="utf-8")
    print(f"built {args.folder}; push every branch, add the ANTHROPIC_API_KEY secret, then run {script} inside it")


if __name__ == "__main__":
    main()
