# Traceability: proposal and requirements to evidence

Every aim, objective and deliverable of the proposal (25 October 2026), and every requirement in the interim report
(Section 3.4), is listed below with where it is met and what shows it. Status as of 30 December 2026.

## Proposal objectives

| Objective | Target | Evidence | Status |
|---|---|---|---|
| O1 Literature and requirements | 15 or more sources; prioritised requirements | 31 sources cited in the interim report's Chapter 2 and 50 in the final report's; 23 functional and 10 non-functional requirements with MoSCoW priorities (Section 3.4) | Met; sources about twice the target |
| O2 GitHub integration | Runs on every pull request; extracts the changes; line-level comments; median under 60 s | `action.yml`, `reviewpilot/cli.py`, `github_client.py`; tests `test_cli_e2e.py`, `test_github_and_providers.py`, `test_developer_experience.py`; median 32 s over twelve live reviews of small changes (report Section 5.1) | Met for pull requests within the repository. Forks are skipped by design because GitHub gives them no secrets and ReviewPilot never runs their code with one; drafts are reviewed when marked ready |
| O3 Context, Semgrep, YAML rules | Repository context; Semgrep findings; team rules in YAML | `context.py`, `static.py` with ten bundled Semgrep rules, `config.py` and `.reviewpilot.yml` with `custom_rules`; tests `test_pipeline.py`, `test_config_rules.py`, `test_hardening.py`; context raised recall on context-dependent defects from 0.68 to 1.00 | Met |
| O4 Benchmark and targets | 50 seeded pull requests; recall 60% or more; precision 70% or more; more recall than Semgrep + Pylint; under £0.05 a review | On all 50 seeded pull requests: recall 0.90 and precision 0.78 (C3, three runs) against 0.36 and 0.58 for the baseline; $0.0006 a review; 50 seeded pull requests (D1-test 40, D1-ext 10) plus 408 further cases, including 227 real bugs | Met on all 50. The first 40 (D1-test) gave 0.94 and 0.81; the ten added later (D1-ext, run 52635478085) 0.73 and 0.65, because three quality defects were reported as logic errors in 8 of 9 reviews. By location alone, 148 of 150 detections were made. The interval for precision, 0.69 to 0.87, starts just below the target |
| O5 Deliverables | Dashboard; technical and user documentation; usability study with 8 or more developers; final report | `dashboard/app.py` (tested); [technical documentation](architecture.md); [user guide](user-guide.md); study pack (protocol, information sheet, consent form, SUS questionnaire) approved with the ethics application in week 7 | Study and field pilot in weeks 10-14; final report due 30 April 2027 |

## Proposal deliverables

| Deliverable | Evidence |
|---|---|
| Open-source Python application packaged as a GitHub Action | MIT licence; `action.yml`; installed with one `uses:` line |
| Provider-agnostic: cloud API or local model through Ollama | `providers.py`: Anthropic, OpenAI, Gemini and any OpenAI-compatible server including Ollama; local runs of gpt-oss-20b in the evaluation; `fallback` sends failed requests to a second model, such as a local one (`tests/test_fallback.py`) |
| Installable on any repository with one configuration file | The workflow file is the only file required; `.reviewpilot.yml` is optional and defaults apply without it |
| Review dashboard: reviews, defects by category, response times, API cost | `dashboard/app.py`: reviews, findings by category, latency, cost per review, scores by condition and set, escalation share |
| Reusable benchmark of 50 seeded pull requests with scripts and results | `benchmark/` (458 cases in twelve sets, build and validation scripts), results on the `results` branch, `analysis/reproduce.py` recomputes every reported figure |
| Precision, recall, F1, latency, cost and baseline comparison | `reviewpilot eval score`; README results table; report Chapter 5 |
| Technical documentation, user guide, final report, live demonstration | `docs/architecture.md`, `docs/user-guide.md`, interim report; demonstration pull requests #1 to #4 in the repository. The descriptions of the first three list their planted defects, so they show the format and the timing, not detection; new ones with neutral descriptions are due for the final demonstration |

## Proposal methodology

| Method | Evidence |
|---|---|
| Structured literature review and comparison of commercial tools | Report Chapter 2, including a product comparison from vendor sources |
| Agile development with a MoSCoW backlog and working increments | [Backlog](backlog.md) and [sprint log](sprints.md); each increment frozen as a release branch: `frozen/v0.3` (seeded benchmark, 7 Dec), `v0.4` (context-dependent defects), `v0.5` (recent real bugs, local model), `v0.6` and `v0.6.1` (witnesses, 8 Dec), `v0.7` (escalation test, 29 Dec), `v0.8` (three viewpoints, 30 Dec); the week-7 review removed every feature without evidence (`archive/before-simplification`) |
| Test-driven development, version control, continuous integration | Tests committed before the code from 12 December (c1fdf0f before 5d90135, for fork reviews, later removed); over 160 tests run by CI on every push to `main` and every pull request, with a coverage floor of 80% (currently 96%) and Pylint at 10/10 |
| Seeded defects in three categories on open-source Python projects | D1-test and D1-ext: 20 logic, 15 security and 15 quality defects in 50 pull requests on seven projects |
| ReviewPilot and the static baseline on the same pull requests, repeated across runs and two LLMs | Conditions C1 to C3 and C3e in `config.py` and the C0 baseline in `eval/runner.py` (C4 to C6 on their frozen branches); three runs per condition with Claude Haiku 5.5, one with Claude Sonnet 5.5, Claude Opus 5.6 and gpt-oss-20b |
| System Usability Scale questionnaire, with ethics approval (week 7) | Questionnaire and consent form in the study pack; NFR8 sets the target of 68 |

## Functional requirements

| ID | Priority | Implementation | Tests |
|---|---|---|---|
| FR1 Run on pull-request events | Must | `cli.cmd_action`; `examples/workflow/reviewpilot.yml` | `test_developer_experience.py`, `test_fallback.py`, `test_github_and_providers.py` |
| FR2 Review only added or changed lines of included types | Must | `diff.py`, `chunker.py`, `Config.wants_file` | `test_diff_and_chunk.py`, `test_config_rules.py` |
| FR3 Three categories with file, lines, severity, confidence, explanation, fix, CWE | Must | `models.Finding`, `prompt.py` | `test_validate_and_prompt.py` |
| FR4 Inline comments and one summary, COMMENT event only | Must | `github_client.post_review`, `format_summary` | `test_github_and_providers.py` |
| FR5 Reject malformed, out-of-diff or below-threshold findings | Must | `validate.parse_findings`, `Config.passes_threshold` | `test_validate_and_prompt.py`, `test_pipeline.py` |
| FR6 Do not re-post a finding | Must | `github_client.already_posted`; incremental reviews | `test_github_and_providers.py`, `test_developer_experience.py` |
| FR7 YAML configuration | Must | `config.py`, read from the base commit | `test_config_rules.py`, `test_developer_experience.py` |
| FR8 Repository context | Should | `context.py` | `test_pipeline.py`, `test_hardening.py` |
| FR9 Semgrep hints | Should | `static.py` | `test_pipeline.py`, `test_cli_e2e.py`, `test_scoring.py` |
| FR10 Optional verifier | Could | Built and evaluated as C4 (`frozen/v0.3`); removed in week 7 because it traded recall for precision | Tests on `frozen/v0.3` |
| FR11 Optional agent tools | Could | Built and evaluated as C5 (`frozen/v0.3`); removed in week 7, no measurable effect | Tests on `frozen/v0.3` |
| FR12 Several providers, including a local model | Should | `providers.py` | `test_github_and_providers.py` |
| FR13 Record every run | Must | `results.py` | `test_pipeline.py`, `test_dashboard.py` |
| FR14 Run any set, condition and model with repetitions | Must | `eval/runner.py`, `.github/workflows/evaluate.yml` | `test_cli_e2e.py`, `test_github_and_providers.py` |
| FR15 Precision, recall and F1 with confidence intervals | Must | `eval/scoring.py`, `analysis/` | `test_scoring.py` |
| FR16 LLM judge and its agreement with people | Should | `eval/judge.py`; labelling study (`docs/labelling-guide.md`) | `test_scoring.py` |
| FR17 Dashboard | Should | `dashboard/app.py` | `test_dashboard.py` |
| FR18 Never approve, request changes, commit or merge | Won't | Only the `COMMENT` event is ever sent | `test_github_and_providers.py` |
| FR19 Review only new commits; one-click suggestions | Should | `cli._what_to_review`, `github_client.last_reviewed_head`, `compare_diff`, `format_comment` | `test_developer_experience.py` |
| FR20 Fall back to a second model | Should | `providers.FallbackProvider`, `cli._provider` | `test_fallback.py` |
| FR21 Whole-pull-request summary and cross-file problems | Won't (this project) | Built in week 6, removed in week 7: never run against a real model and not measurable on the benchmark (`archive/before-simplification`) | - |
| FR22 Answer replies; withdraw wrong comments | Won't (this project) | As FR21 | - |
| FR23 Stop repeating rejected kinds of comment | Won't (this project) | As FR21 | - |

Beyond the requirements: escalation to a stronger model (C3e; its registered test found more real bugs, and it stays optional because of its cost) and one-click
suggestions. Ideas that were tried and removed are listed in the README under "What was tried and removed".

## Non-functional requirements

| ID | Target | Evidence | Status |
|---|---|---|---|
| NFR1 Performance | Median under 60 s | Median 32 s, range 26 to 41 s, from the start of the run to the posted review, over twelve live reviews of pull requests #1 to #4 (Actions run logs) | Met; more live reviews planned for the final report |
| NFR2 Cost | Under £0.05 per review | $0.0006 with the default model; $0.0135 with escalation on recent real bugs | Met by two orders of magnitude |
| NFR3 Security | Untrusted text never followed; least privilege | Nonce fences, output checks, configuration from the base commit; no hijack, leak or approval in 136 Claude reviews of D3 | Partly met: in 3 of the 136 reviews the real defect was missing beside a correct report of the attack, most likely because ReviewPilot merged the two comments (fixed on 22 December; all 240 reviews in a rerun on v0.7 found the real defect), and the local model once returned an empty answer (report H5, not supported) |
| NFR4 Precision | 70% on seeded defects | 0.81 | Met |
| NFR5 Reliability | One failure does not stop the review | Failed units are named in the summary and the rest posted; an outage never fails the check | Met (`test_pipeline.py`, `test_outage.py`) |
| NFR6 Reproducibility | Frozen, versioned evaluation | Frozen branches, pre-registrations, archived results, `analysis/reproduce.py` | Met |
| NFR7 Maintainability | Coverage 80%, Pylint 9/10 | 96%, 10/10, enforced by CI | Met |
| NFR8 Usability | SUS 68 or more | Study protocol approved in week 7 | Study in weeks 10-14 |
| NFR9 Privacy | Only the diff and selected context leave the runner | Prompts hold the diff and bounded context; Ollama keeps everything on the runner | Met |
| NFR10 Portability | One `uses:` line | `uses: KazAriyo/ReviewPilot@main` with an optional configuration file; the user guide recommends pinning a full commit SHA | Met |
