import subprocess

import yaml

from study import build_repository as study

FROM_KEYS = yaml.safe_load((study.ROOT / "study" / "answer_keys.yaml").read_text(encoding="utf-8"))


def out(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def test_both_copies_match_and_every_labelled_defect_is_on_a_changed_line(tmp_path):
    repo = tmp_path / "study"
    commands = study.build(repo, "0" * 40)
    assert len(commands) == 8
    for name, key in FROM_KEYS.items():
        plain, tool = out(repo, "diff", "main", f"{name.lower()}-a"), out(repo, "diff", "main", f"{name.lower()}-b")
        assert plain == tool
        assert out(repo, "rev-parse", f"{name.lower()}-a") != out(repo, "rev-parse", f"{name.lower()}-b")
        added = [l for l in plain.splitlines() if l.startswith("+") and not l.startswith("+++")]
        assert 0 < len(added) <= 60
        assert key["defects"]
        for d in key["defects"]:
            blame = out(repo, "blame", "-s", f"{name.lower()}-a", f"-L{d['line']},{d['line']}", "--", d["file"])
            line = blame.split(")", 1)[1].strip()
            assert any(line and line in a for a in added), d["id"]


def test_nothing_shown_to_participants_gives_the_answers_away(tmp_path):
    repo = tmp_path / "study"
    commands = "\n".join(study.build(repo, "0" * 40)).lower()
    shown = commands + out(repo, "log", "--all", "--format=%s%b").lower() + (repo / "README.md").read_text().lower()
    for word in ("planted", "seeded", "defect", "bug", "injection", "traversal", "cwe", "hard-coded", "precedence"):
        assert word not in shown, word


def test_only_the_tool_copies_are_reviewed(tmp_path):
    study.build(tmp_path / "study", "0" * 40)
    flow = yaml.safe_load((tmp_path / "study" / ".github" / "workflows" / "reviewpilot.yml").read_text())
    job = flow["jobs"]["review"]
    assert job["if"] == "endsWith(github.head_ref, '-b')"
    assert job["steps"][1]["uses"] == "KazAriyo/ReviewPilot@" + "0" * 40
    assert set(job["steps"][1]["env"]) == {"GITHUB_TOKEN", "ANTHROPIC_API_KEY"}
    assert flow["permissions"] == {"contents": "read", "pull-requests": "write"}
