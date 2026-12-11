import json

from reviewpilot import cli
from reviewpilot.chunker import make_units
from reviewpilot.converse import WITHDRAWN
from reviewpilot.diff import parse_unified_diff
from reviewpilot.feedback import Rejected, feedback_text, rejections, similar
from reviewpilot.github_client import format_comment, format_summary
from reviewpilot.models import Category, Finding, ReviewResult
from reviewpilot.prompt import build_review_prompt
from reviewpilot.providers import MockProvider

OWN = {"type": "Bot", "login": "github-actions[bot]"}


def finding(title="Mutable default argument", message="The list default is shared between calls.",
            category="quality", path="shop/a.py"):
    return Finding(file=path, line_start=2, line_end=2, category=category, severity="medium", title=title,
                   message=message, confidence=0.8)


def bot(cid, body, path="shop/a.py", reply_to=None, down=0, up=0):
    return {"id": cid, "body": body, "path": path, "in_reply_to_id": reply_to, "user": OWN,
            "reactions": {"-1": down, "+1": up}}


def test_rejections_come_from_down_votes_and_withdrawn_comments():
    comments = [bot(1, format_comment(finding()), down=2, up=1),
                bot(2, format_comment(finding("SQL built from input", "User input reaches the query.", "security")),
                    path="shop/db.py"),
                bot(3, f"You are right.\n\n{WITHDRAWN}", reply_to=2),
                bot(4, format_comment(finding("Off by one", "The loop skips the last item.", "logic")), down=1, up=1),
                {**bot(5, format_comment(finding())), "user": {"type": "User"}, "reactions": {"-1": 9}},
                bot(6, "### ReviewPilot review", down=3)]
    found = rejections(comments, lambda c: True)
    assert [(r.title, r.category, r.reason) for r in found] == [
        ("Mutable default argument", Category.QUALITY, "voted down by the team"),
        ("SQL built from input", Category.SECURITY, "withdrawn after a reply")]
    assert [r.title for r in rejections(comments, lambda c: False)] == ["SQL built from input"]
    assert [r.title for r in rejections(comments)] == ["SQL built from input"]
    assert found[0].message == "The list default is shared between calls."


def test_similarity_needs_the_same_category_and_shared_words():
    rejected = rejections([bot(1, format_comment(finding()), down=1)], lambda c: True)
    assert similar(finding("Mutable default list argument"), rejected) == rejected[0]
    assert similar(finding("Mutable default list argument", path="other/a.py"), rejected) is None
    assert similar(finding(category="logic"), rejected) is None
    assert similar(finding("Unclosed file", "The file handle is never closed."), rejected) is None


def test_feedback_reaches_the_prompt_fenced_and_ranked_by_file():
    rejected = [Rejected("shop/b.py", Category.LOGIC, "Other file", "m", "voted down"),
                Rejected("shop/a.py", Category.QUALITY, "Same file", "m", "voted down")]
    text = feedback_text(rejected, "shop/a.py")
    assert text.splitlines()[0].startswith("- shop/a.py · quality · Same file")
    unit = make_units(parse_unified_diff("--- a/shop/a.py\n+++ b/shop/a.py\n@@ -1,0 +1,1 @@\n+x = 1\n"), 6000)[0]
    assert "<<<UNTRUSTED FEEDBACK n>>>" in build_review_prompt(unit, nonce="n", feedback=text).user
    assert "FEEDBACK" not in build_review_prompt(unit, nonce="n").user


def test_summary_explains_demoted_findings():
    assert "1 finding(s) resemble comments the team rejected before" in format_summary(ReviewResult(), demoted=1)


DIFF = "--- a/shop/a.py\n+++ b/shop/a.py\n@@ -1,0 +1,2 @@\n+def add(item, items=[]):\n+    items.append(item)\n"


class FakeGitHub:
    posted: list = []

    def __init__(self, *_):
        pass

    def get_diff(self, *_):
        return DIFF

    def file_at(self, *_):
        return "features:\n  semgrep: false\n  context: false\n"

    def repo_review_comments(self, *_):
        return [bot(1, format_comment(finding()), down=2)]

    def team_voted_down(self, *_):
        return True

    def posted_findings(self, *_):
        return []

    def post_review(self, repo, number, sha, body, findings):
        FakeGitHub.posted.append((repo, number, sha, body, findings))


def test_similar_findings_move_to_the_summary(monkeypatch, github_event):
    event = {"action": "opened", "repository": {"full_name": "me/repo"}, "pull_request": {
        "number": 2, "title": "t", "body": "", "draft": False,
        "head": {"sha": "abc1234", "repo": {"full_name": "me/repo"}},
        "base": {"sha": "b", "repo": {"full_name": "me/repo"}}}}
    github_event(event)
    prompts = []
    reply = json.dumps({"findings": [
        {"file": "shop/a.py", "line_start": 1, "line_end": 1, "category": "quality", "severity": "medium",
         "title": "Mutable default argument", "message": "The list default is shared between calls.",
         "confidence": 0.9},
        {"file": "shop/a.py", "line_start": 2, "line_end": 2, "category": "logic", "severity": "high",
         "title": "Appends to the caller's list", "message": "The caller's list is changed.", "confidence": 0.9}]})
    monkeypatch.setattr(cli, "GitHubClient", FakeGitHub)
    monkeypatch.setattr(cli, "make_provider", lambda cfg: MockProvider(lambda s, u: prompts.append(u) or reply))
    assert cli.main(["action"]) == 0
    *_, body, inline = FakeGitHub.posted[-1]
    assert [f.title for f in inline] == ["Appends to the caller's list"]
    assert "resemble comments the team rejected before" in body and "Mutable default argument" in body
    assert "UNTRUSTED FEEDBACK" in prompts[0]
