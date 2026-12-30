# ReviewPilot technical documentation

This document is for developers who want to understand, change or extend ReviewPilot. How to install and use it is
in the [user guide](user-guide.md); how it was evaluated is in the README and the other files in `docs/`.

## Overview

ReviewPilot is a Python package (`reviewpilot/`) run as a composite GitHub Action (`action.yml`). The same review
code serves two callers: the Action, which reviews live pull requests, and the evaluation harness, which reviews
benchmark cases. Nothing in the review path knows which caller it is serving, so what is measured is what runs on
pull requests.

```mermaid
flowchart LR
    GH[pull_request event] --> CLI[cli.py action]
    CLI --> R[pipeline.Reviewer]
    BENCH[benchmark case] --> RUN[eval/runner.py] --> R
    R --> D[diff.py + chunker.py]
    D --> U[review units]
    U --> CTX[context.py]
    U --> ST[static.py: Semgrep]
    CTX --> P[prompt.py]
    ST --> P
    P --> M[providers.py]
    M --> V[validate.py]
    V -->|doubtful or silent, if escalate| M
    V --> RES[ReviewResult]
    RES --> GHC[github_client.py: review + summary]
    RES --> REC[results.py: JSON lines]
```

## Modules

| Module | Responsibility |
|---|---|
| `cli.py` | Entry points: `action` (live reviews), `review` (a local diff) and `eval` (baseline, run, judge, score, agreement). Reads the GitHub event, skips forks and drafts, loads the configuration from the base commit, checks keys and decides what to review. |
| `config.py` | Pydantic models for `.reviewpilot.yml`: model, escalation model, fallback, five feature switches, thresholds and team rules. Unknown keys are refused; settings from earlier versions are dropped with a notice. Also the evaluation conditions C1, C2, C3, C3e, C9 and C10. |
| `diff.py` | Parses a unified diff into `FilePatch` and `Hunk` objects with new-side line numbers, and the set of lines a comment may be placed on. |
| `chunker.py` | Splits patches into review units that fit the model's budget, keeping hunks of one file together. |
| `context.py` | `RepoIndex`: a syntax-tree index of the repository's Python files, built in one pass with a bounded tree cache. `build_context` adds the enclosing definition of each changed line and the definitions of functions the change calls, within a token budget. `build_neighbours` adds callers, other versions of a method, similar functions and other uses of rare names for the second viewpoint. Files outside the repository root, links pointing outside it and secret files are never read. |
| `static.py` | Runs Semgrep with the bundled rules (`rules/reviewpilot-python.yml`) and Pylint, and turns their output into `Finding` objects: Semgrep's as hints, both as the C0 baseline. |
| `prompt.py` | Builds the system and user prompts. Every piece of text from the pull request or the repository is wrapped in `<<<UNTRUSTED label nonce>>>` fences with a random nonce, and fence markers inside the text are neutralised. |
| `providers.py` | One `complete(system, user)` interface over Anthropic, OpenAI-compatible APIs (OpenAI, Gemini, Ollama), a keyless demo and a mock. Retries, timeouts, token counts, cost from a dated price table, `AccountError` for credit or key failures, and `FallbackProvider`. |
| `validate.py` | Extracts JSON from model output and turns each item into a `Finding`: schema check, line positions inside the diff (partial spans clamped), thresholds, removal of links, mentions and HTML, secret redaction, clean one-click replacements, de-duplication. |
| `pipeline.py` | `Reviewer`: runs each unit through context, prompt, model and validation, and with `escalate` repeats a unit with the escalation model when a finding is below 0.6 confidence or the review is silent on at least four added code lines, merging both. Collects usage, errors and dropped items in a `ReviewResult`. Also `static_baseline` (C0). |
| `github_client.py` | REST calls: diffs, comparisons between commits, files at a commit, earlier reviews, posting a review. Formats comments and the summary, splits findings into inline comments and summary notes, and suppresses repeats. Only the Action's own bot account counts as ReviewPilot. |
| `models.py` | The data types: `Finding`, `ReviewResult`, `Usage` and their enums. |
| `results.py` | Writes and reads the JSON-lines run records used by the evaluation and the dashboard. |
| `eval/benchmark.py` | Loads benchmark cases (`case.yaml`, `change.diff`, `repo/`). |
| `eval/runner.py` | Runs a condition over a set of cases with repetitions, shards and optional full checkouts, and summarises results. |
| `eval/scoring.py` | The matching rule (same file, lines within 5, category, optional judge verdict), per-case scores and the statistics. |
| `eval/judge.py` | The LLM judge that confirms real-bug diagnoses, and its agreement with human labels. |

## One review, step by step

1. **Event.** `cli.cmd_action` reads the event. Other events, fork pull requests (no secrets) and drafts are
   skipped with a log line. The configuration is read from the base commit through the API.
2. **What to review.** The diff of the pull request is fetched. After a new push, if ReviewPilot's last review
   carries a head marker, only the comparison from that commit to the new head is reviewed, limited to files in the
   pull request and to lines still in its diff.
3. **Units.** The diff is parsed and filtered by file type and ignore paths, then split into units. Oversized units,
   and units past the sixtieth, are skipped and named in the summary.
4. **Static hints.** Semgrep runs once on the changed files; its findings are attached to the units they touch.
5. **Context.** For each unit, the repository index supplies the enclosing definition and the definitions of called
   functions, read from the pull request's head.
6. **Model.** The prompt goes to the configured provider. With `escalate`, a doubtful or silent unit goes to the
   escalation model too and the two reviews are merged. If that model cannot be reached, the first review is kept
   and the summary says so. With `viewpoints` or `repeat`, several reviews run in parallel and are merged, and a comment
   goes on the code only if two of them made it. An answer that cannot be read is reported as unread, not as a clean review.
7. **Validation.** Findings must fall on lines shown in the diff (added lines, or the few unchanged lines around
   them). Output that is not valid JSON, findings elsewhere or below the thresholds, and links,
   mentions or secrets are dropped or cleaned; every dropped item is recorded with its reason.
8. **Posting.** Findings already posted are removed, the rest are split into inline comments and summary notes, and
   one review is posted with the `COMMENT` event and a head marker. If GitHub refuses a comment position, the findings
   are listed in the summary instead.
9. **Record.** With `results-file`, the run is appended as one JSON line (findings, tokens, cost, time, errors).

## Trust boundaries

| Input | Trusted | Handling |
|---|---|---|
| `.reviewpilot.yml` at the pull request's base commit, read through the API | Yes | Custom rules are given to the model as instructions. The copy in the pull request itself is ignored, so a pull request cannot change its own rules, model or endpoint |
| Pull-request title, description and code | No | Fenced with a nonce; the model is told never to follow it; attempts are reported as security findings |
| Repository code used as context | No | Fenced as untrusted |
| Earlier reviews and comments | Only ReviewPilot's own | Head markers and repeat checks accept only the Action's own bot account |
| Model output | No | Parsed as data only; positions checked against the diff; links, mentions, HTML and secrets removed |

The workflow uses the `pull_request` trigger, `contents: read` and `pull-requests: write`, pinned actions and
`persist-credentials: false`. ReviewPilot never approves, requests changes, pushes or merges, and never runs
pull-request code.

## Extending ReviewPilot

- **A model provider.** Add a class with `name` and `complete(system, user) -> Completion` to `providers.py`,
  register it in `make_provider`, add its key name to `KEY_ENV` and its prices to the price table.
- **A feature switch.** Add the field to `Features` in `config.py`, use it in `pipeline.py`, add a test, and add a
  condition to `CONDITIONS` so it can be evaluated before it is switched on by default.
- **A static rule.** Add it to `reviewpilot/rules/reviewpilot-python.yml`; it becomes a hint and part of the C0
  baseline.
- **A benchmark case.** Seeded cases are written in `benchmark/seeded_cases.py` and built with
  `benchmark/build_seeded.py`; real bugs are imported with `benchmark/import_recent.py`. The format is in
  `benchmark/README.md`.

## Evaluation harness

`reviewpilot eval run` reviews a set of cases under a condition and appends records; `eval baseline` runs C0;
`eval judge` confirms real-bug matches; `eval score` prints precision, recall and F1 with confidence intervals. The
`Evaluate` workflow runs a plan of models and conditions in parallel shards on GitHub runners, including local
models through Ollama, and `archive.yml` copies a run's results to the `results` branch. `analysis/reproduce.py`
recomputes the main evaluation from the archive; `analysis/escalation_analysis.py` is the registered analysis for
H16 and H17, and `analysis/model_comparison.py` compares Claude Opus 5.6 with the default on the same bugs. A run can be
scored again with `reuse_run`, which keeps its reviews and verdicts and judges only what is missing.

Conditions that were evaluated and then removed from the product (verifier C4, agent tools C5, witnesses C6) are
on the branches `frozen/v0.3` and `frozen/v0.6.1`, where they ran. Features that were built but never measured are
on `archive/before-simplification`.

## Tests and quality checks

`tests/` holds unit and end-to-end tests: the diff parser, validation, prompts, providers with mocked HTTP, the
pipeline with a mock model, escalation and fallback, the Action end to end with a fake GitHub client, security
regressions, scoring and the dashboard. CI (`.github/workflows/ci.yml`) runs every test with a coverage floor of 80%
and Pylint with a floor of 10/10 on every push. To run them locally:

```bash
pip install -e ".[analysis,dev,dashboard,research]"
python benchmark/build_examples.py
python -m pytest --cov=reviewpilot
python -m pylint reviewpilot dashboard/app.py tests benchmark/*.py analysis/*.py
```
