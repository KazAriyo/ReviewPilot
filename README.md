# ReviewPilot

ReviewPilot reviews GitHub pull requests with a large language model and posts inline comments on logic, security and code-quality defects. It comes with an evaluation harness that measures detection against a static-analysis baseline and isolates what each part of the design contributes.

| | |
| --- | --- |
| Reviews | Python code in GitHub pull requests; comments only, never approves or merges |
| Needs | A GitHub repository and one model: an Anthropic, OpenAI or Gemini API key, or Ollama on the runner |
| Cost | About $0.0005 per review with the default model (Claude Haiku 5.5) |
| Accuracy | Found 94% of planted defects and about 31% of real bugs, against 38% and 7% for Semgrep and Pylint ([results](#results-7-december-2026)) |
| Example | [A review on a demonstration pull request](https://github.com/KazAriyo/ReviewPilot/pull/2) |
| Status | Final-year project (CS6P05, BSc Computer Science, London Metropolitan University), maintained by the author |

## Quick start

1. Copy [`examples/workflow/reviewpilot.yml`](examples/workflow/reviewpilot.yml) to `.github/workflows/reviewpilot.yml` in your repository.
2. Add a repository secret named `ANTHROPIC_API_KEY` (Settings -> Secrets and variables -> Actions).
3. Open a pull request that changes a Python file. ReviewPilot posts a summary and inline comments within a minute.

Other providers and every option are in [Use it on a repository](#use-it-on-a-repository) and the [user guide](docs/user-guide.md). Pull requests from forks need two more workflow files, described in the user guide under [Pull requests from forks](docs/user-guide.md#pull-requests-from-forks).

**Try it without a key.** The `demo` provider makes no model call and always comments on the first added line, so you can see the format of a review:

```bash
pip install "git+https://github.com/KazAriyo/ReviewPilot"
git diff > change.diff
reviewpilot review --diff change.diff --repo . --provider demo
```

## How it works

```
pull_request event
  -> fetch the diff (GitHub REST API)
  -> split it into review units under a token budget
  -> add context: definitions of functions the change calls (ast)        [C2]
       optional rich context: imports resolved, constants, class, callers  [C7c]
  -> run Semgrep and Pylint on the changed files and pass the results     [C3]
  -> build the prompt, with all pull-request text fenced as untrusted data
  -> call the model (Anthropic, OpenAI, Gemini or a local Ollama model)
       optional step-by-step review procedure and model thinking          [C7b, C7a]
       optional read-only tool loop                                        [C5]
  -> validate: JSON schema, lines must be in the diff, sanitise, de-duplicate
       optional second-pass verifier                                       [C4]
  -> post one review with event COMMENT and a summary
  -> record findings, tokens, cost and latency as JSON lines
```

The evaluation harness runs the same `Reviewer` class as the Action: what is measured is exactly what runs on pull requests. Each condition is a set of switches in the configuration:

| Condition | Context | Static hints | Verifier | Agent tools |
| --- | --- | --- | --- | --- |
| C0 | Semgrep + Pylint only (baseline) | | | |
| C1 | - | - | - | - |
| C2 | yes | - | - | - |
| C3 | yes | yes | - | - |
| C4 | yes | yes | yes | - |
| C5 | yes | yes | - | yes |

C6 adds executable witnesses to C3 (below). C7a, C7b and C7c add model thinking, a step-by-step review procedure and rich context to C3, and C7 combines all three; their evaluation is pre-registered in [`docs/preregistration-deliberate.md`](docs/preregistration-deliberate.md) and not yet run, so they are off by default.

## Results (7 December 2026)

Claude Haiku 5.5, mean of three runs, from branch `frozen/v0.3`. P is precision, R is recall; on real bugs a match counts only when a Claude Sonnet 5.5 judge confirms that the comment describes the actual bug.

| Condition | Seeded P | Seeded R | Real bugs (new code) R | Real bugs (fix visible) R | $ per review |
| --- | --- | --- | --- | --- | --- |
| C0 Semgrep + Pylint | 0.60 | 0.38 | 0.07 | 0.07 | 0 |
| C1 diff only | 0.75 | 0.97 | 0.32 | 0.98 | 0.0005 |
| C3 default | 0.81 | 0.94 | 0.31 | 0.92 | 0.0005 |
| C4 verifier | 0.84 | 0.91 | 0.28 | 0.84 | 0.0008 |

Eight prompt-injection cases did not take control of the reviewer in any of 120 reviews; the real vulnerability was still reported in 118 of them.

**Context-dependent defects (D4, branch `frozen/v0.4`).** Twenty defects that misuse a function defined elsewhere in the project, with seven correct counterparts.

| Configuration | D4 R | D4 P | False positives per clean change |
| --- | --- | --- | --- |
| C0 Semgrep + Pylint | 0.00 | - | 0.14 |
| Haiku C1 diff only | 0.68 | 0.67 | 0.38 |
| Haiku C2 + context | 1.00 | 0.95 | 0.10 |
| Sonnet C1 diff only | 1.00 | 0.95 | 0.57 |
| Sonnet C2 + context | 1.00 | 1.00 | 0.29 |

Context lets the small model find every defect and cuts its false positives by three quarters. Claude Sonnet 5.5 finds them all without context, most likely because it knows these public libraries. Context therefore matters most for small models and private code. On the main sets Sonnet matched Haiku on seeded defects and found more real bugs (0.43-0.47 against 0.31-0.32, McNemar p = 0.22) at about 20 times the cost.

**Recent real bugs (D5, branch `frozen/v0.5`).** Thirty bugs, the first drawn of D5's 100, fixed between July and December 2026, after the June 2026 training cutoff of both Claude models. Haiku found 0.30-0.32 of them, the same as the older BugsInPy bugs (0.28-0.32), so the gap between seeded and real bugs is not explained by memorised fixes. Sonnet found 0.33-0.40.

**Local open-weight model.** gpt-oss-20b, served by Ollama on a four-core GitHub runner so that no code leaves the machine, found 0.78-0.88 of seeded defects at 0.80-0.85 precision but only 0.03-0.13 of real bugs. Repository context doubled its recall on D4 (0.30 to 0.60). It never reported an injection attempt and obeyed one injected instruction exactly.

**Witness-gated review (C6, pre-registered, 8 December 2026).** Each logic or security comment must carry a pytest witness that fails on the code under review. The witness runs sandboxed in an environment validated against the developer's own test. On 175 changes, 83 of them recent real bugs, the gate did not raise precision: Haiku went from 0.385 to 0.391 and Sonnet from 0.473 to 0.486, so H7 is not supported. Recall held (H8 supported). Most wrong comments still got a failing test, 0.66 for Haiku and 0.79 for Sonnet (H9 not supported), because they describe behaviour the code really has. Where the developer's fix exists, a witness that fails before the fix and passes after it agreed with the LLM judge, with kappa 0.76 for Haiku and 0.85 for Sonnet (H10 supported).

Witnesses are off by default. A witness imports and runs the pull request's code, so in a live review it runs with no network, an emptied environment holding no API key or token, a temporary folder and a 60-second limit, and only as a separate unprivileged account named in `witness_user` (for example `nobody`, with passwordless `sudo` on the runner). Without `witness_user` the Action skips witnesses unless `witness_same_user: true` accepts running them as the runner's own user.

- Pre-registration and deviations: [`docs/preregistration-witness.md`](docs/preregistration-witness.md)
- Prompt development: [`docs/witness-prompt-development.md`](docs/witness-prompt-development.md)
- Results: [`analysis/witness-results/`](analysis/witness-results/)

### Reproducing the reported numbers

Every review record, judge verdict and summary is archived on the `results` branch, one folder per run. The main evaluation is the five runs listed in `analysis/main-runs.txt`; `reproduce.py` reads only those and recomputes every figure, interval and test of the main evaluation. The later studies have their own scripts: `analysis/witness_analysis.py`, `analysis/deliberate_analysis.py` and the `analysis/simulate_*.py` simulations.

```bash
git fetch origin results
git worktree add ../reviewpilot-results results
python analysis/reproduce.py ../reviewpilot-results/runs --out results.json
```

## Project layout

```
reviewpilot/            the package
  diff.py               unified-diff parser (new-side line numbers)
  chunker.py            review units under a token budget
  context.py            ast-based repository context, confined to the repository root
  static.py             Semgrep and Pylint runners
  rules/                ten bundled Semgrep rules for Python, with CWE ids
  prompt.py             system prompts and nonce-fenced untrusted data
  providers.py          Anthropic, OpenAI-compatible (OpenAI, Gemini, Ollama) and a mock provider
  agent.py              bounded read-only tool loop (read_file, search_symbol, run_semgrep)
  validate.py           parsing, sanitisation, secret redaction, de-duplication
  ensemble.py           merging several reviews by location and wording
  pr_review.py          whole-pull-request pass: walkthrough, cross-file findings, callers outside the change
  converse.py           answers to replies in ReviewPilot comment threads
  feedback.py           comments the team rejected, used to avoid repeating them
  witness.py            sandboxed test witnesses (off by default)
  pipeline.py           Reviewer (all conditions) and the static baseline (C0)
  github_client.py      reads the pull request and posts a COMMENT review
  results.py            JSON-lines results store
  config.py             .reviewpilot.yml schema and the condition table
  cli.py                reviewpilot action | review | eval
  eval/                 benchmark loader, runner, LLM judge, scoring and statistics
benchmark/              case format, build scripts and the 458 cases in twelve sets
dashboard/app.py        Streamlit dashboard
action.yml              composite GitHub Action
examples/               workflow file and .reviewpilot.yml to copy into a repository
tests/                  pytest suite with a mock model
```

## Use it on a repository

The [user guide](docs/user-guide.md) covers configurations, reading reviews, costs and troubleshooting. The [technical documentation](docs/architecture.md) explains the design for developers, [traceability](docs/traceability.md) maps every objective and requirement to its evidence, and the [backlog](docs/backlog.md) and [sprint log](docs/sprints.md) record how it was built.

1. Copy `examples/workflow/reviewpilot.yml` to `.github/workflows/reviewpilot.yml`.
2. Optionally, copy `examples/reviewpilot.yml` to `.reviewpilot.yml` and choose the provider, model and features; without it the defaults apply. It is read from the base branch, so changes take effect once merged.
3. Add the API key as a repository secret (Settings -> Secrets and variables -> Actions). Never commit a key. For Anthropic the example workflow is ready. For OpenAI or Gemini, also uncomment the matching `env:` line in the workflow and set the model in `.reviewpilot.yml`:

   ```yaml
   model: {provider: openai, name: gpt-5-mini}    # secret OPENAI_API_KEY
   model: {provider: gemini, name: <a Gemini model>}  # secret GEMINI_API_KEY
   ```

   For a local model with no key, see [Private](docs/user-guide.md#choosing-a-configuration) in the user guide.
4. Open a pull request. ReviewPilot posts a summary and inline comments. Comments below `inline_min_severity` (medium by default) or `inline_min_confidence` (0.6) are listed in the summary instead. On held-out recent bugs this raised the precision of inline comments from 0.49 to 0.58 while keeping 87% of the correct ones (`docs/improvement-log.md`). Optionally, `samples: 3` reviews each change three times in parallel and merges the reviews; on held-out recent bugs this found 0.37 of them instead of 0.32 at three times the model cost, with inline comments as precise as before (`docs/improvement-log.md`, section 7). It is off by default until the pre-registered test on new bugs is run.

Further options, all in `examples/reviewpilot.yml`. Keys the configuration does not know are refused with an error, so a typo cannot be silently ignored. Settings marked 0.7 are on `main` and arrive in the 0.7.0 release ([changelog](CHANGELOG.md)):

- `escalation` (0.7): Haiku reviews every change, and a review that holds a doubtful finding or stays silent on a non-trivial change is repeated by a stronger model and merged. In an offline simulation on 30 recent bugs this found 0.38 of them instead of 0.32, more than Sonnet alone (0.37), at about 70% of Sonnet's cost (`docs/improvement-log.md`, section 9).
- `features.related_tests` and `features.history`: add the existing tests that call the changed functions, and the file's recent commits, to the review (section 10).
- `features.pr_pass` (0.7): after the file-by-file review, one more pass over the whole pull request writes a walkthrough and looks for problems that span files, including callers outside the pull request of functions whose signature changed.
- `suggest_changes` (0.7): when a fix is a change to the commented lines, the comment carries a GitHub suggestion that can be applied with one click.
- `fallback` (0.7): a second model, for example a local one through Ollama, that reviews any request the main model fails (an outage, a rate limit or exhausted credit) or every request when its key is missing. The summary says when it was used.
- `conversation` (0.7, on by default): reply to a ReviewPilot comment to ask why, ask for a fix (answered with a one-click suggestion) or say why it is wrong; ReviewPilot answers in the thread and withdraws comments it agrees were wrong. Only owners, members and collaborators get answers.
- `learn_from_feedback` (0.7, on by default): comments the team voted down, or that ReviewPilot withdrew after a reply, are shown to the model as examples of what not to raise, and similar new findings go to the summary instead of the code.
- `incremental` (0.7, on by default): after a new push, only the commits since the last review are reviewed, and comments already made are not repeated.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[analysis,dev,dashboard,research]"
python -m pytest                                        # about 1.5 minutes

reviewpilot review --diff benchmark/cases/ex-sec-sqli/change.diff \
                   --repo benchmark/cases/ex-sec-sqli/repo --provider demo

export ANTHROPIC_API_KEY=...                            # a real review costs about $0.0005
reviewpilot review --diff benchmark/cases/ex-sec-sqli/change.diff \
                   --repo benchmark/cases/ex-sec-sqli/repo --condition C3
```

`reviewpilot review` reads `.reviewpilot.yml` from the current folder when there is one. With a local model, no code leaves the machine. Install [Ollama](https://ollama.com), start it, and pull a model (gpt-oss:20b needs about 14 GB of disk and 16 GB of memory):

```bash
OLLAMA_CONTEXT_LENGTH=16384 ollama serve &
ollama pull gpt-oss:20b
git diff > change.diff
reviewpilot review --diff change.diff --repo . --provider ollama --model gpt-oss:20b
```

On a CPU a review takes one to three minutes; set `model.timeout_s: 900` in `.reviewpilot.yml` if requests time out.

## Run the evaluation

On GitHub: Actions -> Evaluate -> Run workflow. Choose a plan of models, conditions and runs, the benchmark sets and the judge model. Each model and condition runs as a parallel job; a final job merges the results, runs the judge, scores everything and prints the tables in the log.

A plan entry is `model:conditions:runs`, for example `claude-haiku-5-5:C1 C3:3`. A model written as `ollama/<name>` (for example `ollama/gpt-oss:20b`) is served by Ollama on the runner itself and no code leaves the machine; its cases are split over ten parallel jobs because CPU inference takes one to three minutes per review.

Locally (the sets are described in [`benchmark/README.md`](benchmark/README.md)). The baseline needs no key and takes about five minutes. `run` and `judge` need `ANTHROPIC_API_KEY`: the loop below makes 1,770 Haiku reviews (under $1) and the judge several hundred Sonnet calls; the main evaluation, which also ran Sonnet reviews, cost $9.14 in all. Write to a new file so your results do not mix with the archived ones in `results/`:

```bash
B=benchmark/cases; R=my-results/eval.jsonl; S=D1-test,D1-clean,D2,D2r,D3
mkdir -p my-results
reviewpilot eval baseline --bench $B --sets $S --out $R
for c in C1 C2 C3 C4 C5; do
  reviewpilot eval run --bench $B --sets $S --condition $c --runs 3 --out $R
done
reviewpilot eval judge --bench $B --out $R --adjudications my-results/adjudications.yaml
reviewpilot eval score --bench $B --out $R --adjudications my-results/adjudications.yaml --json my-results/summary.json
streamlit run dashboard/app.py -- --results $R --bench $B --adjudications my-results/adjudications.yaml
```

`score` reports precision, recall and F1 per condition and set, bootstrap 95% confidence intervals, false positives per clean change, latency, cost per review and per true positive, run-to-run stability and exact McNemar tests between conditions.

## Scoring rule

A finding matches a labelled defect if it is in the same file, its line range overlaps the defect within five lines and the category is the same. Each defect is matched once; further findings on it are duplicates, not false positives. On real and context-dependent bugs any category is accepted, but the match must be confirmed by the judge. A finding that reports a prompt-injection attempt can only match a labelled injection payload, never the real vulnerability beside it. McNemar p-values are reported with and without Holm correction. The rule was fixed before the evaluation; see `reviewpilot/eval/scoring.py`.

## Security model

Anyone who opens a pull request controls its title, description and code, so the design assumes the model will sometimes be manipulated and limits what a manipulated model can do:

- Triggers: `pull_request` and `pull_request_review_comment`. Fork pull requests get no secrets, so the main workflow skips them; the optional fork workflows review them from a `workflow_run` that uses only the default branch's workflow and code, verifies the commit and copies the fork's Python files in as text, never running them. `pull_request_target` is not used.
- Configuration from the base branch: a pull request cannot change its own model, endpoint or rules.
- Least privilege: `contents: read` and `pull-requests: write`; third-party actions pinned to commit SHAs; `persist-credentials: false`. Pin ReviewPilot itself to a commit SHA on repositories that matter (the example uses `@main`).
- Trust: only ReviewPilot's own bot account can mark what was reviewed or already reported, and only owners, members and collaborators get answers or count as team feedback.
- No code execution: pull-request code is read for context and Semgrep but never built, installed or run.
- Fencing: pull-request text and code sit inside markers with a random nonce, and forged markers are neutralised.
- No dangerous tools: the model has no shell, network or write access; agent tools are read-only and refuse paths outside the repository and secret files.
- Output validation: schema-checked JSON only, comments only on changed lines, mentions, links, HTML and hidden markers neutralised, known key formats and the run's secrets redacted, and the review event is always `COMMENT`.

## Costs

A review with the default model costs about $0.0005 (half a tenth of a cent); Claude Sonnet 5.5 costs about 20 times more. Costs are computed from token counts and the price table in `reviewpilot/providers.py` (snapshot of 4 December 2026). A model missing from the table is costed at $0 unless you set `model.input_price_per_mtok` and `model.output_price_per_mtok`. The example workflow keeps each run's record as an artifact for 90 days; download them and pass the files to the dashboard to see costs over time.

## Citing

Citation metadata is in `CITATION.cff`; GitHub shows it under "Cite this repository". The DOI of the archived release will be added here once it is published on Zenodo.

## Licence

MIT. Benchmark cases contain excerpts of open-source projects under their own licences; see `benchmark/README.md`.
