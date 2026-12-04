"""ReviewPilot results dashboard.

    streamlit run dashboard/app.py -- --results results/eval.jsonl --bench benchmark/cases

Reads the JSON-lines results store written by the Action (--results) and by the
evaluation harness, and shows findings by category, latency, cost and per-condition scores.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reviewpilot import results as store  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--results", default="results/eval.jsonl")
parser.add_argument("--bench", default="benchmark/cases")
args, _ = parser.parse_known_args()

st.set_page_config(page_title="ReviewPilot", layout="wide")
st.title("ReviewPilot dashboard")

results_path = st.sidebar.text_input("Results file (JSON lines)", args.results)
bench_path = st.sidebar.text_input("Benchmark folder (for scores)", args.bench)
records = list(store.read(results_path))
if not records:
    st.info(f"No records found in `{results_path}`. Run the Action with --results or `reviewpilot eval run`.")
    st.stop()

rows = []
for r in records:
    usage = r.get("usage") or {}
    cats = Counter(f["category"] for f in r.get("findings", []))
    rows.append({
        "timestamp": r.get("timestamp"), "condition": r.get("condition", "live"), "model": r.get("model", ""),
        "case_or_pr": r.get("case_id") or f"{r.get('repo', '')}#{r.get('pr', '')}",
        "findings": len(r.get("findings", [])), "logic": cats.get("logic", 0),
        "security": cats.get("security", 0), "quality": cats.get("quality", 0),
        "latency_s": r.get("wall_time_s"), "cost_usd": usage.get("cost_usd", 0.0),
        "tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0), "error": r.get("error", ""),
    })
df = pd.DataFrame(rows)

conds = sorted(df["condition"].unique())
picked = st.sidebar.multiselect("Conditions", conds, default=conds)
df = df[df["condition"].isin(picked)]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Reviews", len(df))
c2.metric("Findings", int(df["findings"].sum()))
lat = df["latency_s"].dropna()
c3.metric("Median latency", f"{lat.median():.1f} s" if len(lat) else "-")
llm = df[df["tokens"] > 0]
c4.metric("Mean cost / review", f"${llm['cost_usd'].mean():.4f}" if len(llm) else "-")

left, right = st.columns(2)
with left:
    st.subheader("Findings by category")
    st.bar_chart(df.groupby("condition")[["logic", "security", "quality"]].sum())
with right:
    st.subheader("Latency per review (s)")
    if len(lat):
        st.bar_chart(df.dropna(subset=["latency_s"]).groupby("condition")["latency_s"].median())

if Path(bench_path).exists():
    from reviewpilot.eval.benchmark import load_benchmark
    from reviewpilot.eval.runner import summarise

    st.subheader("Scores against ground truth")
    s = summarise(results_path, load_benchmark(bench_path))
    score_rows = []
    for key, e in s["conditions"].items():
        cond, model, run = key.split("|")
        if cond not in picked:
            continue
        for set_name, v in e.items():
            if isinstance(v, dict) and "overall" in v:
                o = v["overall"]
                score_rows.append({"condition": cond, "model": model, "run": run, "set": set_name,
                                   "precision": o.get("precision"), "recall": o.get("recall"), "f1": o.get("f1"),
                                   "f1_ci95": v.get("f1_ci95"), "fp_per_pr": v.get("fp_per_pr"),
                                   "cost_per_tp_usd": e.get("cost_per_tp_usd")})
    if score_rows:
        sdf = pd.DataFrame(score_rows)
        st.dataframe(sdf, width='stretch')
        st.bar_chart(sdf.groupby("condition")[["precision", "recall", "f1"]].mean())

st.subheader("All runs")
st.dataframe(df.sort_values("timestamp", ascending=False), width='stretch')
