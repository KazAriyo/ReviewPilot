from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

import yaml
from pydantic import ValidationError

from . import results as store
from .config import CONDITIONS, Config, load_config, parse_config, tune_model
from .diff import parse_unified_diff
from .eval.benchmark import load_benchmark, make_diff
from .eval.judge import judge_agreement, run_judge
from .eval.runner import run_baseline, run_llm_condition, summarise, summary_markdown, unmatched_template
from .converse import MAX_BOT_REPLIES, TRUSTED_ROLES, Thread, answer_reply
from .feedback import rejections, similar
from .github_client import (GitHubClient, GitHubError, already_posted, format_summary, is_own, is_reviewpilot_comment,
                            split_tiers)
from .models import WitnessOutcome
from .pipeline import Reviewer
from .providers import KEY_ENV, FallbackProvider, ProviderError, make_provider
from .witness import Sandbox, attach, gate


_SHA = re.compile(r"[0-9a-f]{40}")
FORK_ACTIONS = ("opened", "synchronize", "reopened", "ready_for_review")

def _log(msg: str) -> None:
    print(f"[reviewpilot] {msg}", file=sys.stderr)


def _usable(model) -> bool:
    return model is not None and (KEY_ENV.get(model.provider) is None or bool(os.environ.get(KEY_ENV[model.provider])))


def _provider(cfg):
    primary = make_provider(tune_model(cfg.model, cfg.features))
    if not _usable(cfg.fallback):
        return primary
    return FallbackProvider(primary, make_provider(tune_model(cfg.fallback, cfg.features)))


def _known_secrets() -> tuple[str, ...]:
    return tuple(v for k, v in os.environ.items() if k.endswith(("_API_KEY", "_TOKEN")) and v)


def cmd_reply(event: dict, cfg, workspace: Path, gh: GitHubClient) -> int:
    comment, pr, repo = event["comment"], event["pull_request"], event["repository"]["full_name"]
    root_id = comment.get("in_reply_to_id")
    why = ("conversation is switched off" if not cfg.conversation
           else "not a new reply" if event.get("action") != "created" or not root_id
           else "the reply comes from a bot" if (comment.get("user") or {}).get("type") == "Bot"
           else "only owners, members and collaborators get answers"
           if comment.get("author_association") not in TRUSTED_ROLES else "")
    if why:
        _log(f"skipping: {why}")
        return 0
    comments = gh.review_comments(repo, pr["number"])
    root = next((c for c in comments if c.get("id") == root_id), None)
    if root is None or not is_reviewpilot_comment(root):
        _log("skipping: the thread was not started by ReviewPilot")
        return 0
    thread = sorted((c for c in comments if c.get("in_reply_to_id") == root_id), key=lambda c: c.get("id", 0))
    if sum(is_own(c) for c in thread) >= MAX_BOT_REPLIES:
        _log("skipping: this thread already has the most replies ReviewPilot gives")
        return 0
    end = root.get("line") or root.get("original_line") or 1
    start = root.get("start_line") or root.get("original_start_line") or end
    history = [("ReviewPilot" if is_own(c) else "Developer", c.get("body") or "")
               for c in thread if c.get("id") != comment.get("id")
               and (is_own(c) or c.get("author_association") in TRUSTED_ROLES)]
    provider = _provider(cfg)
    current = workspace if root.get("line") else None
    answer = answer_reply(provider, Thread(root["path"], start, end, root["body"], history, comment.get("body") or ""),
                          current, _known_secrets())
    if answer is None:
        _log("no usable answer from the model")
        return 0
    gh.reply_to_comment(repo, pr["number"], root_id, answer.body)
    _log(f"replied{' and withdrew the comment' if answer.withdraw else ''}, ${answer.usage.cost_usd:.4f}")
    return 0


def _client() -> GitHubClient:
    return GitHubClient(os.environ.get("GITHUB_TOKEN", ""), os.environ.get("GITHUB_API_URL", "https://api.github.com"))


def _settings(gh: GitHubClient, repo: str, pr: dict, args: argparse.Namespace, is_fork: bool) -> Config | int:
    config_path = str(args.config or ".reviewpilot.yml")
    try:
        cfg = parse_config(gh.file_at(repo, config_path, pr["base"]["sha"]))
    except (yaml.YAMLError, ValidationError) as e:
        _log(f"error: {config_path} on the base branch is not valid: {str(e)[:300]}")
        return 1
    key_env = KEY_ENV.get(cfg.model.provider)
    if key_env and not os.environ.get(key_env):
        if is_fork or not _usable(cfg.fallback):
            why = ("fork pull requests do not receive repository secrets; see the user guide for the fork workflow"
                   if is_fork else f"{key_env} is not set")
            _log(f"skipping: {why}")
            return 0
        _log(f"{key_env} is not set; reviewing with the fallback model {cfg.fallback.name}")
        cfg.model, cfg.fallback = cfg.fallback, None
        cfg.features.escalate, cfg.escalation.model = False, None
    return cfg


def cmd_action(args: argparse.Namespace) -> int:
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    if args.fork_request:
        return cmd_fork(args)
    if event_name not in ("pull_request", "pull_request_review_comment"):
        _log(f"skipping: event '{event_name}' is not pull_request")
        return 0
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    pr = event["pull_request"]
    repo = event["repository"]["full_name"]
    workspace = Path(os.environ.get("GITHUB_WORKSPACE", "."))
    gh = _client()
    is_fork = (pr["head"].get("repo") or {}).get("full_name") != pr["base"]["repo"]["full_name"]
    cfg = _settings(gh, repo, pr, args, is_fork)
    if isinstance(cfg, int):
        return cfg
    if event_name == "pull_request_review_comment":
        return cmd_reply(event, cfg, workspace, gh)
    if pr.get("draft") and not args.review_drafts:
        _log("skipping: draft pull request")
        return 0
    return review_pull_request(event, cfg, gh, workspace, args)


def _fork_request(path: str) -> dict | None:
    try:
        req = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(req, dict):
        return None
    number, head, action = req.get("number"), req.get("head_sha"), req.get("action", "opened")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        return None
    if not isinstance(head, str) or not _SHA.fullmatch(head) or action not in FORK_ACTIONS:
        return None
    return {"number": number, "head_sha": head, "action": action}


def _overlay(gh: GitHubClient, repo: str, pr: dict, workspace: Path, cfg: Config) -> int:
    root = workspace.resolve()
    written = 0
    for patch in parse_unified_diff(gh.get_diff(repo, pr["number"])):
        rel = PurePosixPath(patch.path)
        if rel.is_absolute() or ".." in rel.parts or rel.suffix != ".py" or not cfg.wants_file(patch.path):
            continue
        target = root.joinpath(*rel.parts)
        if not target.parent.resolve().is_relative_to(root):
            continue
        text = gh.file_at(repo, patch.path, pr["head"]["sha"])
        if text is None:
            continue
        if target.is_symlink():
            target.unlink()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written += 1
    return written


def _fork_pull(event: dict, args: argparse.Namespace, gh: GitHubClient) -> tuple[dict | None, str, int]:
    run = event.get("workflow_run") or {}
    if os.environ.get("GITHUB_EVENT_NAME") != "workflow_run" or run.get("event") != "pull_request":
        return None, "skipping: not a workflow run for a pull request", 0
    req = _fork_request(args.fork_request)
    if req is None:
        return None, "error: the fork request file is malformed", 1
    if req["head_sha"] != run.get("head_sha"):
        return None, "error: the fork request does not name the commit this run was for", 1
    repo = event["repository"]["full_name"]
    pr = gh.get_pull(repo, req["number"])
    if pr["head"]["sha"] != req["head_sha"]:
        return None, "skipping: the pull request has newer commits; the run for them reviews them", 0
    if (pr["head"].get("repo") or {}).get("full_name") == repo:
        return None, "skipping: not a fork pull request; the main workflow reviews it", 0
    return {**pr, "_action": req["action"]}, "", 0


def cmd_fork(args: argparse.Namespace) -> int:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    gh = _client()
    pr, why, code = _fork_pull(event, args, gh)
    if pr is None:
        _log(why)
        return code
    repo = event["repository"]["full_name"]
    action = pr.pop("_action")
    cfg = _settings(gh, repo, pr, args, is_fork=False)
    if isinstance(cfg, int):
        return cfg
    if pr.get("draft") and not args.review_drafts:
        _log("skipping: draft pull request")
        return 0
    cfg.features.witness = False
    workspace = Path(os.environ.get("GITHUB_WORKSPACE", "."))
    _log(f"fork pull request #{pr['number']}: {_overlay(gh, repo, pr, workspace, cfg)} file(s) taken from its head")
    event = {"action": action, "repository": {"full_name": repo}, "pull_request": pr}
    return review_pull_request(event, cfg, gh, workspace, args)


def _what_to_review(event: dict, cfg, gh: GitHubClient, diff: str) -> tuple[str, set[str] | None, str | None]:
    pr, repo = event["pull_request"], event["repository"]["full_name"]
    head = pr["head"]["sha"]
    if not (cfg.incremental and event.get("action") == "synchronize"):
        return diff, None, None
    previous = gh.last_reviewed_head(repo, pr["number"])
    newer = gh.compare_diff(repo, previous, head) if previous and previous != head else None
    if newer is None:
        return diff, None, None
    _log(f"reviewing only the commits since {previous[:7]}")
    return newer, {p.path for p in parse_unified_diff(diff)}, previous


def review_pull_request(event: dict, cfg, gh: GitHubClient, workspace: Path, args: argparse.Namespace) -> int:
    pr, repo = event["pull_request"], event["repository"]["full_name"]
    head = pr["head"]["sha"]
    diff = gh.get_diff(repo, pr["number"])
    cfg.model = tune_model(cfg.model, cfg.features)
    rejected = (tuple(rejections(gh.repo_review_comments(repo), lambda c: gh.team_voted_down(repo, c)))
                if cfg.learn_from_feedback else ())
    if rejected:
        _log(f"{len(rejected)} earlier comments were rejected by the team")
    provider = _provider(cfg)
    reviewer = Reviewer(cfg, provider, repo_root=workspace, known_secrets=_known_secrets(), feedback=rejected)
    target, only, since = _what_to_review(event, cfg, gh, diff)
    result = reviewer.review_diff(target, pr.get("title", ""), pr.get("body") or "", only_files=only)
    if since:
        allowed = {p.path: p.commentable_lines for p in parse_unified_diff(diff)}
        result.findings = [f for f in result.findings
                           if set(range(f.line_start, f.line_end + 1)) <= allowed.get(f.file, set())]
    if cfg.features.witness:
        result = _witness_live(result, cfg, workspace)
    _log(f"{len(result.findings)} findings, {result.usage.calls} model calls, {result.wall_time_s:.1f}s, "
         f"${result.usage.cost_usd:.4f}")
    posted = gh.posted_findings(repo, pr["number"])
    new = [f for f in result.findings if not already_posted(f, posted)]
    inline, notes = split_tiers(new, cfg.inline_min_severity, cfg.inline_min_confidence, cfg.inline_min_support)
    demoted = [f for f in inline if similar(f, list(rejected))]
    inline = [f for f in inline if f not in demoted]
    fell_back = (cfg.fallback.name, len(provider.failures)) if isinstance(provider, FallbackProvider) else None
    if fell_back and fell_back[1]:
        _log(f"{fell_back[1]} request(s) went to the fallback model: {provider.failures[0]}")
    summary = format_summary(result, repeated=len(result.findings) - len(new), notes=demoted + notes,
                             head=since if result.errors else head, since=since, demoted=len(demoted),
                             fallback=fell_back)
    gh.post_review(repo, pr["number"], head, summary, inline)
    if args.results:
        store.append(args.results, store.make_record(result, repo=repo, pr=pr["number"]))
    return 0


def _witness_live(result, cfg, workspace: Path):
    if not cfg.witness_user and not cfg.witness_same_user:
        _log("witnesses skipped: pull-request code would run as the runner's own user; set witness_user to an "
             "unprivileged account, or witness_same_user: true to accept that")
        return result
    sandbox = Sandbox(python=cfg.witness_python or sys.executable, root=workspace, timeout=cfg.witness_timeout,
                      run_as=cfg.witness_user)
    findings, usage, witnesses = attach(result.findings, make_provider(cfg.model), sandbox)
    result.usage.add(usage)
    result.findings = gate(findings, "balanced")
    verified = sum(w.outcome == WitnessOutcome.WITNESSED for w in witnesses)
    _log(f"witnesses: {verified} of {len(witnesses)} findings verified by a failing test, "
         f"{len(findings) - len(result.findings)} refuted and withheld")
    return result


def cmd_review(args: argparse.Namespace) -> int:
    if not Path(args.diff).is_file():
        _log(f"error: no diff file at {args.diff}; create one with: git diff > change.diff")
        return 2
    cfg = load_config(args.config or (".reviewpilot.yml" if Path(".reviewpilot.yml").is_file() else None))
    if args.condition:
        cfg.features = CONDITIONS[args.condition].model_copy()
    if args.provider:
        cfg.model.provider = args.provider
    if args.model:
        cfg.model.name = args.model
    diff = Path(args.diff).read_text(encoding="utf-8")
    cfg.model = tune_model(cfg.model, cfg.features)
    reviewer = Reviewer(cfg, make_provider(cfg.model), repo_root=args.repo, condition=args.condition or "")
    result = reviewer.review_diff(diff, args.title or "", args.body or "")
    print(json.dumps(result.model_dump(mode="json"), indent=2))
    if args.results:
        store.append(args.results, store.make_record(result, diff=str(args.diff)))
    return 0


def _run_condition(args: argparse.Namespace, cases: list, cfg) -> None:
    for attr, field in (("provider", "provider"), ("model", "name"), ("timeout", "timeout_s"),
                        ("reasoning_effort", "reasoning_effort")):
        if getattr(args, attr):
            setattr(cfg.model, field, getattr(args, attr))
    if args.shard:
        k, n = (int(x) for x in args.shard.split("/"))
        cases = cases[k - 1::n]
    exec_map = json.loads(Path(args.exec_map).read_text(encoding="utf-8")) if args.exec_map else None
    repo_map = json.loads(Path(args.repo_map).read_text(encoding="utf-8")) if getattr(args, "repo_map", None) else None
    cfg.model = tune_model(cfg.model, CONDITIONS[args.condition])
    run_llm_condition(cases, cfg, make_provider(cfg.model), args.condition, args.runs, args.out, exec_map=exec_map,
                      repo_map=repo_map)


def cmd_eval(args: argparse.Namespace) -> int:
    if args.eval_cmd == "make-diff":
        sys.stdout.write(make_diff(args.before, args.after))
        return 0
    if args.eval_cmd == "agreement":
        print(json.dumps(judge_agreement(args.adjudications, args.human)))
        return 0

    cases = load_benchmark(args.bench, args.sets.split(",") if args.sets else None)
    if getattr(args, "only", None):
        keep = set(Path(args.only).read_text(encoding="utf-8").split())
        cases = [c for c in cases if c.id in keep]
    if getattr(args, "skip", None):
        drop = set(Path(args.skip).read_text(encoding="utf-8").split())
        cases = [c for c in cases if c.id not in drop]
    cfg = load_config(args.config)
    if args.eval_cmd == "baseline":
        run_baseline(cases, cfg, args.out)
    elif args.eval_cmd == "run":
        _run_condition(args, cases, cfg)
    elif args.eval_cmd == "judge":
        cfg.model.name = args.model
        n = run_judge(args.out, cases, make_provider(cfg.model), args.adjudications)
        print(f"judged {n} finding(s); verdicts in {args.adjudications}")
    elif args.eval_cmd == "score":
        s = summarise(args.out, cases, args.adjudications, args.tolerance, not args.lenient_category)
        if args.json:
            Path(args.json).write_text(json.dumps(s, indent=2), encoding="utf-8")
        print(summary_markdown(s))
        for k, v in s.get("mcnemar", {}).items():
            print(f"McNemar {k}: {v}")
        if args.dump_unmatched:
            tmpl = unmatched_template(args.out, cases, args.adjudications)
            dump = yaml.safe_dump(tmpl, sort_keys=True, allow_unicode=True)
            Path(args.dump_unmatched).write_text(dump, encoding="utf-8")
            print(f"wrote {sum(len(v) for v in tmpl.values())} unmatched finding(s) to {args.dump_unmatched}")
    return 0


def _add_eval_parser(sub) -> None:
    e = sub.add_parser("eval", help="evaluation harness")
    esub = e.add_subparsers(dest="eval_cmd", required=True)
    for name in ("baseline", "run", "judge", "score"):
        x = esub.add_parser(name)
        x.add_argument("--bench", required=True)
        x.add_argument("--sets", help="comma-separated, e.g. D1-test,D1-clean,D2")
        x.add_argument("--config")
        x.add_argument("--out", required=True, help="results JSON-lines file")
        x.add_argument("--only", help="file of case ids to keep, one per line")
        x.add_argument("--skip", help="file of case ids to leave out, one per line")
        if name == "run":
            x.add_argument("--condition", required=True, choices=sorted(CONDITIONS))
            x.add_argument("--runs", type=int, default=3)
            x.add_argument("--provider")
            x.add_argument("--model")
            x.add_argument("--timeout", type=float, help="seconds per model call")
            x.add_argument("--reasoning-effort", help="passed to OpenAI-compatible providers")
            x.add_argument("--shard", help="k/n: run every n-th case starting at case k")
            x.add_argument("--exec-map", help="JSON map of case id to {python, root} for witness execution")
            x.add_argument("--repo-map", help="JSON map of case id to a full checkout used as the repository")
        if name == "judge":
            x.add_argument("--adjudications", required=True)
            x.add_argument("--model", default="claude-sonnet-5-5")
        if name == "score":
            x.add_argument("--adjudications")
            x.add_argument("--tolerance", type=int, default=5)
            x.add_argument("--lenient-category", action="store_true")
            x.add_argument("--json", help="write full summary JSON here")
            x.add_argument("--dump-unmatched", help="write a YAML adjudication template of unmatched findings")
        x.set_defaults(func=cmd_eval)
    ag = esub.add_parser("agreement", help="Cohen's kappa between judge and human verdicts")
    ag.add_argument("--adjudications", required=True)
    ag.add_argument("--human", required=True)
    ag.set_defaults(func=cmd_eval)
    md = esub.add_parser("make-diff")
    md.add_argument("before")
    md.add_argument("after")
    md.set_defaults(func=cmd_eval)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reviewpilot", description="LLM-based pull request reviewer")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("action", help="run inside GitHub Actions")
    a.add_argument("--config", help="configuration file, read from the base commit (default .reviewpilot.yml)")
    a.add_argument("--results", help="append a JSON-lines record here")
    a.add_argument("--review-drafts", action="store_true", help="also review draft pull requests")
    a.add_argument("--fork-request", help="pull request reference written by the fork workflow (workflow_run only)")
    a.set_defaults(func=cmd_action)

    r = sub.add_parser("review", help="review a local diff",
                       epilog="Try it without an API key: git diff > change.diff && "
                              "reviewpilot review --diff change.diff --repo . --provider demo")
    r.add_argument("--diff", required=True, help="unified diff file, e.g. from: git diff > change.diff")
    r.add_argument("--repo", help="the repository after the change, for context and Semgrep (usually .)")
    r.add_argument("--title", help="pull request title to show the model")
    r.add_argument("--body", help="pull request description to show the model")
    r.add_argument("--config", help="configuration file (default: .reviewpilot.yml if present)")
    r.add_argument("--condition", choices=sorted(CONDITIONS), help="an evaluation condition's switches")
    r.add_argument("--provider", choices=["anthropic", "openai", "gemini", "ollama", "demo", "mock"],
                   help="model provider; demo needs no key and shows the comment format")
    r.add_argument("--model", help="model name, e.g. claude-haiku-5-5, gpt-5-mini, gpt-oss:20b")
    r.add_argument("--results", help="append a JSON-lines record of the review here")
    r.set_defaults(func=cmd_review)

    _add_eval_parser(sub)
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
