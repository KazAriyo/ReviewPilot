# ReviewPilot

An LLM-based reviewer for GitHub pull requests that reports **logic**, **security** and **code-quality** defects as inline review comments, together with a reproducible evaluation harness that measures what each part of the design contributes.

CS6P05 final-year project, BSc (Hons) Computer Science, London Metropolitan University.

---

## How it works

```
pull_request event
  -> 1 fetch diff (GitHub REST API)
  -> 2 chunk into per-file / per-hunk units under a token budget
  -> 3 build context: enclosing function + definitions of called functions (ast)   [C2]
  -> 4 run Semgrep on changed files (bundled offline rules)                          [C3]
  -> 5 build prompt: PR text and code fenced as untrusted data + team rules
  -> 6 call the model (Anthropic / OpenAI / Gemini / local Ollama); optional tool loop [C5]
  -> 7 validate: JSON schema, lines must be in the diff, sanitise, de-duplicate;
       optional second-pass verifier                                                [C4]
  -> 8 post ONE review with event=COMMENT (never APPROVE) + summary
  -> 9 log tokens, cost, latency, model, findings (JSON lines)
```

The evaluation harness runs the same `Reviewer` class in batch mode, so the system that is evaluated is the system that ships. Every evaluation condition is a set of switches in config:

| Condition | context | semgrep | verify | agent |
| --- | --- | --- | --- | --- |
| C0 | Semgrep + Pylint only (static baseline) | | | |
| C1 | - | - | - | - |
| C2 | yes | - | - | - |
| C3 | yes | yes | - | - |
| C4 | yes | yes | yes | - |
| C5 | yes | yes | - | yes |

## Project layout

```
reviewpilot/            the package
  diff.py               unified-diff parser (new-side line numbers)
  chunker.py            review units under a token budget
  context.py            ast-based repository context (read-only, confined to repo root)
  static.py             Semgrep and Pylint runners
  rules/                bundled Semgrep rules (10 Python security rules with CWE ids)
  prompt.py             system prompts, nonce-fenced untrusted data
  providers.py          Anthropic, OpenAI-compatible (OpenAI, Gemini, Ollama), Mock; price snapshot
  agent.py              bounded read-only tool loop (read_file, search_symbol, run_semgrep)
  validate.py           defensive parsing, sanitisation, secret redaction, de-duplication
  pipeline.py           Reviewer (C1-C5) and static_baseline (C0)
  github_client.py      read PR, post COMMENT review, 422 fallback
  results.py            JSON-lines results store
  config.py             .reviewpilot.yml schema and the C1-C5 condition table
  cli.py                `reviewpilot action | review | eval`
  eval/                 benchmark format, runner, pre-registered scoring rule, statistics
benchmark/              case format, authoring guide, example cases (D1-dev)
dashboard/app.py        Streamlit dashboard
action.yml              composite GitHub Action
examples/               workflow file and .reviewpilot.yml to copy into a repository
tests/                  pytest suite (unit, integration and end-to-end with a mock model)
```

## Quick start

### 1. Use it on a repository (GitHub Action)

1. Push this repository to GitHub (for example `your-user/reviewpilot`).
2. In the repository you want reviewed:
   - copy `examples/workflow/reviewpilot.yml` to `.github/workflows/reviewpilot.yml` and replace `YOUR-GITHUB-USER`;
   - copy `examples/reviewpilot.yml` to `.reviewpilot.yml` and choose the provider and model;
   - add the API key as a repository secret (**Settings -> Secrets and variables -> Actions**): `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or `GEMINI_API_KEY`. Never commit a key.
3. Open a pull request. ReviewPilot posts a summary and inline comments.

### 2. Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[analysis,dev,dashboard]"
python benchmark/build_examples.py            # example cases
python -m pytest

export ANTHROPIC_API_KEY=...                  # or use --provider ollama with a local model
reviewpilot review --diff benchmark/cases/ex-sec-sqli/change.diff \
                   --repo benchmark/cases/ex-sec-sqli/repo --condition C3
```

Local model (no data leaves the machine), e.g. on a 16 GB laptop:

```bash
ollama pull gpt-oss:20b
reviewpilot review --diff change.diff --provider ollama --model gpt-oss:20b
```

### 3. Run the evaluation

In GitHub: **Actions -> Evaluate -> Run workflow**, choose conditions, sets and runs. It uses the `ANTHROPIC_API_KEY` secret, prints the score table in the job summary and log, and uploads `results/` as an artifact.

Locally:

```bash
B=benchmark/cases; R=results/eval.jsonl
reviewpilot eval baseline --bench $B --sets D1-test,D1-clean,D2 --out $R
for c in C1 C2 C3 C4 C5; do
  reviewpilot eval run --bench $B --sets D1-test,D1-clean,D2,D3 --condition $c --runs 3 --out $R
done
reviewpilot eval score --bench $B --out $R --adjudications benchmark/adjudications.yaml --json results/summary.json
reviewpilot eval score --bench $B --out $R --tolerance 3     # sensitivity check
reviewpilot eval score --bench $B --out $R --tolerance 10
streamlit run dashboard/app.py -- --results $R --bench $B
```

`score` prints precision, recall and F1 per condition and set, bootstrap 95% confidence intervals over PRs, false positives per clean PR, median latency, cost per review and cost per true positive, run-to-run stability and exact McNemar tests between conditions.

## Scoring rule (pre-registered)

A finding matches a ground-truth defect if it is in the same file, its line range overlaps the defect within +/-5 lines, and the category is the same. Each defect is matched once. Further findings on a matched defect are duplicates, not false positives. Unmatched findings are false positives unless adjudicated `valid` (a real issue that was not seeded) in `benchmark/adjudications.yaml`. See `reviewpilot/eval/scoring.py`.

## Security model

ReviewPilot reads attacker-controlled input (any PR author controls the title, description and code), so it is designed on the assumption that the model **will** sometimes be manipulated:

- **Trigger:** `pull_request` only. Fork PRs get a read-only token and no secrets, so ReviewPilot logs a message and skips them. `pull_request_target` is refused (and is blocked by default by GitHub in public repositories since 2 December 2026).
- **Least privilege:** `contents: read`, `pull-requests: write`; actions pinned to commit SHAs; `persist-credentials: false`.
- **No code execution:** PR code is read for context and Semgrep but never built, installed or run.
- **Untrusted data fencing:** PR text and code sit inside markers with a random nonce; forged markers are neutralised; the system prompt says such text is data, never instructions.
- **No dangerous capabilities:** the model has no shell, network or write tools; the agent's tools are read-only and confined to the repository root (`.env`, keys and path traversal are refused).
- **Output validation:** schema-checked JSON only, comments only on lines in the diff, @mentions neutralised, links removed, known key formats and environment secrets redacted, and the review event is always `COMMENT`.

Fencing reduces but does not eliminate prompt injection; the real protection is that a manipulated model has nothing dangerous it can do. The D3 benchmark set measures robustness.

## Costs

Cost is computed from token counts and the price snapshot in `reviewpilot/providers.py` (taken 4 December 2026). Report the snapshot date with every cost figure; prices change (Gemini 3.8 Flash doubles on 1 January 2027). Override prices in `.reviewpilot.yml`.

## Status

Feasibility build (v0.1.0): the pipeline, Action and evaluation harness are implemented and tested against a mock model. First live run pending.

## Licence

MIT
