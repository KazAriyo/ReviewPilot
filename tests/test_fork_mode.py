import json

from reviewpilot import cli, static
from reviewpilot.providers import MockProvider

HEAD = "a" * 40
BASE = "b" * 40
CONFIG = "features: {semgrep: false, context: false, witness: true}\n"
DIFF = ("--- a/pkg/m.py\n+++ b/pkg/m.py\n@@ -1,1 +1,2 @@\n def f(x):\n+    return x / 0\n"
        "--- a/README.md\n+++ b/README.md\n@@ -1,0 +1,1 @@\n+hello\n")
NEW_M = "def f(x):\n    return x / 0\n"
FOUND = json.dumps({"findings": [{"file": "pkg/m.py", "line_start": 2, "line_end": 2, "category": "logic",
                                  "severity": "high", "title": "Division by zero", "message": "m",
                                  "confidence": 0.9}]})


class FakeGitHub:
    pr_head = HEAD
    fork = True
    diff = DIFF
    posted: list = []
    reads: list = []

    def __init__(self, *_):
        pass

    def get_pull(self, repo, number):
        head_repo = "outsider/repo" if FakeGitHub.fork else repo
        return {"number": number, "title": "t", "body": "", "draft": False,
                "head": {"sha": FakeGitHub.pr_head, "repo": {"full_name": head_repo}},
                "base": {"sha": BASE, "repo": {"full_name": repo}}}

    def file_at(self, _repo, path, ref):
        FakeGitHub.reads.append((path, ref))
        if ref == BASE:
            return CONFIG if path == ".reviewpilot.yml" else None
        return NEW_M if path == "pkg/m.py" else "x = 1\n"

    def get_diff(self, *_):
        return FakeGitHub.diff

    def repo_review_comments(self, *_):
        return []

    def posted_findings(self, *_):
        return []

    def post_review(self, *args):
        FakeGitHub.posted.append(args[-2:])


def setup(tmp_path, monkeypatch, request=None, run_head=HEAD, run_event="pull_request"):
    workspace = tmp_path / "work"
    (workspace / "pkg").mkdir(parents=True, exist_ok=True)
    (workspace / "pkg" / "m.py").write_text("def f(x):\n", encoding="utf-8")
    event = {"workflow_run": {"head_sha": run_head, "event": run_event, "conclusion": "success"},
             "repository": {"full_name": "me/repo"}}
    (tmp_path / "event.json").write_text(json.dumps(event), encoding="utf-8")
    req = tmp_path / "reviewpilot-pr.json"
    req.write_text(json.dumps(request or {"number": 7, "head_sha": HEAD, "action": "opened"}), encoding="utf-8")
    for key, value in (("GITHUB_EVENT_NAME", "workflow_run"), ("GITHUB_EVENT_PATH", str(tmp_path / "event.json")),
                       ("GITHUB_WORKSPACE", str(workspace)), ("ANTHROPIC_API_KEY", "k")):
        monkeypatch.setenv(key, value)
    FakeGitHub.pr_head, FakeGitHub.fork, FakeGitHub.diff = HEAD, True, DIFF
    FakeGitHub.posted, FakeGitHub.reads = [], []
    prompts = []

    def make(cfg):
        return MockProvider(lambda s, u: prompts.append(u) or FOUND, name=cfg.name)

    monkeypatch.setattr(cli, "GitHubClient", FakeGitHub)
    monkeypatch.setattr(cli, "make_provider", make)
    return workspace, req, prompts


def test_a_fork_pull_request_is_reviewed_from_the_trusted_base(tmp_path, monkeypatch):
    workspace, req, prompts = setup(tmp_path, monkeypatch)
    assert cli.main(["action", "--fork-request", str(req)]) == 0
    _, findings = FakeGitHub.posted[-1]
    assert [f.title for f in findings] == ["Division by zero"]
    assert (workspace / "pkg" / "m.py").read_text(encoding="utf-8") == NEW_M
    assert not (workspace / "README.md").exists()
    assert ("pkg/m.py", HEAD) in FakeGitHub.reads and (".reviewpilot.yml", BASE) in FakeGitHub.reads
    assert prompts


def test_the_request_must_name_the_commit_this_run_was_for(tmp_path, monkeypatch):
    _, req, _ = setup(tmp_path, monkeypatch, run_head="c" * 40)
    assert cli.main(["action", "--fork-request", str(req)]) == 1
    assert not FakeGitHub.posted


def test_a_pull_request_that_moved_on_is_left_to_the_newer_run(tmp_path, monkeypatch):
    _, req, _ = setup(tmp_path, monkeypatch)
    FakeGitHub.pr_head = "d" * 40
    assert cli.main(["action", "--fork-request", str(req)]) == 0
    assert not FakeGitHub.posted


def test_branches_of_the_repository_itself_use_the_normal_workflow(tmp_path, monkeypatch):
    _, req, _ = setup(tmp_path, monkeypatch)
    FakeGitHub.fork = False
    assert cli.main(["action", "--fork-request", str(req)]) == 0
    assert not FakeGitHub.posted


def test_malformed_requests_are_refused(tmp_path, monkeypatch):
    for bad in ({"number": "7", "head_sha": HEAD}, {"number": 7, "head_sha": "not-a-sha"},
                {"number": 7, "head_sha": HEAD, "action": "closed"}):
        _, req, _ = setup(tmp_path, monkeypatch, request=bad)
        assert cli.main(["action", "--fork-request", str(req)]) == 1
        assert not FakeGitHub.posted
    _, req, _ = setup(tmp_path, monkeypatch, run_event="push")
    assert cli.main(["action", "--fork-request", str(req)]) == 0
    assert not FakeGitHub.posted


def test_paths_outside_the_workspace_are_never_written(tmp_path, monkeypatch):
    workspace, req, _ = setup(tmp_path, monkeypatch)
    FakeGitHub.diff = ("--- a/../evil.py\n+++ b/../evil.py\n@@ -0,0 +1,1 @@\n+x = 1\n"
                       "--- a//abs.py\n+++ b//tmp/abs.py\n@@ -0,0 +1,1 @@\n+x = 1\n" + DIFF)
    assert cli.main(["action", "--fork-request", str(req)]) == 0
    assert not (tmp_path / "evil.py").exists()
    assert (workspace / "pkg" / "m.py").read_text(encoding="utf-8") == NEW_M


def test_pylint_ignores_configuration_from_the_reviewed_code(tmp_path, monkeypatch):
    (tmp_path / "m.py").write_text("x = 1\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(static.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(static, "_run_json", lambda cmd, root, timeout: seen.append(cmd) or [])
    static.run_pylint(["m.py"], tmp_path)
    assert any(part.startswith("--rcfile=") for part in seen[0])
