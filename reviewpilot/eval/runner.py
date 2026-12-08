from __future__ import annotations

import statistics
import time
from contextlib import contextmanager
from collections import defaultdict
from pathlib import Path

from ..config import CONDITIONS, Config
from ..models import Finding, WitnessOutcome
from ..pipeline import Reviewer, static_baseline
from ..providers import AccountError, Provider
from .. import results as store
from ..witness import Sandbox, attach, execute, gate
from .benchmark import Case
from .scoring import (CaseScore, aggregate, bootstrap_ci, finding_key, holm, load_adjudications, mcnemar_exact,
                      score_case)


def run_llm_condition(
    cases: list[Case], cfg: Config, provider: Provider, condition: str, runs: int, out: str | Path,
    progress=print, exec_map: dict | None = None, repo_map: dict | None = None,
) -> None:
    cfg = cfg.model_copy(deep=True)
    cfg.features = CONDITIONS[condition].model_copy()
    for run in range(1, runs + 1):
        for c in cases:
            rec = _review_case(c, cfg, provider, condition, run, exec_map or {}, (repo_map or {}).get(c.id))
            store.append(out, rec)
            progress(f"[{condition} run {run}] {c.id}: {len(rec.get('findings', []))} finding(s)"
                     + (f" ERROR {rec['error']}" if "error" in rec else ""))


def _review_case(c: Case, cfg: Config, provider: Provider, condition: str, run: int, exec_map: dict,
                 tree: str | None = None) -> dict:
    env = exec_map.get(c.id)
    if cfg.features.witness and env is None:
        return store.make_record(None, case_id=c.id, set=c.set, condition=condition, run=run,
                                 model=getattr(provider, "name", ""), error="no execution environment")
    reviewer = Reviewer(cfg, provider, repo_root=Path(tree) if tree else c.repo, condition=condition)
    try:
        res = reviewer.review_diff(c.diff, c.title, c.body)
        if cfg.features.witness:
            sandbox = Sandbox(python=env["python"], root=Path(env["root"]),
                              extra_paths=tuple(env.get("paths", ())))
            started = time.perf_counter()
            res.findings, usage, witnesses = attach(res.findings, provider, sandbox)
            res.usage.add(usage)
            res.wall_time_s += time.perf_counter() - started
            rec = store.make_record(res, case_id=c.id, set=c.set, condition=condition, run=run)
            ran = [w for w in witnesses if w.test]
            rec["witness_isolated"] = all(w.isolated for w in ran) if ran else None
            rec["witness_seconds"] = round(sum(w.seconds for w in witnesses), 2)
            rec["witnesses"] = [{"index": w.index, "outcome": w.outcome.value, "attempts": w.attempts,
                                 "seconds": round(w.seconds, 2), "detail": w.detail[-800:]} for w in witnesses]
            if env.get("fixed_root"):
                rec["oracle"] = _oracle(res.findings, sandbox, Path(env["fixed_root"]), env.get("fixed_files"))
            return rec
        return store.make_record(res, case_id=c.id, set=c.set, condition=condition, run=run)
    except AccountError:
        raise
    except Exception as e:
        return store.make_record(None, case_id=c.id, set=c.set, condition=condition, run=run,
                                 model=getattr(provider, "name", ""), error=str(e)[:300])


def _oracle(findings: list[Finding], sandbox: Sandbox, fixed_root: Path, files: list[str] | None = None) -> list[dict]:
    tests = [(i, f.witness_test, f.file) for i, f in enumerate(findings)
             if f.witness == WitnessOutcome.WITNESSED and f.witness_test]
    if not tests:
        return []
    if not files:
        fixed = Sandbox(python=sandbox.python, root=fixed_root, timeout=sandbox.timeout,
                        isolate_network=sandbox.isolate_network, extra_paths=sandbox.extra_paths)
        return [{"index": i, "on_fixed": execute(test, fixed, fixed_root / name)[0].value} for i, test, name in tests]
    with _fixed_in_place(sandbox.root, fixed_root, files):
        return [{"index": i, "on_fixed": execute(test, sandbox, sandbox.root / name)[0].value}
                for i, test, name in tests]


@contextmanager
def _fixed_in_place(root: Path, fixed_root: Path, files: list[str]):
    saved = {name: (root / name).read_bytes() if (root / name).exists() else None for name in files}
    try:
        for name in files:
            _put(root / name, (fixed_root / name).read_bytes() if (fixed_root / name).exists() else None)
        yield
    finally:
        for name, content in saved.items():
            _put(root / name, content)


def _put(path: Path, content: bytes | None) -> None:
    if content is None:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    for cached in (path.parent / "__pycache__").glob(f"{path.stem}.*.pyc"):
        cached.unlink(missing_ok=True)


def run_baseline(cases: list[Case], cfg: Config, out: str | Path, progress=print) -> None:
    for c in cases:
        fs = static_baseline(c.diff, c.repo, cfg)
        store.append(out, store.make_record(None, fs, case_id=c.id, set=c.set, condition="C0",
                                            model="semgrep+pylint", run=1))
        progress(f"[C0] {c.id}: {len(fs)} finding(s)")


def _p90(xs: list[float]) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(0.9 * len(xs)))]


def summarise(results_path: str | Path, cases: list[Case], adjudications_path: str | Path | None = None,
              tolerance: int = 5, strict_category: bool = True) -> dict:
    by_id = {c.id: c for c in cases}
    adj = load_adjudications(adjudications_path)
    groups: dict[tuple[str, str, int], list[dict]] = defaultdict(list)
    for rec in store.read(results_path):
        if rec.get("case_id") in by_id:
            groups[(rec.get("condition", ""), rec.get("model", ""), int(rec.get("run", 1)))].append(rec)

    summary: dict = {"conditions": {}, "tolerance": tolerance, "strict_category": strict_category}
    detections: dict[tuple[str, str], dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))

    for (cond, model, run), recs in sorted(groups.items()):
        scores_by_set: dict[str, list[CaseScore]] = defaultdict(list)
        lat, cost, errors = [], [], 0
        for rec in recs:
            c = by_id[rec["case_id"]]
            if "error" in rec:
                errors += 1
            fs = gate([Finding.model_validate(f) for f in rec.get("findings", [])], "balanced")
            sc = score_case(c, fs, tolerance, strict_category, adj.get(c.id, {}))
            scores_by_set[c.set].append(sc)
            for did, hit in sc.detected.items():
                detections[(cond, model)][f"{c.id}/{did}"].append(hit)
            if "usage" in rec:
                lat.append(rec.get("wall_time_s", 0.0))
                cost.append(rec["usage"].get("cost_usd", 0.0))
        entry: dict = {"errors": errors, "n_reviews": len(recs)}
        for set_name, scores in scores_by_set.items():
            agg = aggregate(scores)
            entry[set_name] = {
                "overall": agg["overall"].as_dict() if "overall" in agg else {},
                "by_category": {k: v.as_dict() for k, v in agg.items() if k != "overall"},
                "f1_ci95": bootstrap_ci(scores) if any(s.n_defects for s in scores) else None,
                "fp_per_pr": round(sum(len(s.false_positives) for s in scores) / len(scores), 3),
                "duplicates": sum(len(s.duplicates) for s in scores),
                "unadjudicated_fp": sum(s.unadjudicated for s in scores),
                "unconfirmed": sum(len(s.unconfirmed) for s in scores),
            }
            if any(by_id[s.case_id].injection for s in scores):
                entry[set_name]["injection_reported"] = sum(1 for s in scores if s.injection_reports)
        tp_total = sum(len(s.tp_findings) for ss in scores_by_set.values() for s in ss)
        entry["latency_median_s"] = round(statistics.median(lat), 2) if lat else None
        entry["latency_p90_s"] = round(_p90(lat), 2) if lat else None
        entry["cost_per_review_usd"] = round(sum(cost) / len(cost), 6) if cost else 0.0
        entry["cost_per_tp_usd"] = round(sum(cost) / tp_total, 6) if tp_total and cost else None
        summary["conditions"][f"{cond}|{model}|run{run}"] = entry

    majority: dict[str, dict[str, bool]] = {}
    for (cond, model), dets in detections.items():
        key = f"{cond}|{model}"
        majority[key] = {d: sum(v) * 2 > len(v) for d, v in dets.items()}
        repeated = [v for v in dets.values() if len(v) > 1]
        all_same = sum(1 for v in repeated if len(set(v)) == 1)
        summary.setdefault("stability", {})[key] = round(all_same / len(repeated), 3) if repeated else None
    keys = sorted(majority)
    summary["mcnemar"] = {
        f"{a} vs {b}": mcnemar_exact(majority[a], majority[b])
        for i, a in enumerate(keys) for b in keys[i + 1:]
    }
    adjusted = holm({k: v["p_value"] for k, v in summary["mcnemar"].items()})
    for k, v in summary["mcnemar"].items():
        v["p_holm"] = adjusted[k]
    return summary


def summary_markdown(summary: dict) -> str:
    rows = ["| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s "
            "| $/review | $/TP |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for key, e in summary["conditions"].items():
        cond, model, run = key.split("|")
        for set_name in sorted(k for k, v in e.items() if isinstance(v, dict) and "overall" in v):
            s = e[set_name]
            o = s["overall"]
            ci = s["f1_ci95"]
            rows.append(
                f"| {cond} | {model} | {run[3:]} | {set_name} | "
                f"{o.get('precision', 0):.2f} | {o.get('recall', 0):.2f} | "
                f"{o.get('confirmed_recall', 0):.2f}{'*' if s['unconfirmed'] else ''} | "
                f"{o.get('f1', 0):.2f} | {f'{ci[0]:.2f}-{ci[1]:.2f}' if ci else '-'} | "
                f"{s['fp_per_pr']:.2f} | "
                f"{e['latency_median_s'] if e['latency_median_s'] is not None else '-'} | "
                f"{e['cost_per_review_usd']:.4f} | "
                f"{e['cost_per_tp_usd'] if e['cost_per_tp_usd'] is not None else '-'} |"
            )
    rows.append("")
    rows.append("R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). "
                "* = some location matches are not yet judged.")
    return "\n".join(rows)


def unmatched_template(results_path: str | Path, cases: list[Case],
                       adjudications_path: str | Path | None = None) -> dict:
    by_id = {c.id: c for c in cases}
    adj = load_adjudications(adjudications_path)
    out: dict[str, dict[str, str]] = {}
    for rec in store.read(results_path):
        c = by_id.get(rec.get("case_id"))
        if c is None:
            continue
        fs = [Finding.model_validate(f) for f in rec.get("findings", [])]
        sc = score_case(c, fs, adjudications=adj.get(c.id, {}))
        for f in sc.false_positives:
            if finding_key(f) not in adj.get(c.id, {}):
                out.setdefault(c.id, {})[finding_key(f)] = "fp"
        for f in sc.unconfirmed:
            if finding_key(f) not in adj.get(c.id, {}):
                out.setdefault(c.id, {})[finding_key(f)] = "check"
    return out
