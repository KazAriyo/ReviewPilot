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
    GH[GitHub event] --> CLI[cli.py action]
    CLI -->|pull_request| R[pipeline.Reviewer]
    CLI -->|review comment reply| CV[converse.py]
    BENCH[benchmark case] --> RUN[eval/runner.py] --> R
    R --> D[diff.py + chunker.py]
    D --> U[review units]
    U --> CTX[context.py]
    U --> ST[static.py: Semgrep]
    CTX --> P[prompt.py]
    ST --> P
    P --> M[providers.py]
    M --> V[validate.py]
    V --> E[ensemble.py / escalation]
    E --> PR[pr_review.py]
    PR --> RES[ReviewResult]
    RES --> GHC[github_client.py: review + summary]
    RES --> REC[results.py: JSON lines]
```

## Modules

| Module | Responsibility |
|---|---|
| `cli.py` | Entry points: `action` (live reviews and replies), `review` (a local diff) and `eval` (baseline, run, judge, score, agreement). Reads the GitHub event, checks secrets, forks and drafts, and decides what to review. |
| `config.py` | Pydantic models for `.reviewpilot.yml`: model, features, thresholds, escalation, team rules. Also the evaluation conditions C0–C8 and C3e. A missing file gives the defaults. |
| `diff.py` | Parses a unified diff into `FilePatch` and `Hunk` objects with new-side line numbers, and the set of lines a comment may be placed on. |
| `chunker.py` | Splits patches into review units that fit the model's budget, keeping hunks of one file together. |
| `context.py` | `RepoIndex`: a syntax-tree index of the repository's Python files (definitions, imports, call sites, constants), built in one pass with a bounded tree cache. Builds the context for each unit: plain, rich (imports, constants, class outline, callers) or deep (used names, read attributes, class outlines). Also finds related tests and file history. |
| `static.py` | Runs Semgrep with the bundled rules (`rules/reviewpilot-python.yml`) and Pylint, and turns their output into `Finding` objects used as hints and as the C0 baseline. |
| `prompt.py` | Builds the system and user prompts. Every piece of text from the pull request or the repository is wrapped in `<<<UNTRUSTED label nonce>>>` fences with a random nonce, and fence markers inside the text are neutralised. |
| `providers.py` | One `complete(system, user)` interface over Anthropic, OpenAI-compatible APIs (OpenAI, Gemini, Ollama) and a mock. Retries, timeouts, token counts, cost from a dated price table, and `AccountError` for credit or key failures. |
| `validate.py` | Extracts JSON from model output and turns each item into a `Finding`: schema check, line positions inside the diff (with a small snap), thresholds, removal of links and @-mentions, secret redaction, clean one-click replacements. |
| `pipeline.py` | `Reviewer`: runs each unit through context, prompt, model and validation; optional verifier, agent tools, several merged samples, escalation to a stronger model, and the whole-pull-request pass. Collects usage, errors and dropped items in a `ReviewResult`. |
| `ensemble.py` | Merges findings from several samples by location and word overlap, and computes each merged finding's support. |
| `pr_review.py` | The whole-pull-request pass: signature changes and their callers outside the change, one prompt over the full diff, a walkthrough, cross-file findings and checked impacts. |
| `agent.py` | Optional read-only tools for the model (read a file, search a symbol, run Semgrep), used by condition C4. |
| `witness.py` | Optional witnesses: the model writes a test for each logic or security finding, which runs in a sandbox (no network, empty environment, temporary folder, time limit, separate user) to show the described behaviour. |
| `converse.py` | Answers replies in ReviewPilot comment threads: builds the prompt from the comment, the code and the thread, and parses the answer, an optional fix and a withdrawal. |
| `feedback.py` | Finds ReviewPilot comments the team voted down or that were withdrawn, shows them to the model and identifies similar new findings. |
| `github_client.py` | REST calls: diffs, comparisons between commits, review comments, replies, posting a review. Formats comments and the summary, splits findings into inline comments and summary notes, and suppresses repeats. |
| `models.py` | The data types: `Finding`, `ReviewResult`, `Usage` and their enums. |
| `results.py` | Writes and reads the JSON-lines run records used by the evaluation and the dashboard. |
| `eval/benchmark.py` | Loads benchmark cases (`case.yaml`, `change.diff`, `repo/`). |
| `eval/runner.py` | Runs a condition over a set of cases with repetitions, shards and optional full checkouts, and summarises results. |
| `eval/scoring.py` | The matching rule (same file, lines within 5, category, optional judge verdict) and per-case scores. |
| `eval/judge.py` | The LLM judge that confirms real-bug diagnoses, and its agreement with human labels. |

## One review, step by step

1. **Event.** `cli.cmd_action` reads the event and loads the configuration from the base commit. Fork pull requests (no secrets), drafts and other events are skipped
   with a log line. A reply event goes to `cmd_reply` instead.
2. **What to review.** The diff of the pull request is fetched. After a new push, if the last reviewed commit is an
   ancestor of the head, only the comparison between the two is reviewed, limited to files in the pull request.
3. **Units.** The diff is parsed and filtered by file type and ignore paths, then split into units.
4. **Static hints.** Semgrep runs once on the changed files; its findings are attached to the units they touch.
5. **Context.** For each unit, the repository index supplies definitions the change uses, constants, callers and,
   when switched on, related tests, file history and rejected comments from the team.
6. **Model.** The prompt goes to the configured provider, once or several times (`samples`). A doubtful or silent
   review can be repeated by the escalation model and merged.
7. **Validation.** Output that is not valid JSON, findings outside the diff, below the thresholds, or carrying links,
   mentions or secrets are dropped or cleaned; every dropped item is recorded with its reason.
8. **Whole pull request.** With `pr_pass`, one more call looks across files and writes the walkthrough.
9. **Posting.** Findings already posted are removed, the rest are split into inline comments and summary notes, and
   one review is posted with the `COMMENT` event. If GitHub refuses a comment position, the findings are listed in
   the summary instead.
10. **Record.** With `results-file`, the run is appended as one JSON line (findings, tokens, cost, time, errors).

## Trust boundaries

| Input | Trusted | Handling |
|---|---|---|
| `.reviewpilot.yml` at the pull request's base commit, read through the API | Yes | Custom rules are given to the model as instructions. The copy in the pull request itself is ignored, so a pull request cannot change its own rules, model or endpoint |
| Pull-request title, description and code | No | Fenced with a nonce; the model is told never to follow it; attempts are reported as security findings |
| Repository code used as context, tests, history | No | Fenced as untrusted |
| Replies and earlier comments | No | Fenced; replies answered only for owners, members and collaborators |
| Model output | No | Parsed as data only; positions checked against the diff; links, mentions and secrets removed |

The workflow uses the `pull_request` trigger, `contents: read` and `pull-requests: write`, pinned actions and
`persist-credentials: false`. ReviewPilot never approves, requests changes, pushes or merges. Pull-request code is
never run, except by witnesses, which require a separate unprivileged user.

## Extending ReviewPilot

- **A model provider.** Add a class with `name` and `complete(system, user) -> Completion` to `providers.py`,
  register it in `make_provider`, add its key name to `KEY_ENV` and its prices to the price table.
- **A feature switch.** Add the field to `Features` in `config.py`, use it in `pipeline.py`, add a test, and add a
  condition to `CONDITIONS` if it is to be evaluated.
- **A static rule.** Add it to `reviewpilot/rules/reviewpilot-python.yml`; it becomes a hint and part of the C0
  baseline.
- **A benchmark case.** Seeded cases are written in `benchmark/seeded_cases.py` and built with
  `benchmark/build_seeded.py`; real bugs are imported with `benchmark/import_recent.py`. The format is in
  `benchmark/README.md`.

## Evaluation harness

`reviewpilot eval run` reviews a set of cases under a condition and appends records; `eval baseline` runs C0;
`eval judge` confirms real-bug matches; `eval score` prints precision, recall and F1 with confidence intervals. The
`Evaluate` workflow runs a plan of models and conditions in parallel shards on GitHub runners, including local
models through Ollama, and `archive.yml` copies a run's results to the `results` branch. Pre-registered analyses are
in `analysis/` and their pre-registrations in `docs/`.

## Tests and quality checks

`tests/` holds unit and end-to-end tests: the diff parser, validation, prompts, providers with mocked HTTP, the
pipeline with a mock model, the Action end to end with a fake GitHub client, the sandbox, scoring and the
dashboard. CI (`.github/workflows/ci.yml`) runs every test with a coverage floor of 80% and Pylint with a floor of
10/10 on every push. To run them locally:

```bash
pip install -e ".[analysis,dev,dashboard,research]"
python benchmark/build_examples.py
python -m pytest --cov=reviewpilot
python -m pylint reviewpilot dashboard/app.py tests benchmark/*.py analysis/*.py
```
