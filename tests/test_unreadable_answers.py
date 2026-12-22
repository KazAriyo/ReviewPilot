import json

from reviewpilot.config import Config
from reviewpilot.github_client import format_summary
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import MockProvider
from reviewpilot.results import make_record
from reviewpilot.validate import parse_findings

from .conftest import SIMPLE_DIFF, findings_json


def issue(**fields):
    return {"file": "app/calc.py", "line_start": 5, "line_end": 5, "category": "logic", "severity": "high",
            "title": "Division by zero", "message": "b may be 0", "confidence": 0.9, **fields}


def review(answer):
    cfg = Config()
    cfg.features.semgrep = cfg.features.context = False
    return Reviewer(cfg, MockProvider(lambda s, u: answer)).review_diff(SIMPLE_DIFF)


def test_code_block_inside_an_answer_does_not_hide_the_findings():
    text = findings_json(issue(suggestion="Check first:\n```python\nif b == 0:\n    return None\n```"))
    kept, dropped = parse_findings(text, "app/calc.py", {5})
    assert [f.title for f in kept] == ["Division by zero"] and not dropped


def test_answer_cut_off_by_the_token_limit_keeps_its_complete_findings():
    text = findings_json(issue(), issue(title="Second"), issue(title="Third"))
    kept, dropped = parse_findings(text[:-40], "app/calc.py", {5})
    assert [f.title for f in kept] == ["Division by zero", "Second"]
    assert dropped[-1]["reason"] == "truncated_output"


def test_example_json_before_the_answer_is_not_taken_for_the_answer():
    text = 'The config {"debug": true} is fine.\n' + findings_json(issue())
    assert len(parse_findings(text, "app/calc.py", {5})[0]) == 1


def test_unreadable_answer_is_reported_and_never_called_clean():
    result = review("I am sorry, I cannot help with that.")
    assert not result.findings and result.unread == ["app/calc.py", "app/new.py"]
    summary = format_summary(result)
    assert "No issues found" not in summary and "could not be read" in summary
    assert make_record(result)["unread"] == 2


def test_cut_off_answer_is_reported_with_the_findings_it_did_give():
    result = review(findings_json(issue(), issue(title="Second"))[:-40])
    assert [f.title for f in result.findings] == ["Division by zero"]
    assert result.unread and "could not be read" in format_summary(result)


def test_empty_answer_is_clean():
    result = review(json.dumps({"findings": []}))
    assert not result.unread and "No issues found" in format_summary(result)
    assert "unread" not in make_record(result)
