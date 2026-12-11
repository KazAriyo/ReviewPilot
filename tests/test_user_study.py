import csv
import importlib.util
import random
import sys
from pathlib import Path

import pytest
import yaml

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
        sus.append({"participant": pid, **{f"q{i}": 4 if i % 2 else 2 for i in range(1, 11)}})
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
    assert result["sus"]["mean"] == 75.0
    assert result["sus"]["above_benchmark"]
    assert result["comments"]["useful"] == {"hits": 8, "n": 8, "ci95": user_study.wilson(8, 8)}
    assert result["complacency"]["defects_missed_by_tool"] == 2


def test_a_large_effect_is_detected_and_no_effect_is_not(tmp_path):
    strong = user_study.analyse(tmp_path, simulate(tmp_path, people=12, boost=0.7, seed=3))
    assert strong["defects_found"]["mean_difference"] > 0
    assert strong["defects_found"]["sign_flip_p"] < 0.05
    none = user_study.analyse(tmp_path, simulate(tmp_path, people=12, boost=0.0, seed=4))
    assert none["defects_found"]["sign_flip_p"] > 0.05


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
