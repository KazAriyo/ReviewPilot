"""Command-line entry points.

  reviewpilot action                      run inside a GitHub Actions job (pull_request event)
  reviewpilot review --diff F [--repo D]  review a local diff and print findings
  reviewpilot eval baseline|run|score     evaluation harness
  reviewpilot eval make-diff BEFORE AFTER author a benchmark case
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .config import CONDITIONS, load_config
from .github_client import GitHubClient, GitHubError, format_summary
from .pipeline import Reviewer
from .providers import KEY_ENV, ProviderError, make_provider
from . import results as store


def _log(msg: str) -> None:
    print(f"[reviewpilot] {msg}", file=sys.stderr)


def cmd_action(args: argparse.Namespace) -> int:
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    if event_name != "pull_request":
        _log(f"event '{event_name}' is not supported; ReviewPilot only runs on 'pull_request'. Skipping.")
        return 0
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    pr = event["pull_request"]
    repo = event["repository"]["full_name"]
    workspace = Path(os.environ.get("GITHUB_WORKSPACE", "."))
    cfg = load_config(args.config or workspace / ".reviewpilot.yml")

    key_env = KEY_ENV.get(cfg.model.provider)
    is_fork = pr["head"]["repo"]["full_name"] != pr["base"]["repo"]["full_name"]
    if key_env and not os.environ.get(key_env):
        why = "fork pull requests do not receive repository secrets" if is_fork else f"{key_env} is not set"
        _log(f"skipping review: {why}.")
        return 0
    if pr.get("draft") and not args.review_drafts:
        _log("draft pull request; skipping.")
        return 0

    gh = GitHubClient(os.environ.get("GITHUB_TOKEN", ""), os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    diff = gh.get_diff(repo, pr["number"])
    secrets = tuple(v for k, v in os.environ.items() if k.endswith(("_API_KEY", "_TOKEN")) and v)
    reviewer = Reviewer(cfg, make_provider(cfg.model), repo_root=workspace, known_secrets=secrets)
    result = reviewer.review_diff(diff, pr.get("title", ""), pr.get("body") or "")
    _log(f"{len(result.findings)} finding(s), {result.usage.calls} model call(s), {result.wall_time_s:.1f}s, "
         f"${result.usage.cost_usd:.4f}")
    gh.post_review(repo, pr["number"], pr["head"]["sha"], format_summary(result), result.findings)
    if args.results:
        store.append(args.results, store.make_record(result, repo=repo, pr=pr["number"]))
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    if args.condition:
        cfg.features = CONDITIONS[args.condition].model_copy()
    if args.provider:
        cfg.model.provider = args.provider
    if args.model:
        cfg.model.name = args.model
    diff = Path(args.diff).read_text(encoding="utf-8")
    reviewer = Reviewer(cfg, make_provider(cfg.model), repo_root=args.repo, condition=args.condition or "")
    result = reviewer.review_diff(diff, args.title or "", args.body or "")
    print(json.dumps(result.model_dump(mode="json"), indent=2))
    if args.results:
        store.append(args.results, store.make_record(result, diff=str(args.diff)))
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from .eval.benchmark import load_benchmark, make_diff
    from .eval.runner import run_baseline, run_llm_condition, summarise, summary_markdown

    if args.eval_cmd == "make-diff":
        sys.stdout.write(make_diff(args.before, args.after))
        return 0

    cases = load_benchmark(args.bench, args.sets.split(",") if args.sets else None)
    cfg = load_config(args.config)
    if args.eval_cmd == "baseline":
        run_baseline(cases, cfg, args.out)
    elif args.eval_cmd == "run":
        if args.provider:
            cfg.model.provider = args.provider
        if args.model:
            cfg.model.name = args.model
        run_llm_condition(cases, cfg, make_provider(cfg.model), args.condition, args.runs, args.out)
    elif args.eval_cmd == "score":
        s = summarise(args.out, cases, args.adjudications, args.tolerance, not args.lenient_category)
        if args.json:
            Path(args.json).write_text(json.dumps(s, indent=2), encoding="utf-8")
        print(summary_markdown(s))
        for k, v in s.get("mcnemar", {}).items():
            print(f"McNemar {k}: {v}")
        if args.dump_unmatched:
            import yaml
            from .eval.runner import unmatched_template
            tmpl = unmatched_template(args.out, cases, args.adjudications)
            Path(args.dump_unmatched).write_text(yaml.safe_dump(tmpl, sort_keys=True, allow_unicode=True), encoding="utf-8")
            print(f"wrote {sum(len(v) for v in tmpl.values())} unmatched finding(s) to {args.dump_unmatched}; "
                  "change 'fp' to 'valid' for real unseeded issues, then merge into your adjudications file")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reviewpilot", description="LLM-based pull request reviewer")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("action", help="run inside GitHub Actions")
    a.add_argument("--config")
    a.add_argument("--results", help="append a JSON-lines record here")
    a.add_argument("--review-drafts", action="store_true")
    a.set_defaults(func=cmd_action)

    r = sub.add_parser("review", help="review a local diff")
    r.add_argument("--diff", required=True)
    r.add_argument("--repo", help="repository snapshot after the change (for context/Semgrep)")
    r.add_argument("--title")
    r.add_argument("--body")
    r.add_argument("--config")
    r.add_argument("--condition", choices=sorted(CONDITIONS))
    r.add_argument("--provider")
    r.add_argument("--model")
    r.add_argument("--results")
    r.set_defaults(func=cmd_review)

    e = sub.add_parser("eval", help="evaluation harness")
    esub = e.add_subparsers(dest="eval_cmd", required=True)
    for name in ("baseline", "run", "score"):
        x = esub.add_parser(name)
        x.add_argument("--bench", required=True)
        x.add_argument("--sets", help="comma-separated, e.g. D1-test,D1-clean,D2")
        x.add_argument("--config")
        x.add_argument("--out", required=True, help="results JSON-lines file")
        if name == "run":
            x.add_argument("--condition", required=True, choices=sorted(CONDITIONS))
            x.add_argument("--runs", type=int, default=3)
            x.add_argument("--provider")
            x.add_argument("--model")
        if name == "score":
            x.add_argument("--adjudications")
            x.add_argument("--tolerance", type=int, default=5)
            x.add_argument("--lenient-category", action="store_true")
            x.add_argument("--json", help="write full summary JSON here")
            x.add_argument("--dump-unmatched", help="write a YAML adjudication template of unmatched findings")
        x.set_defaults(func=cmd_eval)
    md = esub.add_parser("make-diff")
    md.add_argument("before")
    md.add_argument("after")
    md.set_defaults(func=cmd_eval)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ProviderError, GitHubError) as e:
        _log(f"error: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
