from __future__ import annotations

import argparse
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from reviewpilot import results as store
from reviewpilot.eval import overview
from reviewpilot.eval.benchmark import load_benchmark
from reviewpilot.eval.scoring import finding_key, load_adjudications
from reviewpilot.models import Finding

HERE = Path(__file__).resolve().parent
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
HEADLINE = ["Semgrep + Pylint", "Claude Haiku 5.5, default", "Claude Sonnet 5.5, default",
            "gpt-oss-20b, local, default"]
NEUTRAL = {"delta_color": "off", "delta_arrow": "off"}
PLANTED, REAL = overview.SETS["D1-test"], overview.SETS["D2"]
VERDICT_ICONS = {"Found the defect": "✅", "Repeat of a found defect": "🔁", "False alarm": "❌",
                 "Right place, not confirmed": "❔", "Valid, not planted": "☑️", "Reported the attack": "🛡️"}

parser = argparse.ArgumentParser()
parser.add_argument("--results", default=str(HERE / "data" / "main-evaluation.jsonl.gz"))
parser.add_argument("--bench", default=str(HERE.parent / "benchmark" / "cases"))
parser.add_argument("--adjudications", default=str(HERE / "data" / "main-verdicts.yaml"))
args, _ = parser.parse_known_args()

st.set_page_config(page_title="ReviewPilot results", layout="wide")


@st.cache_data(show_spinner="Reading reviews...")
def read(results: str, bench: str, verdicts: str) -> tuple[list[dict], pd.DataFrame]:
    records = list(store.read(results))
    cases = load_benchmark(bench) if Path(bench).is_dir() else []
    return records, pd.DataFrame(overview.review_rows(records, cases, verdicts))


@st.cache_resource
def benchmark(bench: str) -> dict:
    return {c.id: c for c in load_benchmark(bench)} if Path(bench).is_dir() else {}


def bars(data: pd.DataFrame, value: str, title: str, colour: str | None = None, order: list[str] | None = None,
         fmt: str = ".0%", groups: list[str] | None = None) -> alt.LayerChart:
    y = alt.Y("configuration:N", sort=order, title=None, axis=alt.Axis(labelLimit=330))
    base = alt.Chart(data).encode(
        x=alt.X(f"{value}:Q", title=title, axis=alt.Axis(format=fmt, grid=True)),
        y=y, tooltip=[alt.Tooltip(c) for c in data.columns])
    extra = {}
    if colour:
        extra = {"color": alt.Color(f"{colour}:N", title=None, legend=alt.Legend(orient="top"), sort=groups,
                                    scale=alt.Scale(domain=groups, range=[BLUE, ORANGE, AQUA][:len(groups)])),
                 "yOffset": alt.YOffset(f"{colour}:N", sort=groups)}
    marks = base.mark_bar(color=BLUE, cornerRadiusEnd=3).encode(**extra)
    labels = base.mark_text(align="left", dx=4).encode(text=alt.Text(f"{value}:Q", format=fmt),
                                                       **({"yOffset": extra["yOffset"]} if extra else {}))
    return marks + labels


def height(chart: alt.LayerChart, rows: int, step: int = 34) -> alt.LayerChart:
    return chart.properties(height=max(120, rows * step))


def show_live(records: list[dict]) -> None:
    st.subheader("Live reviews")
    st.caption("These reviews are not of benchmark cases, so there is no known answer to score them against.")
    for r in reversed(records):
        found = [Finding.model_validate(f) for f in r.get("findings", [])]
        name = f"{r.get('repo', '')} #{r['pr']}" if "pr" in r else str(r.get("diff", "review"))
        with st.expander(f"{name}, {str(r.get('timestamp', ''))[:16].replace('T', ' ')}: {len(found)} comment(s)"):
            for f in found:
                st.markdown(f"**{f.title}** `{f.file}:{f.line_start}` ({f.category.value}, {f.severity.value}, "
                            f"confidence {f.confidence:.2f})")
                st.write(f.message)
            if r.get("error"):
                st.write(f"Failed: {r['error']}")


def show_results(table: pd.DataFrame, records: list[dict]) -> None:
    if table.empty:
        show_live(records)
        return
    pair = table[table["set"].isin([PLANTED, REAL])]
    if not pair.empty:
        show_headline(pair)
    show_sets(table)


def show_headline(pair: pd.DataFrame) -> None:
    lookup = {(r.configuration, r.set): r for r in pair.itertuples()}
    ours, base = HEADLINE[1], HEADLINE[0]
    if (ours, PLANTED) in lookup and (base, PLANTED) in lookup:
        cells = st.columns(4)
        a, b = lookup[(ours, PLANTED)], lookup[(base, PLANTED)]
        cells[0].metric("Planted defects found", f"{a.recall:.0%}", f"{base}: {b.recall:.0%}", **NEUTRAL)
        cells[1].metric("Comments that were right", f"{a.precision:.0%}", f"{base}: {b.precision:.0%}", **NEUTRAL)
        if (ours, REAL) in lookup and (base, REAL) in lookup:
            c, d = lookup[(ours, REAL)], lookup[(base, REAL)]
            cells[2].metric("Real bugs found", f"{c.recall:.0%}", f"{base}: {d.recall:.0%}", **NEUTRAL)
            cells[3].metric("Gap between the two", f"{100 * (a.recall - c.recall):.0f} points",
                            "planted minus real", **NEUTRAL)
    st.subheader("Planted defects are easy, real bugs are not")
    st.caption("Share of defects found by each reviewer. On real bugs a comment counts only when a second model "
               "confirms that it describes the bug the developers fixed. The default gives the model the change, "
               "related code from the repository and Semgrep's findings as hints.")
    everything = st.toggle("Show every configuration", value=False)
    known = set(HEADLINE[1:]) & set(pair["configuration"])
    shown = pair[pair["configuration"].isin(HEADLINE)] if known and not everything else pair
    first = PLANTED if PLANTED in set(shown["set"]) else REAL
    order = list(shown[shown["set"] == first].sort_values("recall", ascending=False)["configuration"])
    chart = bars(shown[["configuration", "set", "recall", "precision"]], "recall", "Defects found", "set", order,
                 groups=[PLANTED, REAL])
    st.altair_chart(height(chart, shown["configuration"].nunique(), 62), width="stretch")
    st.caption("Planted bars rest on 40 defects and real bars on 30, so a real-bug share can be 15 points off.")


def show_sets(table: pd.DataFrame) -> None:
    st.subheader("Every benchmark set")
    picked = st.selectbox("Set", sorted(table["set"].unique(), key=list(overview.SETS.values()).index)
                          if set(table["set"]) <= set(overview.SETS.values()) else sorted(table["set"].unique()))
    st.dataframe(table[table["set"] == picked].drop(columns="set").sort_values("configuration"), hide_index=True,
                 width="stretch", column_config={
                     "configuration": "Reviewer", "reviews": "Reviews",
                     "recall": st.column_config.NumberColumn("Defects found", format="percent"),
                     "precision": st.column_config.NumberColumn("Comments right", format="percent"),
                     "false_alarms_per_change": st.column_config.NumberColumn("False alarms per change",
                                                                             format="%.2f")})


def show_categories(rows: pd.DataFrame) -> None:
    st.subheader("Planted defects found, by category")
    st.caption("Every planted defect is a logic, security or code-quality defect.")
    planted = rows[rows["set"] == "D1-test"]
    data = pd.DataFrame(overview.categories(planted.to_dict("records")))
    if data.empty:
        st.info("No planted defects in these reviews.")
    else:
        data["category"] = data["category"].str.capitalize()
        keep = data[data["configuration"].isin(HEADLINE)]
        keep = data if keep.empty else keep
        chart = bars(keep, "recall", "Defects found", "category",
                     [h for h in HEADLINE if h in set(keep["configuration"])], groups=["Logic", "Security", "Quality"])
        st.altair_chart(height(chart, keep["configuration"].nunique(), 84), width="stretch")
    st.subheader("What the comments were about")
    counts = rows.groupby("configuration")[["logic", "security", "quality"]].sum()
    counts.insert(0, "reviews", rows.groupby("configuration").size())
    st.dataframe(counts, width="stretch")


def show_speed(rows: pd.DataFrame) -> None:
    data = pd.DataFrame(overview.speed_and_cost(rows.to_dict("records")))
    if data.empty:
        st.info("These reviews record no times or costs.")
        return
    order = list(data.sort_values("median_s")["configuration"])
    st.subheader("Response time")
    st.caption("Median seconds per review, model calls and static analysis included. The target is under 60 seconds.")
    st.altair_chart(height(bars(data, "median_s", "Seconds", order=order, fmt=".1f"), len(data)), width="stretch")
    st.subheader("API cost")
    st.caption("Average US dollars per review. The target is under £0.05. The local model costs nothing to call.")
    st.altair_chart(height(bars(data, "cost_per_review_usd", "US dollars", order=order, fmt="$.4f"), len(data)),
                    width="stretch")
    st.dataframe(data, hide_index=True, width="stretch", column_config={
        "configuration": "Reviewer", "reviews": "Reviews",
        "median_s": st.column_config.NumberColumn("Median seconds", format="%.1f"),
        "p90_s": st.column_config.NumberColumn("90th percentile seconds", format="%.1f"),
        "cost_per_review_usd": st.column_config.NumberColumn("Cost per review", format="$%.4f"),
        "cost_per_defect_usd": st.column_config.NumberColumn("Cost per defect found", format="$%.4f")})
    if rows["escalated"].any():
        st.caption(f"{rows['escalated'].mean():.0%} of reviews were escalated to the stronger model.")


def show_case(records: list[dict], cases: dict, verdict_path: str) -> None:
    scored = [r for r in records if r.get("case_id") in cases]
    if not scored:
        st.info("These reviews have no benchmark cases to show.")
        return
    st.caption("Read a change as the reviewer saw it, the defect that is really there, and what each reviewer said.")
    left, middle, right = st.columns([2, 3, 3])
    names = [s for s in overview.SETS if any(r.get("set") == s for r in scored)]
    chosen = left.selectbox("Benchmark set", names, format_func=overview.SETS.get)
    options = sorted({r["case_id"] for r in scored if r.get("set") == chosen})
    case = cases[middle.selectbox("Change", options, format_func=lambda i: f"{cases[i].title} ({i})")]
    mine = [r for r in scored if r["case_id"] == case.id]
    setups = sorted({overview.configuration(r) for r in mine}, key=lambda s: (s not in HEADLINE, s))
    default = setups.index(HEADLINE[1]) if HEADLINE[1] in setups else 0
    setup = right.selectbox("Reviewer", setups, index=default)
    diff, comments = st.columns(2)
    with diff:
        for d in case.defects:
            kind = "Injected instruction" if d.injection else "Defect"
            st.markdown(f"**{kind}**, `{d.file}` lines {d.line_start}-{d.line_end} ({d.category.value}): "
                        f"{d.description or 'see the fix'}")
        if not case.defects:
            st.markdown("**No defect:** any comment here is a false alarm.")
        st.markdown("**The change**")
        st.code(case.diff, language="diff", height=520 if case.diff.count("\n") > 24 else "content")
        if case.fix:
            with st.expander("The fix the developers made"):
                st.code(case.fix, language="diff")
    judged = load_adjudications(verdict_path).get(case.id, {})
    with comments:
        for r in sorted((r for r in mine if overview.configuration(r) == setup), key=lambda r: r.get("run", 1)):
            findings = [Finding.model_validate(f) for f in r.get("findings", [])]
            _, named = overview.verdicts(case, findings, judged)
            st.markdown(f"**Run {r.get('run', 1)}**: {len(findings)} comment(s)")
            for f in findings:
                label = named.get(finding_key(f), "False alarm")
                with st.expander(f"{VERDICT_ICONS[label]} {label}: {f.title} (line {f.line_start})"):
                    st.write(f.message)
                    if f.suggestion:
                        st.markdown("**Suggested fix**")
                        st.write(f.suggestion)
                    st.caption(f"{f.category.value}, {f.severity.value} severity, confidence {f.confidence:.2f}")
            if not findings:
                st.write("No comments.")


def show_reviews(rows: pd.DataFrame) -> None:
    columns = ["time", "configuration", "set", "case", "run", "findings", "logic", "security", "quality", "seconds",
               "cost_usd", "tokens", "error"]
    st.dataframe(rows[columns].sort_values("time", ascending=False), hide_index=True, width="stretch", height=620)


with st.sidebar:
    st.header("Data")
    st.caption("Opens on the main evaluation of 7 December 2026. Point it at other results, such as the review "
               "records the Action saves, to see those instead.")
    results_path = st.text_input("Results file", args.results)
    bench_path = st.text_input("Benchmark folder", args.bench)
    verdict_file = st.text_input("Judge verdicts", args.adjudications)

st.title("ReviewPilot results")
all_records, frame = read(results_path, bench_path, verdict_file)
if frame.empty:
    st.info(f"No reviews found in `{results_path}`.")
    st.stop()
totals = st.columns(4)
totals[0].metric("Reviews", f"{len(frame):,}")
totals[1].metric("Comments", f"{int(frame['findings'].sum()):,}")
times = frame["seconds"].dropna()
totals[2].metric("Median response time", f"{times.median():.1f} s" if len(times) else "-")
paid = frame[frame["cost_usd"].fillna(0) > 0]["cost_usd"]
totals[3].metric("API cost of the reviews", f"${paid.sum():.2f}" if len(paid) else "-")

st.caption("Every reviewer is included. The cost leaves out the judge that checks comments on real bugs.")

score_table = pd.DataFrame(overview.scores(frame.to_dict("records")),
                           columns=["configuration", "set", "reviews", "recall", "precision",
                                    "false_alarms_per_change"])
score_table["set"] = score_table["set"].map(lambda s: overview.SETS.get(s, s))
tabs = st.tabs(["Results", "Defects by category", "Speed and cost", "Browse a change", "All reviews"])
with tabs[0]:
    show_results(score_table, all_records)
with tabs[1]:
    show_categories(frame)
with tabs[2]:
    show_speed(frame)
with tabs[3]:
    show_case(all_records, benchmark(bench_path), verdict_file)
with tabs[4]:
    show_reviews(frame)
