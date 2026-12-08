import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("validate_env", ROOT / "benchmark" / "validate_env.py")
validate_env = importlib.util.module_from_spec(SPEC)
sys.modules["validate_env"] = validate_env
SPEC.loader.exec_module(validate_env)

DJANGO = """Creating test database for alias 'default'...
test_lookup (expressions.tests.BasicExpressionsTests.test_lookup) ... ok
test_slicing (expressions.tests.BasicExpressionsTests.test_slicing)
Slices keep the output field. ... FAIL
test_gis (expressions.tests.BasicExpressionsTests.test_gis) ... skipped 'needs GDAL'
test_known (expressions.tests.BasicExpressionsTests.test_known) ... expected failure
test_crash (expressions.tests.OtherTests.test_crash) ... ERROR

======================================================================
FAIL: test_slicing (expressions.tests.BasicExpressionsTests.test_slicing)
"""

OLD_STYLE = "test_cookie (tornado.test.web_test.CookieTest) ... ok\n"


def test_unittest_outcomes_read_verbose_runner_output():
    outcomes = validate_env.unittest_outcomes(DJANGO)
    assert outcomes == {
        "expressions.tests.BasicExpressionsTests.test_lookup": "passed",
        "expressions.tests.BasicExpressionsTests.test_slicing": "failed",
        "expressions.tests.BasicExpressionsTests.test_gis": "skipped",
        "expressions.tests.BasicExpressionsTests.test_known": "passed",
        "expressions.tests.OtherTests.test_crash": "failed",
    }
    assert validate_env.unittest_outcomes(OLD_STYLE) == {"tornado.test.web_test.CookieTest::test_cookie": "passed"}


def test_case_recipes_extend_project_recipes():
    recipes = {"o/p": {"extra": ["a"], "env": {"X": "1"}, "python": "3.11"},
               "rec-p-1": {"extra": ["b"], "env": {"Y": "2"}, "exclude": "no"}}
    merged = validate_env.recipe_for(recipes, "o/p", "rec-p-1")
    assert merged["extra"] == ["a", "b"]
    assert merged["env"] == {"X": "1", "Y": "2"}
    assert merged["python"] == "3.11" and merged["exclude"] == "no"
    assert validate_env.recipe_for(recipes, "o/q", "rec-q-1") == {"extra": [], "env": {}}


def test_labels_and_import_path(tmp_path):
    assert validate_env.labels(["tests/expressions/tests.py", "other.py"], "tests/") == ["expressions/tests.py",
                                                                                       "other.py"]
    (tmp_path / "src").mkdir()
    path = validate_env.import_path(tmp_path, {"A": "b"})
    assert path["A"] == "b"
    assert path["PYTHONPATH"].split(":") == [str(tmp_path), str(tmp_path / "src")]


def test_excluded_cases_are_recorded_without_building(tmp_path):
    case = tmp_path / "rec-z-1"
    case.mkdir()
    (case / "case.yaml").write_text("id: rec-z-1\nsource: o/z#5, fix abc123\n", encoding="utf-8")
    recipes = {"o/z": {"exclude": "needs a database server"}}
    result = validate_env.validate(case, tmp_path / "repos", tmp_path / "work", recipes)
    assert result == {"case": "rec-z-1", "repo": "o/z", "status": "excluded", "reason": "needs a database server"}
    prepared = validate_env.prepare_real(case, tmp_path / "repos", tmp_path / "work", recipes)
    assert not prepared["ok"] and "needs a database server" in prepared["log"]


def test_bugsinpy_commands_become_pytest_and_unittest_ids():
    meta = {"run": ["python3 -m pytest tqdm/tests/tests_contrib.py::test_enumerate",
                    "pytest -q -s tests/test_a.py::test_b",
                    "tox tests/test_generate_context.py::test_decodes",
                    "py.test spacy/tests/test_errors.py::test_add_codes",
                    "python -m unittest -q tests.test_black.BlackTestCase.test_beginning_backslash"]}
    pytest_ids, unittest_ids = validate_env.bugsinpy_tests(meta)
    assert pytest_ids == ["tqdm/tests/tests_contrib.py::test_enumerate", "tests/test_a.py::test_b",
                          "tests/test_generate_context.py::test_decodes", "spacy/tests/test_errors.py::test_add_codes"]
    assert unittest_ids == ["tests.test_black.BlackTestCase.test_beginning_backslash"]
    assert validate_env.BIP.match("BugsInPy tqdm bug 1 (tqdm/tqdm 8cc777fe84)")["bug"] == "1"


def test_driver_maps_data_files_to_the_projects_runner():
    pylint = {"driver": {"data": "tests/functional/", "runner": "tests/test_functional.py::test_functional",
                         "param": True}}
    assert validate_env.driven(pylint, ["tests/functional/u/use/use_maxsplit_arg.py", "tests/test_self.py"]) == [
        "tests/test_self.py", "tests/test_functional.py::test_functional[use_maxsplit_arg]"]
    loguru = {"driver": {"data": "tests/exceptions/source/", "runner": "tests/test_exceptions_formatting.py"}}
    assert validate_env.driven(loguru, ["tests/exceptions/source/modern/a.py", "tests/exceptions/source/b.py"]) == [
        "tests/test_exceptions_formatting.py", "-k", "a or b"]
    assert validate_env.driven({}, ["t.py"]) == ["t.py"]
    assert validate_env.driven(loguru, ["tests/test_other.py"]) == ["tests/test_other.py"]


def test_checkout_overlays_each_case_on_its_project(tmp_path, monkeypatch):
    made = []

    def fake_worktree(clone, tree, sha):
        (tree / "pkg").mkdir(parents=True)
        (tree / "pkg" / "other.py").write_text("x = 1\n", encoding="utf-8")
        made.append((clone.name, sha))

    monkeypatch.setattr(validate_env, "ensure_clone", lambda name, repos, full=False: tmp_path / name.split("/")[1])
    monkeypatch.setattr(validate_env, "worktree", fake_worktree)
    monkeypatch.setattr(validate_env, "resolve", lambda clone, fix: (fix, "parent123"))
    monkeypatch.setattr(validate_env, "git", lambda clone, *a: "abc1234")
    for cid, source in (("new-a-1", "o/a#1, fix 1234567890 committed 2026-08-01, buggy parent 99"),
                        ("s-x", "Seeded into o/b@abc1234; context in pkg/b.py"),
                        ("ex-1", "")):
        case = tmp_path / "cases" / cid
        (case / "repo" / "pkg").mkdir(parents=True)
        (case / "repo" / "pkg" / "b.py").write_text("y = 2\n", encoding="utf-8")
        (case / "case.yaml").write_text(f"id: {cid}\nsource: '{source}'\n", encoding="utf-8")
    work = tmp_path / "work"
    real = validate_env.checkout(tmp_path / "cases" / "new-a-1", tmp_path, work, {})
    seeded = validate_env.checkout(tmp_path / "cases" / "s-x", tmp_path, work, {})
    assert real[1] == work / "review-trees" / "new-a-1" and (real[1] / "pkg" / "other.py").exists()
    assert (seeded[1] / "pkg" / "b.py").read_text(encoding="utf-8") == "y = 2\n"
    assert made == [("a", "parent123"), ("b", "abc1234")]
    assert validate_env.checkout(tmp_path / "cases" / "ex-1", tmp_path, work, {}) == ("ex-1", None)
