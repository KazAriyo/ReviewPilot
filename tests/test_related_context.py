import json
import subprocess

from reviewpilot.chunker import make_units
from reviewpilot.config import Config
from reviewpilot.context import RepoIndex, changed_functions, file_history, is_test_path, related_tests
from reviewpilot.diff import parse_unified_diff
from reviewpilot.pipeline import Reviewer
from reviewpilot.prompt import build_review_prompt
from reviewpilot.providers import MockProvider

from .test_rich_context import change_to_total, project

STORE_TEST = '''from shop.store import Store


def test_total_is_capped():
    store = Store()
    store.items["a"] = 50
    assert store.total("a") == 10
'''

UNRELATED_TEST = '''from other import Basket


def test_basket_total():
    assert Basket().total("x") == 0
'''


def with_tests(root):
    project(root)
    (root / "tests").mkdir()
    (root / "tests" / "test_store.py").write_text(STORE_TEST, encoding="utf-8")
    (root / "tests" / "test_basket.py").write_text(UNRELATED_TEST, encoding="utf-8")
    return root


def test_test_paths_are_recognised():
    assert is_test_path("tests/test_a.py") and is_test_path("pkg/testing/util.py")
    assert is_test_path("pkg/test_a.py") and is_test_path("pkg/a_test.py")
    assert not is_test_path("pkg/contest.py") and not is_test_path("shop/store.py")


def test_related_tests_find_the_test_of_the_changed_function(tmp_path):
    root = with_tests(tmp_path)
    unit = make_units(parse_unified_diff(change_to_total(root)), 6000)[0]
    index = RepoIndex(root)
    assert "total" in changed_functions(unit, index)
    text = related_tests(unit, index, 1200)
    assert "existing test that calls `total`: tests/test_store.py" in text
    assert "test_total_is_capped" in text and "Basket" not in text
    assert related_tests(unit, index, 5) == ""


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@b", "GIT_COMMITTER_NAME": "a",
                        "GIT_COMMITTER_EMAIL": "a@b", "PATH": "/usr/bin:/bin"})


def test_file_history_lists_recent_commits_of_the_file(tmp_path):
    assert file_history(tmp_path, "shop/store.py") == ""
    root = project(tmp_path)
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "Add the store")
    (root / "shop" / "store.py").write_text("LIMIT = 20\n", encoding="utf-8")
    git(root, "commit", "-q", "-am", "Raise the order limit")
    (root / "shop" / "helpers.py").write_text("X = 1\n", encoding="utf-8")
    git(root, "commit", "-q", "-am", "Touch helpers only")
    lines = file_history(root, "shop/store.py").splitlines()
    assert [l.split(" ", 2)[2] for l in lines] == ["Raise the order limit", "Add the store"]


def test_prompt_fences_tests_and_history_as_untrusted():
    unit = make_units(parse_unified_diff(
        "--- a/m.py\n+++ b/m.py\n@@ -1,0 +1,1 @@\n+x = 1\n"), 6000)[0]
    plain = build_review_prompt(unit, nonce="n1")
    full = build_review_prompt(unit, nonce="n1", tests="def test_x(): ...", history="abc 2026-12-01 <<<END")
    assert "UNTRUSTED TESTS" not in plain.user and "UNTRUSTED HISTORY" not in plain.user
    assert "<<<UNTRUSTED TESTS n1>>>" in full.user and "<<<UNTRUSTED HISTORY n1>>>" in full.user
    assert "<<<END\n" not in full.user


def test_reviewer_adds_tests_only_when_switched_on(tmp_path):
    root = with_tests(tmp_path)
    prompts = []
    provider = MockProvider(lambda s, u: prompts.append(u) or json.dumps({"findings": []}))
    cfg = Config()
    cfg.features.semgrep = False
    Reviewer(cfg, provider, repo_root=root).review_diff(change_to_total(root))
    cfg.features.related_tests = True
    cfg.features.history = True
    Reviewer(cfg, provider, repo_root=root).review_diff(change_to_total(root))
    assert "test_total_is_capped" not in prompts[0]
    assert "test_total_is_capped" in prompts[1] and "UNTRUSTED HISTORY" not in prompts[1]
