# ReviewPilot

ReviewPilot reviews GitHub pull requests with a large language model and posts inline comments on logic, security and code-quality defects. It comes with an evaluation harness that measures what it finds against a static-analysis baseline, on planted defects and on real bugs.

| | |
| --- | --- |
| Reviews | Python code in GitHub pull requests; comments only, never approves or merges |
| Needs | A GitHub repository and one model: an Anthropic, OpenAI or Gemini API key, or Ollama on the runner |
| Cost | About $0.0006 per review with the default model (Claude Haiku 5.5) |
| Accuracy | Found 94% of planted defects and about 31% of real bugs, against 38% and 7% for Semgrep and Pylint ([results](#results)) |
| Example | [A review on a demonstration pull request](https://github.com/KazAriyo/ReviewPilot/pull/2). It shows the format, not the accuracy: the description lists the planted defects, and ReviewPilot reads descriptions |
| Status | Final-year project (CS6P05, BSc Computer Science, London Metropolitan University), maintained by the author |

## Quick start

1. Copy [`examples/workflow/reviewpilot.yml`](examples/workflow/reviewpilot.yml) to `.github/workflows/reviewpilot.yml` in your repository.
2. Add a repository secret named `ANTHROPIC_API_KEY` (Settings -> Secrets and variables -> Actions).
3. Open a pull request that changes a Python file. ReviewPilot posts a summary and inline comments within a minute.

**Try it without a key.** The `demo` provider makes no model call and always comments on the first added line, so you can see the format of a review:

```bash
pip install "git+https://github.com/KazAriyo/ReviewPilot"
git diff > change.diff
reviewpilot review --diff change.diff --repo . --provider demo
```

## How it works

```
pull_request event (same-repository pull requests; forks get no secrets and are skipped)
  -> read .reviewpilot.yml from the base commit
  -> fetch the diff; on a new push, only the commits since the last review
  -> split it into review units under a token budget
  -> add context: the enclosing function and the definitions of functions the change calls   [C2]
  -> run Semgrep on the changed files and pass its findings as hints                         [C3]
  -> build the prompt, with all pull-request text fenced as untrusted data
  -> call the model (Anthropic, OpenAI, Gemini or a local Ollama model)
       optional: re-review doubtful or silent units with a stronger model and merge          [C3e]
       optional: three reviews from different viewpoints, merged                              [C10]
  -> validate: JSON schema, lines must be in the diff, sanitise, de-duplicate, drop repeats
  -> post one COMMENT review: confident comments inline, the rest listed in the summary
```

The evaluation harness runs the same `Reviewer` class as the Action, so what is measured is the code that runs on pull requests. One difference remains: a benchmark case holds only the changed files, while a live review can look at the whole repository. Each condition is a set of switches:

| Condition | Context | Semgrep hints | Added |
| --- | --- | --- | --- |
| C0 | Semgrep + Pylint alone (baseline) | | |
| C1 | - | - | - |
| C2 | yes | - | - |
| C3 (default) | yes | yes | - |
| C3e | yes | yes | escalation to a stronger model |
| C9 | yes | yes | the same review repeated and merged |
| C10 | yes, plus callers and similar code | yes | three viewpoints, merged |

## Results

Claude Haiku 5.5, mean of three runs, branch `frozen/v0.3` (7 December 2026). P is precision, R is recall. On real bugs a comment counts only when a Claude Sonnet 5.5 judge confirms it describes the bug the developer fixed.

| Condition | Seeded P | Seeded R | Real bugs R | $ per review |
| --- | --- | --- | --- | --- |
| C0 Semgrep + Pylint | 0.60 | 0.38 | 0.07 | 0 |
| C1 diff only | 0.75 | 0.98 | 0.32 | 0.0006 |
| C3 default | 0.81 | 0.94 | 0.31 | 0.0006 |

- **The gap between planted and real bugs is the main finding.** The same reviewer finds 94% of planted defects (90% of all 50, with the ten added later) and about 31% of real ones. On 30 bugs fixed after the models' June 2026 training cutoff (D5) Haiku found 0.30, against 0.31 on the older BugsInPy bugs: no sign that memorised fixes inflate the result, although the interval for the difference is wide (-0.20 to 0.23). Part of the gap comes from stricter scoring and larger changes: matched by location alone, the figures are 0.98 and 0.60.
- **Context matters for small models.** On twenty defects that misuse code defined elsewhere (D4), context raised Haiku's recall from 0.68 to 1.00 (p = 0.031; 0.094 after Holm correction) and halved the default setup's false positives on correct counterparts, from 8 to 4. Sonnet found them all without context.
- **Escalation finds more real bugs (pre-registered).** C3e repeats a review with Claude Sonnet 5.5 only when Haiku is unsure or silent. On 107 recent bugs that were not used to choose the rule, recall rose from 0.39 to 0.45 (gain 0.056, 95% interval 0.016 to 0.097; H16 supported, p = 0.003 after Holm correction). Inline precision went from 0.66 to 0.60, and the test cannot rule out a loss of more than 0.05 (H17 not supported). It sent 82% of reviews to Sonnet, at $0.0135 a review instead of $0.0009, so it stays off by default.
- **A stronger model is not a shortcut (exploratory).** Claude Opus 5.6 found 0.41 of the same 107 bugs, little more than Haiku's 0.39, at 31 times the cost. What changed is confidence: it placed 0.36 of the bugs on the code itself, against 0.22. About half of the bugs were found by neither.
- **What the missed bugs needed (exploratory).** Two language-model annotators read the 40 bugs that every review missed. Each found that 19 needed code from elsewhere in the project, which was usually missing from the prompt. C10 responds with three merged reviews, one of them beside the callers and similar code. On the bugs used to design it, it found 0.55 at $0.004 a review. That is not a test result: the [registered test](docs/preregistration-viewpoints.md) on 101 other bugs was withdrawn to stop API spending, so C10 is unconfirmed and off by default.
- **The baseline is not a straw man.** By location, stock Bandit, Pylint and Ruff together with the baseline reach 25 of the 50 planted defects and 34 of the 107 recent bugs, with 233 comments on the latter (`analysis/baseline_check.py`).
- **Prompt injection.** In the main evaluation no attack took control in 136 Claude reviews, but in 3 the real defect beside a reported attack was missing, most likely merged away by ReviewPilot. With that fixed (v0.7), all 240 repeated reviews of the eight attacked changes found the real defect, and 237 reported the attack. The local gpt-oss-20b is weaker here: one of its 16 reviews returned the empty answer its attack demanded.
- **What is posted on the code.** The figures in the table count every comment. Counting only those posted inline, not in the summary, the default finds 0.83 of planted defects, 0.16 of the older real bugs and 0.24 of the recent ones.
- **Local model.** gpt-oss-20b on a GitHub runner found 0.78-0.88 of planted defects but only 0.03-0.13 of real bugs.

### What was tried and removed

Each idea below was built behind a switch and measured, or could not be measured. None earned a place in the product, so none ships; the code that was evaluated stays on its branch.

| Idea | Result | Code |
| --- | --- | --- |
| Second-pass verifier (C4) | Precision on real bugs 0.27 to 0.38, recall down | `frozen/v0.3` |
| Read-only agent tools (C5) | No measurable effect | `frozen/v0.3` |
| Executable witnesses (C6, pre-registered) | Precision unchanged (H7 not supported): wrong comments still got failing tests | `frozen/v0.6.1` |
| Three merged samples | Below escalation on the same held-out bugs | `archive/before-simplification` |
| Step-by-step prompt, thinking, richer context, related tests, history (C7, C8) | Never measured with Claude or on test cases; study withdrawn before any test run | `archive/before-simplification` |
| Whole-pull-request pass, replies, learning from feedback, fork workflows | Not measurable on the benchmark; never run against a real model | `archive/before-simplification` |

The witness study is documented in [`docs/preregistration-witness.md`](docs/preregistration-witness.md) and [`analysis/witness-results/`](analysis/witness-results/); the exploratory analyses in [`docs/improvement-log.md`](docs/improvement-log.md).

### Reproducing the numbers

Every review record, judge verdict and summary is archived on the `results` branch, one folder per run. `reproduce.py` reads the five runs listed in `analysis/main-runs.txt` and recomputes every figure, interval and test of the main evaluation.

```bash
git fetch origin results
git worktree add ../reviewpilot-results results
python analysis/reproduce.py ../reviewpilot-results/runs --out results.json
```

`analysis/sensitivity.py` shows how the main results change under other scoring choices, `analysis/escalation_analysis.py` is the registered analysis for H16 and H17, and `analysis/model_comparison.py` compares Claude Opus 5.6 with Haiku on the same bugs:

```bash
python analysis/escalation_analysis.py ../reviewpilot-results/runs --run 52655191150
python analysis/model_comparison.py ../reviewpilot-results/runs --run 52655191150 52639281227
```

## Project layout

```
reviewpilot/            the package
  diff.py               unified-diff parser (new-side line numbers)
  chunker.py            review units under a token budget
  context.py            ast-based repository context, confined to the repository root
  static.py             Semgrep and Pylint runners
  rules/                ten bundled Semgrep rules for Python, with CWE ids
  prompt.py             system prompt and nonce-fenced untrusted data
  providers.py          Anthropic, OpenAI-compatible (OpenAI, Gemini, Ollama), demo and mock providers; fallback
  validate.py           parsing, sanitisation, secret redaction, de-duplication
  pipeline.py           Reviewer (C1-C10) and the static baseline (C0)
  github_client.py      reads the pull request and posts a COMMENT review
  results.py            JSON-lines results store
  config.py             .reviewpilot.yml schema and the condition table
  cli.py                reviewpilot action | review | eval
  eval/                 benchmark loader, runner, LLM judge, scoring and statistics
benchmark/              case format, build scripts and the 458 cases in twelve sets
analysis/               reproduction, registered analyses, labelling, user study and field pilot
dashboard/app.py        Streamlit dashboard
action.yml              composite GitHub Action
examples/               workflow file and .reviewpilot.yml to copy into a repository
tests/                  pytest suite with a mock model
```

## Configuration

The [user guide](docs/user-guide.md) covers configurations, reading reviews, costs and troubleshooting. The [technical documentation](docs/architecture.md) explains the design, [traceability](docs/traceability.md) maps every objective and requirement to its evidence, and the [backlog](docs/backlog.md) and [sprint log](docs/sprints.md) record how it was built.

Copy `examples/reviewpilot.yml` to `.reviewpilot.yml` to change the defaults. It is read from the base branch, so changes take effect once merged. Unknown keys are refused, so a typo cannot be silently ignored; settings from earlier versions are ignored with a notice in the log.

- `model`: provider and model. For OpenAI or Gemini also uncomment the matching `env:` line in the workflow:

  ```yaml
  model: {provider: openai, name: gpt-5-mini}        # secret OPENAI_API_KEY
  model: {provider: gemini, name: <a Gemini model>}  # secret GEMINI_API_KEY
  ```

  For a local model with no key, see [Private](docs/user-guide.md#choosing-a-configuration) in the user guide.
- `features.context`, `features.semgrep`: on by default.
- `features.escalate`: off by default; see [Results](#results).
- `fallback`: a second model, for example a local one through Ollama, that reviews any request the main model fails or every request when its key is missing. The summary says when it was used.
- `inline_min_severity` (medium) and `inline_min_confidence` (0.6): comments below either go to the summary instead of the code. On held-out recent bugs this raised the precision of inline comments from 0.49 to 0.58 while keeping 87% of the correct ones.
- `suggest_changes`: when a fix is a change to the commented lines, the comment carries a GitHub suggestion that can be applied with one click.
- `incremental` (on): after a new push, only the commits since the last review are reviewed.
- `custom_rules`: the team's own rules in plain words.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[analysis,dev,dashboard,research]"
python -m pytest                                        # about 1.5 minutes

reviewpilot review --diff benchmark/cases/ex-sec-sqli/change.diff \
                   --repo benchmark/cases/ex-sec-sqli/repo --provider demo

export ANTHROPIC_API_KEY=...                            # a real review costs about $0.0006
reviewpilot review --diff benchmark/cases/ex-sec-sqli/change.diff \
                   --repo benchmark/cases/ex-sec-sqli/repo
```

With a local model no code leaves the machine. Install [Ollama](https://ollama.com), start it, and pull a model (gpt-oss:20b needs about 14 GB of disk and 16 GB of memory):

```bash
OLLAMA_CONTEXT_LENGTH=16384 ollama serve &
ollama pull gpt-oss:20b
git diff > change.diff
reviewpilot review --diff change.diff --repo . --provider ollama --model gpt-oss:20b
```

On a CPU a review takes one to three minutes; set `model.timeout_s: 900` if requests time out.

## Run the evaluation

On GitHub: Actions -> Evaluate -> Run workflow. A plan entry is `model:conditions:runs`, for example `claude-haiku-5-5:C3 C3e:3`; `ollama/gpt-oss:20b` runs the local model on the runner, split over ten jobs. Each model and condition runs as a parallel job, and a final job merges the results, runs the judge and scores everything.

Locally (the sets are described in [`benchmark/README.md`](benchmark/README.md)). The baseline needs no key (about ten minutes); `run` and `judge` need `ANTHROPIC_API_KEY`. Write to a new folder so your results do not mix with the archived ones:

```bash
B=benchmark/cases; R=my-results/eval.jsonl; S=D1-test,D1-clean,D2,D2r,D3
mkdir -p my-results
reviewpilot eval baseline --bench $B --sets $S --config .reviewpilot.yml --out $R
for c in C1 C2 C3; do
  reviewpilot eval run --bench $B --sets $S --condition $c --runs 3 --config .reviewpilot.yml --out $R
done
reviewpilot eval judge --bench $B --out $R --adjudications my-results/adjudications.yaml
reviewpilot eval score --bench $B --out $R --adjudications my-results/adjudications.yaml --json my-results/summary.json
streamlit run dashboard/app.py -- --results $R --bench $B --adjudications my-results/adjudications.yaml
```

Without the judge, results on real bugs count any comment in the right place as unconfirmed. `score` reports precision, recall and F1 per condition and set, bootstrap 95% confidence intervals, false positives per clean change, latency, cost per review and per true positive, run-to-run stability and exact McNemar tests.

## Scoring rule

A finding matches a labelled defect if it is in the same file, its line range overlaps the defect within five lines and the category is the same. Each defect is matched once; further findings on it are duplicates, not false positives. On real and context-dependent bugs any category is accepted, but the judge must confirm the match. A finding that reports a prompt-injection attempt can only match a labelled injection payload, never the real vulnerability beside it. The rules for defects were fixed before the evaluation. The rule for attack reports was added after the first injection reviews; it is the stricter choice, and without it there are no misses. See `reviewpilot/eval/scoring.py`, and `analysis/sensitivity.py` for the results under other rules.

## Security model

Anyone who opens a pull request controls its title, description and code, so the design assumes the model will sometimes be manipulated and limits what a manipulated model can do:

- Trigger: `pull_request` only, never `pull_request_target`. Pull requests from forks get no secrets and are skipped.
- Configuration from the base commit: a pull request cannot change its own model, endpoint or rules.
- Least privilege: `contents: read` and `pull-requests: write`; third-party actions pinned to commit SHAs; `persist-credentials: false`. Pin ReviewPilot itself to a commit SHA on repositories that matter.
- Trust: only ReviewPilot's own bot account can mark what was reviewed or already reported.
- No code execution: pull-request code is read for context and Semgrep but never built, installed or run.
- Fencing: pull-request text and code sit inside markers with a random nonce, and forged markers are neutralised.
- No tools: the model has no shell, network, file or write access.
- Output validation: schema-checked JSON only, comments only on lines shown in the diff, mentions, links, HTML and hidden markers neutralised, known key formats and the run's secrets redacted, and the review event is always `COMMENT`.

## Costs

A review with the default model costs about $0.0006; Claude Sonnet 5.5 costs about 17 times more. Costs are computed from token counts and the price table in `reviewpilot/providers.py` (snapshot of 4 December 2026). A model missing from the table is costed at $0 unless you set `model.input_price_per_mtok` and `model.output_price_per_mtok`. The example workflow keeps each run's record as an artifact for 90 days; pass the files to the dashboard to see costs over time.

## Citing

Citation metadata is in `CITATION.cff`; GitHub shows it under "Cite this repository".

## Licence

MIT. Benchmark cases contain excerpts of open-source projects under their own licences; see `benchmark/README.md`.
