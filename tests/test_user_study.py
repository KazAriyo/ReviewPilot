import csv
import json
import importlib.util
import random
import sys
from pathlib import Path

import pytest
import yaml

from reviewpilot.github_client import format_comment
from reviewpilot.models import Category, Finding, Severity

OWN = {"type": "Bot", "login": "github-actions[bot]"}

pytest.importorskip("scipy")
ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("user_study", ROOT / "analysis" / "user_study.py")
user_study = importlib.util.module_from_spec(SPEC)
sys.modules["user_study"] = user_study
SPEC.loader.exec_module(user_study)

KEYS = {
    "P1": {"defects": [{"id": "P1-1", "tool_found": True}, {"id": "P1-2", "tool_found": False}]},
    "P2": {"defects": [{"id": "P2-1", "tool_found": True}, {"id": "P2-2", "tool_found": False}]},
}


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def simulate(folder, people=8, boost=0.4, seed=1):
    rng = random.Random(seed)
    tasks, detections, ratings, sus = [], [], [], []
    for p in range(people):
        pid = f"S{p:02d}"
        tool_pr = "P1" if p % 2 == 0 else "P2"
        for pr in ("P1", "P2"):
            tool = pr == tool_pr
            tasks.append({"participant": pid, "group": p % 4 + 1, "pr": pr, "tool": int(tool),
                          "minutes": 7 + rng.random(), "false_reports": rng.randint(0, 1)})
            for d in KEYS[pr]["defects"]:
                chance = 0.3 + (boost if tool and d["tool_found"] else 0)
                found = int(rng.random() < chance)
                detections.append({"participant": pid, "pr": pr, "defect": d["id"], "found": found})
            if tool:
                ratings.append({"participant": pid, "pr": pr, "comment": "A1", "truth": "correct", "rated": "correct",
                                "useful": "useful", "action": "fix"})
                ratings.append({"participant": pid, "pr": pr, "comment": "A2", "truth": "wrong",
                                "rated": rng.choice(["correct", "incorrect"]), "useful": "partly", "action": "ignore"})
        sus.append({"participant": pid, **{f"q{i}": (5 if p % 3 == 0 and i == 1 else 4) if i % 2 else 2
                                           for i in range(1, 11)}})
    for name, rows in (("tasks", tasks), ("detections", detections), ("ratings", ratings), ("sus", sus)):
        write(folder / f"{name}.csv", rows)
    keys = folder / "keys.yaml"
    keys.write_text(yaml.safe_dump(KEYS), encoding="utf-8")
    return keys


def test_analysis_reports_every_registered_measure(tmp_path):
    keys = simulate(tmp_path)
    result = user_study.analyse(tmp_path, keys)
    assert result["participants"] == 8
    assert set(result) >= {"defects_found", "false_reports", "minutes", "complacency", "comments", "sus"}
    assert result["defects_found"]["n"] == 8
    assert result["sus"]["mean"] == 75.9
    assert result["sus"]["above_benchmark"]
    assert result["comments"]["useful"] == {"hits": 8, "n": 8, "ci95": [1.0, 1.0]}
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["complacency"]["defects_missed_by_tool"] == 2


def test_a_large_effect_is_detected_and_no_effect_is_not(tmp_path):
    strong = user_study.analyse(tmp_path, simulate(tmp_path, people=12, boost=0.7, seed=3))
    assert strong["defects_found"]["mean_difference"] > 0
    assert strong["defects_found"]["sign_flip_p"] < 0.05
    none = user_study.analyse(tmp_path, simulate(tmp_path, people=12, boost=0.0, seed=4))
    assert none["defects_found"]["sign_flip_p"] > 0.05


def test_a_harder_pair_of_changes_does_not_look_like_an_effect_of_the_tool():
    people = {f"S{i}": frozenset({"P1", "P3"} if i % 2 else {"P2", "P4"}) for i in range(8)}
    uneven = {p: (0.5 if "P1" in shown else -0.3) + 0.01 * i for i, (p, shown) in enumerate(people.items())}
    result = user_study.paired_test(uneven, people)
    assert result["adjusted"]["difference"] == pytest.approx(0.135) and result["adjusted"]["p"] < 0.001
    assert result["sign_flip_p"] > 0.3


def test_the_benchmark_needs_the_whole_interval_and_keys_must_be_complete(tmp_path):
    assert user_study.t_mean([60, 80, 70, 70])[0] < 68
    keys = simulate(tmp_path)
    unfilled = yaml.safe_load(keys.read_text())
    unfilled["P1"]["defects"][0]["tool_found"] = None
    keys.write_text(yaml.safe_dump(unfilled), encoding="utf-8")
    with pytest.raises(SystemExit, match="P1-1"):
        user_study.analyse(tmp_path, keys)


def test_sus_scoring_and_wilson_interval():
    best = {f"q{i}": 5 if i % 2 else 1 for i in range(1, 11)}
    worst = {f"q{i}": 1 if i % 2 else 5 for i in range(1, 11)}
    assert user_study.sus_score(best) == 100
    assert user_study.sus_score(worst) == 0
    low, high = user_study.wilson(5, 10)
    assert low == pytest.approx(0.237, abs=0.001) and high == pytest.approx(0.763, abs=0.001)


def test_sign_flip_is_exact_for_small_samples():
    assert user_study.sign_flip_p([1, 1, 1]) == 0.25
    assert user_study.sign_flip_p([0.5, -0.5]) == 1.0


RSPEC = importlib.util.spec_from_file_location("rater_agreement", ROOT / "analysis" / "rater_agreement.py")
rater_agreement = importlib.util.module_from_spec(RSPEC)
sys.modules["rater_agreement"] = rater_agreement
RSPEC.loader.exec_module(rater_agreement)


def test_kappa_between_two_raters(tmp_path):
    first = {"S001": "describes", "S002": "different_issue", "J001": "correct", "J002": "wrong_reason",
             "J003": "correct", "J004": "unsure"}
    second = {"S001": "describes", "S002": "describes", "J001": "correct", "J002": "wrong_reason",
              "J003": "correct", "J004": "correct"}
    for name, labels in (("a", first), ("b", second)):
        text = "\n".join(json.dumps({"id": k, "label": v}) for k, v in labels.items())
        (tmp_path / f"{name}.jsonl").write_text(text, encoding="utf-8")
    result = rater_agreement.compare(rater_agreement.read_labels(tmp_path / "a.jsonl"),
                                     rater_agreement.read_labels(tmp_path / "b.jsonl"))
    assert result["all"]["n"] == 5
    assert result["judge"]["kappa"] == 1.0
    assert result["disagreements"] == ["S002"]
    assert rater_agreement.kappa([("x", "x"), ("y", "y")]) == 1.0
    assert rater_agreement.kappa([("x", "y"), ("y", "x")]) == -1.0


FSPEC = importlib.util.spec_from_file_location("field_acceptance", ROOT / "analysis" / "field_acceptance.py")
field_acceptance = importlib.util.module_from_spec(FSPEC)
sys.modules["field_acceptance"] = field_acceptance
FSPEC.loader.exec_module(field_acceptance)


def bot_comment(cid, line, reactions=None, pr=7):
    finding = Finding(file="m.py", line_start=3, line_end=3, category=Category.LOGIC, severity=Severity.HIGH,
                      title="Wrong value", message="The value is wrong.", confidence=0.9)
    return {"id": cid, "body": format_comment(finding), "user": OWN, "line": line,
            "reactions": reactions or {}, "pull_request_url": f"https://api.github.com/repos/o/r/pulls/{pr}"}


def test_field_acceptance_counts_changes_reactions_and_replies():
    comments = [
        bot_comment(1, None, {"+1": 1}),
        bot_comment(2, 3, {"-1": 2}),
        bot_comment(3, 5, pr=8),
        {"id": 4, "in_reply_to_id": 2, "body": "This is fine, the value is clamped earlier.", "user": {"type": "User"}},
        {"id": 6, "body": "A human comment", "user": {"type": "User"}, "line": 2},
    ]
    rows = field_acceptance.outcomes(comments)
    assert [r["id"] for r in rows] == [1, 2, 3]
    result = field_acceptance.summarise(rows)
    assert result["comments"] == 3 and result["pull_requests"] == 2
    assert result["changed"]["hits"] == 1 and result["thumbs_up"]["hits"] == 1
    assert result["thumbs_down"]["hits"] == 1 and result["replied"]["hits"] == 1
    assert user_study.wilson(0, 15)[0] == 0.0
