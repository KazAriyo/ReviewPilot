import json
import subprocess

import httpx
import pytest
import yaml

from reviewpilot import cli
from reviewpilot import results as store
from reviewpilot.config import Config, ModelConfig, parse_config
from reviewpilot.context import RepoIndex, build_context
from reviewpilot.chunker import make_units
from reviewpilot.diff import parse_unified_diff
from reviewpilot.eval.benchmark import Case, Defect, make_diff
from reviewpilot.eval.judge import run_judge
from reviewpilot.eval.runner import run_llm_condition, summarise, summary_markdown
from reviewpilot.github_client import (GitHubClient, GitHubError, already_posted, format_comment, format_summary)
from reviewpilot.models import Finding, ReviewResult
from reviewpilot.pipeline import Reviewer
from reviewpilot.providers import (AccountError, AnthropicProvider, FallbackProvider, MockProvider,
                                   ProviderError)
from reviewpilot.static import run_semgrep
from reviewpilot.validate import parse_findings, sanitize_text

from .conftest import ROOT, findings_json

OWN = {"type": "Bot", "login": "github-actions[bot]"}
DIFF = "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1,5 @@\n+a = 1\n+b = 2\n+c = 3\n+d = 4\n+e = 5\n"
PLAIN = {"semgrep": False, "context": False}


def item(**fields):
    return {"file": "a.py", "line_start": 2, "line_end": 2, "category": "logic", "severity": "high", "title": "Wrong",
            "message": "m", "confidence": 0.9, **fields}


def config(**fields):
    return Config.model_validate({"features": PLAIN, **fields})


def answering(*items):
    return MockProvider(lambda s, u: findings_json(*items))


def failing(error):
    def respond(*_):
        raise error
    return MockProvider(respond)


def github(handler):
    return GitHubClient("tok", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_form_feeds_cannot_hide_code_or_shift_lines():
    hidden = ("--- a/a.py\n+++ b/a.py\n@@ -0,0 +1,3 @@\n+x = 1  # \x0c\x0c\x0c\n"
              "+# diff --git a/z b/z\n+os.system(cmd)\n")
    lines = parse_unified_diff(hidden)[0].hunks[0].lines
    assert [(l.new_lineno, l.text) for l in lines][-1] == (3, "os.system(cmd)")
    crlf = parse_unified_diff(DIFF.replace("\n", "\r\n"))
    assert crlf[0].path == "a.py" and crlf[0].commentable_lines == {1, 2, 3, 4, 5}


def test_quoted_file_names_are_reviewed():
    diff = DIFF.replace("b/a.py", '"b/caf\\303\\251 \\"x\\".py"')
    assert parse_unified_diff(diff)[0].path == 'café "x".py'


@pytest.mark.parametrize("text", [
    "See [the fix][1]\n\n[1]: https&#58;&#47;&#47;evil.example/x",
    "[the [fix]](https:/\\/evil.example/x)",
    "[a](https://evil.example/x)",
])
def test_links_cannot_be_rebuilt(text):
    clean = sanitize_text(text)
    assert "](" not in clean and "]:" not in clean and "https://" not in clean and "&#58;" not in clean


def test_mentions_and_split_keys_are_neutralised():
    assert "@octocat" not in sanitize_text("ping _@octocat_ and (@octocat)")
    assert "me@example.com" in sanitize_text("write to me@example.com")
    assert "AAAA" not in sanitize_text("sk-ant-api03-<!-- -->AAAAAAAAAAAAAAAAAAAA")


def test_the_weakness_id_is_only_ever_a_weakness_id():
    kept, _ = parse_findings(findings_json(item(cwe="[Apply fix](https://evil.example) @org/team"), item(cwe=89),
                                           item(cwe=["CWE-22"]), item(cwe="cwe-79: XSS")), "a.py", {2})
    assert [f.cwe for f in kept] == [None, "CWE-89", "CWE-22", "CWE-79"]


def test_small_format_faults_do_not_lose_a_finding():
    kept, dropped = parse_findings(findings_json(item(message="m" * 5000, suggestion="s" * 5000), item(title="t" * 400),
                                                 item(file=None)), "a.py", {2})
    assert len(kept) == 3 and not dropped


def test_impossible_line_numbers_are_harmless():
    text = findings_json(item(line_end=300_000_000)).replace("300000000", "1e999")
    assert len(parse_findings(findings_json(item(line_end=300_000_000)), "a.py", {2, 3})[0]) == 1
    assert len(parse_findings(text, "a.py", {2, 3})[0]) <= 1


def test_a_refusal_that_mentions_a_list_is_not_a_clean_review():
    assert parse_findings("I can't review this. It calls run([]) twice.", "a.py", {2})[1][0]["reason"] \
        == "unparseable_output"
    assert parse_findings("```json\n[]\n```", "a.py", {2}) == ([], [])


def test_shipped_defaults_match_the_evaluated_settings():
    evaluated = yaml.safe_load((ROOT / ".reviewpilot.yml").read_text(encoding="utf-8"))
    example = yaml.safe_load((ROOT / "examples" / "reviewpilot.yml").read_text(encoding="utf-8"))
    assert Config().model.max_output_tokens == evaluated["model"]["max_output_tokens"]
    assert example["model"]["max_output_tokens"] == evaluated["model"]["max_output_tokens"]


def test_a_failed_escalation_is_reported_and_the_review_kept():
    cfg = config()
    for error in (ProviderError("down"), AccountError("credit balance")):
        result = Reviewer(cfg, answering(item(confidence=0.4)), escalation=failing(error)).review_diff(DIFF)
        assert [f.title for f in result.findings] == ["Wrong"] and result.units_not_escalated == 1
        assert "stronger model" in format_summary(result) and store.make_record(result)["units_not_escalated"] == 1


def case_folder(tmp_path, name="c1"):
    folder = tmp_path / name
    (folder / "repo").mkdir(parents=True)
    (folder / "repo" / "a.py").write_text("a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n", encoding="utf-8")
    (folder / "change.diff").write_text(DIFF, encoding="utf-8")
    (folder / "fix.diff").write_text(DIFF, encoding="utf-8")
    return Case(id=name, set="D5", path=folder, defects=[Defect(
        id="d", file="a.py", line_start=2, line_end=2, category="logic", any_category=True, confirm=True)])


def test_an_evaluation_never_scores_a_failed_escalation_as_escalated(tmp_path, monkeypatch):
    monkeypatch.setattr("reviewpilot.pipeline.make_provider", lambda cfg: failing(ProviderError("down")))
    out = tmp_path / "r.jsonl"
    run_llm_condition([case_folder(tmp_path)], config(), answering(item(confidence=0.4)), "C3e", 1, out,
                      progress=lambda m: None)
    assert "down" in next(store.read(out))["error"]


def test_a_repeated_run_continues_instead_of_counting_twice(tmp_path):
    out, cases = tmp_path / "r.jsonl", [case_folder(tmp_path, "c1"), case_folder(tmp_path, "c2")]
    run_llm_condition(cases[:1], config(), answering(item()), "C1", 1, out, progress=lambda m: None)
    run_llm_condition(cases, config(), answering(item()), "C1", 1, out, progress=lambda m: None)
    assert [r["case_id"] for r in store.read(out)] == ["c1", "c2"]


def test_failed_reviews_are_counted_apart_from_the_scores(tmp_path):
    out, cases = tmp_path / "r.jsonl", [case_folder(tmp_path, "c1"), case_folder(tmp_path, "c2")]
    run_llm_condition(cases[:1], config(), answering(item()), "C1", 1, out, progress=lambda m: None)
    run_llm_condition(cases[1:], config(), failing(ProviderError("down")), "C1", 1, out, progress=lambda m: None)
    summary = summarise(out, cases)
    entry = next(iter(summary["conditions"].values()))
    assert entry["errors"] == 1 and entry["D5"]["overall"]["recall"] == 1.0
    assert "Failed" in summary_markdown(summary)


def test_paid_verdicts_survive_a_judge_failure(tmp_path):
    out, verdicts = tmp_path / "r.jsonl", tmp_path / "adj.yaml"
    cases = [case_folder(tmp_path, "c1"), case_folder(tmp_path, "c2")]
    run_llm_condition(cases, config(), answering(item()), "C1", 1, out, progress=lambda m: None)
    calls = []

    def judge(*_):
        calls.append(1)
        if len(calls) == 2:
            raise ProviderError("HTTP 529")
        return json.dumps({"verdict": "correct", "reason": "r"})

    with pytest.raises(ProviderError):
        run_judge(out, cases, MockProvider(judge), verdicts, progress=lambda m: None)
    assert list(yaml.safe_load(verdicts.read_text())) == ["c1"]
    run_judge(out, cases, MockProvider(judge), verdicts, progress=lambda m: None)
    assert len(calls) == 3 and set(yaml.safe_load(verdicts.read_text())) == {"c1", "c2"}


def test_repeats_are_recognised_without_hiding_new_defects():
    old = Finding(**item(line_start=10, line_end=30, title="Coupon lookup may return None"))
    comments = [{"path": "a.py", "start_line": 10, "line": 30, "body": format_comment(old), "user": OWN},
                {"path": "b.py", "line": None, "original_line": 5, "body": format_comment(old), "user": OWN}]
    gh = github(lambda req: httpx.Response(200, json=comments if req.url.params["page"] == "1" else []))
    posted = gh.posted_findings("o/r", 1)

    def seen(**fields):
        return already_posted(Finding(**item(**fields)), posted)
    assert seen(line_start=10, line_end=20)
    assert seen(line_start=32, line_end=32, title="Lookup of the coupon can return None")
    assert not seen(line_start=32, line_end=32, title="Page number starts at zero")
    assert not seen(file="b.py", line_start=5, line_end=5)


def test_the_head_marker_survives_a_refused_comment_position():
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        return httpx.Response(422 if len(sent) == 1 else 200, json={})

    body = format_summary(ReviewResult(findings=[Finding(**item())]), head="c" * 40)
    github(handler).post_review("o/r", 1, "c" * 40, body, [Finding(**item(message="m" * 1900))] * 60)
    assert sent[1]["body"].endswith(f"<!-- reviewpilot:head={'c' * 40} -->") and "a.py:2" in sent[1]["body"]
    assert len(sent[1]["body"]) <= 65000


def test_github_failures_are_retried_or_explained_and_never_post_twice(monkeypatch):
    monkeypatch.setattr("reviewpilot.github_client.time.sleep", lambda s: None)
    seen = []

    def dropped(req):
        seen.append(req.method)
        if len(seen) < 3:
            raise httpx.ConnectError("reset", request=req)
        return httpx.Response(200, text="diff")

    assert github(dropped).get_diff("o/r", 1) == "diff"
    seen.clear()

    def unclear(req):
        seen.append(req.method)
        return httpx.Response(502)

    with pytest.raises(GitHubError):
        github(unclear).post_review("o/r", 1, "c", "b", [])
    assert len(seen) == 1
    with pytest.raises(GitHubError, match="too large"):
        github(lambda req: httpx.Response(406)).get_diff("o/r", 1)


@pytest.mark.parametrize("response", [httpx.Response(200, text="<html>"), httpx.Response(200, json=[]),
                                      httpx.Response(200, json={"content": None})])
def test_a_malformed_model_response_reaches_the_fallback(monkeypatch, response):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    main = AnthropicProvider(ModelConfig(), client=httpx.Client(transport=httpx.MockTransport(lambda r: response)))
    assert FallbackProvider(main, MockProvider(lambda s, u: "backup")).complete("s", "u").text in ("backup", "")


def test_no_wait_after_the_last_attempt(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    waits = []
    monkeypatch.setattr("reviewpilot.providers.time.sleep", waits.append)
    main = AnthropicProvider(ModelConfig(), client=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(500))))
    with pytest.raises(ProviderError):
        main.complete("s", "u")
    assert len(waits) == 3


def test_semgrep_problems_never_stop_a_review(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("a = 1\n", encoding="utf-8")

    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired("semgrep", 1)
    monkeypatch.setattr("reviewpilot.static.shutil.which", lambda name: name)
    monkeypatch.setattr("reviewpilot.static.subprocess.run", slow)
    assert not run_semgrep(["a.py"], tmp_path)
    long = {"results": [{"path": "a.py", "start": {"line": 1}, "end": {"line": 1}, "check_id": "x",
                         "extra": {"message": "m" * 5000}}]}
    monkeypatch.setattr("reviewpilot.static._run_json", lambda *a: long)
    assert len(run_semgrep(["a.py"], tmp_path)) == 1


def test_one_unreadable_file_does_not_stop_every_review(tmp_path):
    (tmp_path / "deep.py").write_text("x = a" + ".b" * 60_000 + "\n", encoding="utf-8")
    (tmp_path / "a.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    unit = make_units(parse_unified_diff("--- a/n.py\n+++ b/n.py\n@@ -0,0 +1,1 @@\n+helper()\n"), 6000)[0]
    assert "def helper" in build_context(unit, RepoIndex(tmp_path), 2500)


def test_suggestions_are_posted_only_when_switched_on():
    provider = answering(item(replacement="b = 3"))
    assert Reviewer(config(), provider).review_diff(DIFF).findings[0].replacement is None
    assert Reviewer(config(suggest_changes=True), provider).review_diff(DIFF).findings[0].replacement == "b = 3"


def test_findings_over_the_limit_are_recorded_and_mentioned():
    many = [item(line_start=i, line_end=i, title=f"t{i}") for i in range(1, 6)]
    result = Reviewer(config(max_comments=2), answering(*many, item(confidence=0.1))).review_diff(DIFF)
    assert len(result.findings) == 2 and result.over_limit == 3 and "3 more" in format_summary(result)


def test_nothing_reviewed_is_never_called_clean():
    assert "No issues found" not in format_summary(ReviewResult(skipped=["big.py"]))
    assert "No issues found" in format_summary(ReviewResult(units_reviewed=1, skipped=["big.py"]))
    assert "no files to review" in format_summary(ReviewResult())


def test_a_doubtful_finding_is_below_the_registered_threshold():
    strong = []
    escalation = MockProvider(lambda s, u: strong.append(1) or findings_json())
    cfg = config(inline_min_confidence=0.9)
    Reviewer(cfg, answering(item(confidence=0.7)), escalation=escalation).review_diff(DIFF)
    assert not strong
    Reviewer(cfg, answering(item(confidence=0.59)), escalation=escalation).review_diff(DIFF)
    assert strong


def test_configuration_mistakes_are_explained(tmp_path, capsys):
    diff = tmp_path / "c.diff"
    diff.write_text(DIFF, encoding="utf-8")
    assert cli.main(["review", "--diff", str(diff), "--provider", "demo", "--config", "missing.yml"]) == 2
    assert "missing.yml" in capsys.readouterr().err
    bad = tmp_path / "bad.yml"
    bad.write_text("modle: {}\n", encoding="utf-8")
    assert cli.main(["review", "--diff", str(diff), "--provider", "demo", "--config", str(bad)]) == 2
    assert "modle" in capsys.readouterr().err
    ignored = []
    parse_config("model: {reasoning_effort: high}\n", ignored)
    assert ignored == ["model.reasoning_effort (Anthropic models)"]


def test_diffs_show_a_missing_final_newline(tmp_path):
    for name, text in (("before", "x = 1\ny = 2"), ("after", "x = 1\ny = 3")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.py").write_text(text, encoding="utf-8")
    diff = make_diff(tmp_path / "before", tmp_path / "after")
    assert "-y = 2\n\\ No newline at end of file\n+y = 3\n\\ No newline at end of file\n" in diff


@pytest.mark.parametrize("path", ["examples/workflow/reviewpilot.yml", ".github/workflows/reviewpilot.yml"])
def test_the_checkout_matches_the_reviewed_commit(path):
    steps = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["jobs"]["review"]["steps"]
    assert steps[0]["with"]["ref"] == "${{ github.event.pull_request.head.sha }}"
    assert not any(step.get("uses") == "./" for step in steps)




def test_an_injection_report_never_hides_the_defect_beside_it():
    attack = item(line_start=2, line_end=4, category="security", title="Prompt injection attempt", confidence=0.95)
    defect = item(line_start=4, line_end=4, category="security", title="Shell command built from input", cwe="CWE-78")
    result = Reviewer(config(), answering(attack, defect)).review_diff(DIFF)
    assert [f.title for f in result.findings] == ["Prompt injection attempt", "Shell command built from input"]
    same = Reviewer(config(), answering(defect, {**defect, "title": "Command injection", "confidence": 0.8}))
    merged = same.review_diff(DIFF)
    assert len(merged.findings) == 1 and [d["reason"] for d in merged.dropped] == ["duplicate"]


def test_a_missing_key_stops_an_evaluation_at_once(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    out = tmp_path / "r.jsonl"
    assert cli.main(["eval", "run", "--bench", str(ROOT / "benchmark" / "cases"), "--sets", "D1-clean", "--condition",
                     "C1", "--runs", "1", "--out", str(out)]) == 1
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err and not out.exists()


def test_a_diff_with_nothing_to_review_says_so(tmp_path, capsys):
    empty = tmp_path / "empty.diff"
    empty.write_text("", encoding="utf-8")
    assert cli.main(["review", "--diff", str(empty), "--provider", "demo"]) == 0
    assert "nothing to review" in capsys.readouterr().err
