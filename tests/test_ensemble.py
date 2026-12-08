import itertools
import json
import threading

import pytest

from reviewpilot.config import Config
from reviewpilot.ensemble import merge_samples, similarity, terms
from reviewpilot.github_client import split_tiers
from reviewpilot.models import Category, Finding, Severity
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import AccountError, MockProvider, ProviderError

DIFF = """diff --git a/app/calc.py b/app/calc.py
--- a/app/calc.py
+++ b/app/calc.py
@@ -1,2 +1,6 @@
 def add(a, b):
     return a + b
+
+def div(a, b):
+    total = a / b
+    return total
"""


def finding(line=4, title="Division by zero when b is 0", message="div divides a by b without checking b",
            confidence=0.8, severity=Severity.HIGH, category=Category.LOGIC):
    return Finding(file="app/calc.py", line_start=line, line_end=line, category=category, severity=severity,
                   title=title, message=message, confidence=confidence)


def item(line=4, title="Division by zero when b is 0", confidence=0.8, severity="high", message=None):
    return {"file": "app/calc.py", "line_start": line, "line_end": line, "category": "logic", "severity": severity,
            "title": title, "message": message or "div divides a by b without checking b", "confidence": confidence}


def test_agreeing_samples_merge_into_one_comment_with_votes_and_support():
    merged = merge_samples([[finding(confidence=0.9)], [finding(confidence=0.6)], []])
    assert len(merged) == 1
    a = merged[0]
    assert a.votes == 2 and a.samples == 3 and a.majority
    assert a.support == pytest.approx(0.5) and a.finding.confidence == 0.9


def test_different_issues_on_the_same_line_stay_apart():
    other = finding(title="Result is shadowed by the total variable name", message="naming of total hides intent",
                    category=Category.QUALITY, severity=Severity.LOW, confidence=0.95)
    merged = merge_samples([[finding()], [other], [finding()]])
    assert len(merged) == 2
    assert merged[0].finding.title.startswith("Division") and merged[0].votes == 2
    assert merged[1].votes == 1


def test_comments_on_distant_lines_never_merge():
    assert len(merge_samples([[finding(line=4)], [finding(line=5)]], tolerance=0)) == 2
    assert len(merge_samples([[finding(line=4)], [finding(line=5)]], tolerance=3)) == 1


def test_one_sample_bridges_two_groups():
    left, right = finding(line=4), finding(line=8)
    bridge = finding(line=4)
    bridge = bridge.model_copy(update={"line_end": 8})
    merged = merge_samples([[left, right], [bridge]], tolerance=0)
    assert len(merged) == 1 and merged[0].votes == 2


def test_term_similarity_ignores_short_and_common_words():
    words = terms(finding(title="The a of x", message="it is on"))
    assert words == frozenset()
    assert similarity(frozenset(), frozenset()) == 0.0
    assert similarity(terms(finding()), terms(finding())) == 1.0


def test_inline_tier_uses_support_when_present():
    lone = finding(confidence=0.9).model_copy(update={"votes": 1, "support": 0.3})
    shared = finding(confidence=0.7).model_copy(update={"votes": 3, "support": 0.7})
    single = finding(confidence=0.7)
    inline, notes = split_tiers([lone, shared, single], Severity.MEDIUM, 0.6, 0.5)
    assert inline == [shared, single] and notes == [lone]


def sampler(outputs):
    lock, counter = threading.Lock(), itertools.count()

    def respond(_system, _user):
        with lock:
            n = next(counter)
        out = outputs[n % len(outputs)]
        if isinstance(out, Exception):
            raise out
        return json.dumps({"findings": out})
    return respond


def test_reviewer_merges_samples_and_counts_every_call():
    outputs = [[item(confidence=0.9)], [item(confidence=0.7)], [item(line=5, title="Unused total variable",
                                                                    message="total is assigned then returned",
                                                                    confidence=0.4, severity="low")]]
    cfg = Config(samples=3)
    cfg.features.semgrep = False
    result = Reviewer(cfg, MockProvider(sampler(outputs))).review_diff(DIFF)
    assert result.usage.calls == 3
    by_line = {f.line_start: f for f in result.findings}
    assert by_line[4].votes == 2 and by_line[4].support == pytest.approx(0.533, abs=1e-3)
    assert by_line[5].votes == 1 and by_line[5].support == pytest.approx(0.133, abs=1e-3)


def test_single_sample_reviews_are_unchanged():
    cfg = Config()
    cfg.features.semgrep = False
    result = Reviewer(cfg, MockProvider(sampler([[item(), item(confidence=0.5)]]))).review_diff(DIFF)
    assert len(result.findings) == 1 and result.findings[0].votes is None and result.usage.calls == 1


def test_failed_samples_are_skipped_and_all_failing_is_an_error():
    cfg = Config(samples=3)
    cfg.features.semgrep = False
    partial = [[item()], ProviderError("timeout"), [item()]]
    result = Reviewer(cfg, MockProvider(sampler(partial))).review_diff(DIFF)
    assert result.findings[0].votes == 2 and result.findings[0].support == pytest.approx(0.8)
    with pytest.raises(ProviderError):
        Reviewer(cfg, MockProvider(sampler([ProviderError("down")]))).review_diff(DIFF)
    with pytest.raises(AccountError):
        Reviewer(cfg, MockProvider(sampler([[item()], AccountError("credit balance")]))).review_diff(DIFF)


def test_samples_are_bounded():
    with pytest.raises(ValueError):
        Config(samples=0)
    with pytest.raises(ValueError):
        Config(samples=6)
