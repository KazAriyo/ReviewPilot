from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold

from common import emit
from diagnostics import changed_lines, status_of
from reproduce import load_runs
from comment_features import FEATURES, Context, features
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import score_case
from reviewpilot.models import Finding, Severity

SEED = 2026
SOURCE = re.compile(r"^(?:BugsInPy \S+ bug \d+ \()?([\w.-]+/[\w.-]+)")
LABELS = {"correct": 1, "wrong reason": 0, "elsewhere": 0, "clean change": 0}
SKIP_SETS = {"D3"}


def project(case) -> str:
    m = SOURCE.match(case.source or "")
    return m.group(1) if m else case.id.split("-")[0]


def static_index(records: list[dict]) -> dict[str, dict[str, set[int]]]:
    index: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for rec in records:
        if rec.get("condition") == "C0":
            for f in rec.get("findings", []):
                index[rec["case_id"]][f["file"]].add(f["line_start"])
    return index


def code_of(case, findings: list[Finding]) -> str:
    parts = []
    for name in {f.file for f in findings}:
        path = case.repo / name
        if path.exists():
            parts.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def rows(records: list[dict], cases: dict, adjudications: dict) -> list[dict]:
    static = static_index(records)
    out = []
    for rec in records:
        if "error" in rec or rec.get("condition") == "C0" or rec["case_id"] not in cases:
            continue
        case = cases[rec["case_id"]]
        if case.set in SKIP_SETS:
            continue
        findings = [Finding.model_validate(f) for f in rec.get("findings", [])]
        verdicts = adjudications.get(case.id, {})
        scored = score_case(case, findings, adjudications=verdicts)
        added, _ = changed_lines(case.diff)
        ctx = Context(code=code_of(case, findings), static_lines=static.get(case.id, {}),
                      changed={p: (min(v), max(v)) for p, v in added.items() if v})
        for f in findings:
            label = LABELS.get(status_of(case, f, scored, verdicts))
            if label is None:
                continue
            out.append({"case": case.id, "set": case.set, "project": project(case), "model": rec.get("model"),
                        "condition": rec.get("condition"), "label": label,
                        "severity_rule": float(f.severity.rank >= Severity.MEDIUM.rank),
                        **features(f, findings, ctx)})
    return out


def matrix(data: list[dict]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x = np.array([[r[k] for k in FEATURES] for r in data], dtype=float)
    y = np.array([r["label"] for r in data])
    groups = np.array([r["project"] for r in data])
    return x, y, groups


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        inside = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if inside.any():
            total += inside.mean() * abs(y[inside].mean() - p[inside].mean())
    return round(float(total), 4)


def candidates() -> dict:
    return {"logistic": lambda: LogisticRegression(C=0.5, max_iter=2000),
            "boosting": lambda: HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                                               random_state=SEED)}


def standardise(x: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    return (x - mean) / np.where(scale == 0, 1, scale)


def cross_validate(x: np.ndarray, y: np.ndarray, groups: np.ndarray) -> dict:
    out = {}
    folds = GroupKFold(n_splits=5)
    for name, make in candidates().items():
        pred = np.zeros(len(y))
        for train, test in folds.split(x, y, groups):
            mean, scale = x[train].mean(0), x[train].std(0)
            model = make().fit(standardise(x[train], mean, scale), y[train])
            pred[test] = model.predict_proba(standardise(x[test], mean, scale))[:, 1]
        out[name] = {"auc": round(float(roc_auc_score(y, pred)), 4),
                     "brier": round(float(brier_score_loss(y, pred)), 4)}
    for name, column in (("confidence only", FEATURES.index("confidence")),
                         ("severity only", FEATURES.index("severity"))):
        out[name] = {"auc": round(float(roc_auc_score(y, x[:, column])), 4)}
    return out


def fit(x: np.ndarray, y: np.ndarray, groups: np.ndarray) -> tuple[LogisticRegression, np.ndarray, np.ndarray, list]:
    mean, scale = x.mean(0), x.std(0)
    folds = GroupKFold(n_splits=5)
    raw = np.zeros(len(y))
    for train, test in folds.split(x, y, groups):
        m, s = x[train].mean(0), x[train].std(0)
        model = LogisticRegression(C=0.5, max_iter=2000).fit(standardise(x[train], m, s), y[train])
        raw[test] = model.predict_proba(standardise(x[test], m, s))[:, 1]
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(raw, y)
    knots = sorted({round(float(t), 4) for t in iso.X_thresholds_})
    curve = [(k, round(float(iso.predict([k])[0]), 4)) for k in knots]
    model = LogisticRegression(C=0.5, max_iter=2000).fit(standardise(x, mean, scale), y)
    return model, mean, scale, curve


def calibrated(model, mean, scale, curve, x: np.ndarray) -> np.ndarray:
    raw = model.predict_proba(standardise(x, mean, scale))[:, 1]
    ks, vs = zip(*curve)
    return np.interp(raw, ks, vs)


def by_case_bootstrap(test: list[dict], keep_a: np.ndarray, keep_b: np.ndarray, reps: int = 4000) -> dict:
    cases = sorted({r["case"] for r in test})
    index = defaultdict(list)
    for i, r in enumerate(test):
        index[r["case"]].append(i)
    rng = random.Random(SEED)
    y = np.array([r["label"] for r in test])

    def precision(keep: np.ndarray, members: list[int]) -> float | None:
        chosen = [i for i in members if keep[i]]
        return float(y[chosen].mean()) if chosen else None

    draws = []
    for _ in range(reps):
        sample = [i for c in (rng.choice(cases) for _ in cases) for i in index[c]]
        a, b = precision(keep_a, sample), precision(keep_b, sample)
        if a is not None and b is not None:
            draws.append(b - a)
    draws.sort()
    return {"ci95": [round(draws[int(0.025 * len(draws))], 3), round(draws[int(0.975 * len(draws)) - 1], 3)],
            "p_one_sided": round(sum(d <= 0 for d in draws) / len(draws), 4)}


def compare_on_holdout(model, mean, scale, curve, test: list[dict]) -> dict:
    x, y, _ = matrix(test)
    p = calibrated(model, mean, scale, curve, x)
    raw = model.predict_proba(standardise(x, mean, scale))[:, 1]
    rule = np.array([r["severity_rule"] for r in test]) > 0
    scorer = np.zeros(len(test), dtype=bool)
    scorer[np.argsort(-raw, kind="stable")[:int(rule.sum())]] = True
    threshold = float(p[scorer].min()) if scorer.any() else 1.0
    order = {"scorer": np.argsort(-raw, kind="stable"),
             "confidence": np.argsort(-x[:, FEATURES.index("confidence")], kind="stable"),
             "severity then confidence": np.lexsort((-x[:, FEATURES.index("confidence")],
                                                     -x[:, FEATURES.index("severity")]))}
    curve_points = {}
    for share in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        k = max(int(round(share * len(test))), 1)
        curve_points[str(share)] = {name: round(float(y[idx[:k]].mean()), 3) for name, idx in order.items()}
    return {
        "precision_when_keeping_top_share": curve_points,
        "comments": len(test), "correct": int(y.sum()),
        "auc": {"scorer": round(float(roc_auc_score(y, p)), 4),
                "confidence": round(float(roc_auc_score(y, x[:, FEATURES.index("confidence")])), 4),
                "severity": round(float(roc_auc_score(y, x[:, FEATURES.index("severity")])), 4)},
        "brier_scorer": round(float(brier_score_loss(y, p)), 4), "ece_scorer": ece(y, p),
        "ece_raw_confidence": ece(y, x[:, FEATURES.index("confidence")]),
        "same_volume_as_severity_rule": {
            "kept": int(rule.sum()),
            "severity_rule": {"precision": round(float(y[rule].mean()), 3), "correct_kept": int(y[rule].sum())},
            "scorer": {"precision": round(float(y[scorer].mean()), 3), "correct_kept": int(y[scorer].sum()),
                       "threshold": round(threshold, 3)},
            "difference": by_case_bootstrap(test, rule, scorer)},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Train and test the comment scorer")
    ap.add_argument("runs", type=Path)
    ap.add_argument("--bench", type=Path, default=Path(__file__).resolve().parents[1] / "benchmark" / "cases")
    ap.add_argument("--holdout", default="D5")
    ap.add_argument("--model-out", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    records, adjudications = load_runs(args.runs)
    data = rows(records, {c.id: c for c in load_benchmark(args.bench)}, adjudications)
    holdout = set(args.holdout.split(","))
    train = [r for r in data if r["set"] not in holdout]
    test = [r for r in data if r["set"] in holdout]
    x, y, groups = matrix(train)
    model, mean, scale, curve = fit(x, y, groups)
    result = {"train_comments": len(train), "train_correct": int(y.sum()), "train_projects": len(set(groups)),
              "cross_validation": cross_validate(x, y, groups),
              "weights": {k: round(float(w), 4) for k, w in zip(FEATURES, model.coef_[0])},
              "holdout": compare_on_holdout(model, mean, scale, curve, test) if test else None}
    if args.model_out:
        args.model_out.write_text(json.dumps({
            "weights": {k: float(w) for k, w in zip(FEATURES, model.coef_[0])}, "bias": float(model.intercept_[0]),
            "mean": {k: float(v) for k, v in zip(FEATURES, mean)},
            "scale": {k: float(v) for k, v in zip(FEATURES, scale)},
            "calibration": curve, "trained_on": sorted({r["set"] for r in train}),
            "comments": len(train)}, indent=1), encoding="utf-8")
    emit(result, args.out)


if __name__ == "__main__":
    main()
