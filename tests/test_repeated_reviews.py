import json
import threading

import pytest

from reviewpilot.config import CONDITIONS, Config, parse_config
from reviewpilot.github_client import format_comment, split_tiers
from reviewpilot.models import Finding, Severity
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import AccountError, MockProvider, ProviderError

DIFF = """--- a/shop.py
+++ b/shop.py
@@ -0,0 +1,6 @@
+def total(items):
+    return sum(items) / len(items)
+
+
+def first(items):
+    return items[0]
"""


def answer(*lines, title="Division by zero", confidence=0.8):
    return json.dumps({"findings": [{"file": "shop.py", "line_start": n, "line_end": n, "category": "logic",
                                     "severity": "high", "title": f"{title} on line {n}",
                                     "message": "Fails when empty.",
                                     "confidence": confidence} for n in lines]})


class Scripted(MockProvider):
    def __init__(self, *answers):
        super().__init__(name="scripted")
        self.answers, self.lock = list(answers), threading.Lock()

    def complete(self, system, user):
        with self.lock:
            text = self.answers.pop(0)
        if isinstance(text, Exception):
            raise text
        self.responder = lambda s, u: text
        return MockProvider(lambda s, u: text).complete(system, user)


def review(provider, repeat=3, **options):
    cfg = Config()
    cfg.features.repeat = repeat
    return Reviewer(cfg, provider, **options).review_diff(DIFF)


def test_repeated_reviews_are_merged_and_count_how_many_agreed():
    result = review(Scripted(answer(2), answer(2, 6), answer(2)))
    assert [(f.line_start, f.votes) for f in result.findings] == [(2, 3), (6, 1)]
    assert result.usage.calls == 3 and result.units_reviewed == 1


def test_one_failed_repeat_is_left_out_of_the_count():
    result = review(Scripted(answer(2), ProviderError("overloaded"), answer(2)))
    assert [(f.votes, f.reviews) for f in result.findings] == [(2, 2)] and not result.errors
    assert any(d["reason"] == "repeat_failed" for d in result.dropped)


def test_an_evaluation_never_accepts_a_missing_repeat():
    with pytest.raises(ProviderError):
        review(Scripted(answer(2), ProviderError("overloaded"), answer(2)), strict=True)


def test_an_account_problem_stops_the_review():
    with pytest.raises(AccountError):
        review(Scripted(answer(2), AccountError("no credit"), answer(2)))


def test_all_repeats_failing_is_an_error():
    result = review(Scripted(*[ProviderError("down")] * 3))
    assert result.errors and not result.units_reviewed
    with pytest.raises(ProviderError):
        review(Scripted(*[ProviderError("down")] * 3), strict=True)


def test_a_single_review_is_unchanged():
    result = review(Scripted(answer(2)), repeat=1)
    assert [f.votes for f in result.findings] == [None] and result.usage.calls == 1
    assert "reviews agreed" not in format_comment(result.findings[0])


def test_the_comment_says_how_many_reviews_agreed():
    finding = review(Scripted(answer(2), answer(6), answer(2))).findings[0]
    assert "2 of 3 reviews agreed" in format_comment(finding)


def test_an_unread_part_is_reported_only_when_no_repeat_could_be_read():
    assert review(Scripted("not json", answer(2), "{}x")).unread == []
    assert review(Scripted("not json", "no", "nope")).unread == ["shop.py"]


def test_the_setting_and_the_condition():
    assert parse_config("features: {repeat: 3}").features.repeat == 3
    assert CONDITIONS["C9"].repeat == 3 and CONDITIONS["C3"].repeat == 1
    with pytest.raises(ValueError):
        parse_config("features: {repeat: 9}")


def test_a_comment_goes_on_the_code_only_when_two_views_agree():
    def found(votes, confidence, reviews=3):
        text = json.loads(answer(2, confidence=confidence))["findings"][0]
        return Finding(**text, votes=votes, reviews=reviews)
    agreed, doubted, alone, weak = found(2, 0.5), found(3, 0.45), found(1, 0.9), found(None, 0.7, None)
    inline, notes = split_tiers([agreed, doubted, alone, weak], Severity.MEDIUM, 0.6)
    assert inline == [agreed, weak] and notes == [doubted, alone]
    assert split_tiers([found(1, 0.7, 1)], Severity.MEDIUM, 0.6)[0]
