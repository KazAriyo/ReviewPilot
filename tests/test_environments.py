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
