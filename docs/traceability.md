# Traceability: proposal and requirements to evidence

Every aim, objective and deliverable of the proposal (25 October 2026), and every requirement in the interim report
(Section 3.7), is listed below with where it is met and what shows it. Status as of 10 December 2026.

## Proposal objectives

| Objective | Target | Evidence | Status |
|---|---|---|---|
| O1 Literature and requirements | 15 or more sources; prioritised requirements | 47 sources reviewed in the report's Chapter 2; 18 functional and 10 non-functional requirements with MoSCoW priorities (Section 3.7) | Met; sources about three times the target |
| O2 GitHub integration | Runs on every pull request; extracts the changes; line-level comments; median under 60 s | `action.yml`, `reviewpilot/cli.py`, `github_client.py`; tests `test_cli_e2e.py`, `test_github_and_providers.py`, `test_developer_experience.py`; median 33 s over five live reviews (report Section 5.1) | Met. Forks are skipped by design because GitHub gives them no secrets; drafts are reviewed when marked ready |
| O3 Context, Semgrep, YAML rules | Repository context; Semgrep findings; team rules in YAML | `context.py` (plain, rich and deep context), `static.py` with ten bundled Semgrep rules, `config.py` and `.reviewpilot.yml` with `custom_rules`; tests `test_rich_context.py`, `test_deep_context.py`, `test_pipeline.py`, `test_config_rules.py` | Met and extended |
| O4 Benchmark and targets | 50 seeded pull requests; recall 60% or more; precision 70% or more; more recall than Semgrep + Pylint; under £0.05 a review | Seeded recall 0.94 and precision 0.81 (C3, three runs) against 0.38 and 0.60 for the baseline; $0.0005 a review; 50 seeded pull requests (D1-test 40, D1-ext 10) plus 408 further cases, including 227 real bugs | Targets met on D1-test. On the ten D1-ext cases added on 10 December, the baseline found 0.30 at 0.50 precision and the local model gpt-oss-20b 0.80-0.90 at 0.80-0.90 precision, in line with D1-test (run 48549663756), so the new cases are of similar difficulty. Claude runs on D1-ext need API credit (under $0.20) |
| O5 Deliverables | Dashboard; technical and user documentation; usability study with 8 or more developers; final report | `dashboard/app.py` (tested); [technical documentation](architecture.md); [user guide](user-guide.md); study protocol and ethics pack written | Study waits for ethics approval (application due in week 7); final report due 30 April 2027 |

## Proposal deliverables

| Deliverable | Evidence |
|---|---|
| Open-source Python application packaged as a GitHub Action | MIT licence; `action.yml`; installed with one `uses:` line |
| Provider-agnostic: cloud API or local model through Ollama | `providers.py`: Anthropic, OpenAI, Gemini and any OpenAI-compatible server including Ollama; local runs of gpt-oss-20b in the evaluation; `fallback` sends failed requests to a second model, such as a local one (`tests/test_fallback.py`) |
| Installable on any repository with one configuration file | The workflow file is the only file required; `.reviewpilot.yml` is optional and defaults apply without it |
| Review dashboard: reviews, defects by category, response times, API cost | `dashboard/app.py`: reviews, findings by category, latency, cost per review, scores by condition and set, escalation share |
| Reusable benchmark of 50 seeded pull requests with scripts and results | `benchmark/` (458 cases in twelve sets, build and validation scripts), results on the `results` branch, `analysis/reproduce.py` recomputes every reported figure |
| Precision, recall, F1, latency, cost and baseline comparison | `reviewpilot eval score`; README results table; report Chapter 5 |
| Technical documentation, user guide, final report, live demonstration | `docs/architecture.md`, `docs/user-guide.md`, interim report; demonstration pull requests #1 to #4 in the repository |

## Proposal methodology

| Method | Evidence |
|---|---|
| Structured literature review and comparison of commercial tools | Report Chapter 2, including a product comparison from vendor sources |
| Agile development with a MoSCoW backlog and working increments | MoSCoW requirements (Section 3.7); each increment frozen as a release branch: `frozen/v0.3` (seeded benchmark, 7 Dec), `v0.4` (context-dependent defects), `v0.5` (recent real bugs, local model), `v0.6` and `v0.6.1` (witnesses, 8 Dec), with v0.7 planned for 10 January |
| Test-driven development, version control, continuous integration | 152 tests run by CI on every push with a coverage floor of 80% (currently 94%) and Pylint at 10/10 |
| Seeded defects in three categories on open-source Python projects | D1-test and D1-ext: 20 logic, 15 security and 15 quality defects in 50 pull requests on seven projects |
| ReviewPilot and the static baseline on the same pull requests, repeated across runs and two LLMs | Conditions C0 to C8 in `config.py`; three runs per condition; Claude Haiku 5.5, Claude Sonnet 5.5 and gpt-oss-20b |
| System Usability Scale questionnaire, subject to ethics approval | Questionnaire and consent form in the study pack; NFR8 sets the target of 68 |

## Functional requirements

| ID | Priority | Implementation | Tests |
|---|---|---|---|
| FR1 Run on pull-request events | Must | `cli.cmd_action`; `examples/workflow/reviewpilot.yml` | `test_developer_experience.py`, `test_feedback.py` |
| FR2 Review only added or changed lines of included types | Must | `diff.py`, `chunker.py`, `Config.wants_file` | `test_diff_and_chunk.py`, `test_config_rules.py` |
| FR3 Three categories with file, lines, severity, confidence, explanation, fix, CWE | Must | `models.Finding`, `prompt.py` | `test_validate_and_prompt.py` |
| FR4 Inline comments and one summary, COMMENT event only | Must | `github_client.post_review`, `format_summary` | `test_github_and_providers.py` |
| FR5 Reject malformed, out-of-diff or below-threshold findings | Must | `validate.parse_findings`, `Config.passes_threshold` | `test_validate_and_prompt.py`, `test_pipeline.py` |
| FR6 Do not re-post a finding | Must | `github_client.already_posted`; incremental reviews | `test_github_and_providers.py`, `test_developer_experience.py` |
| FR7 YAML configuration | Must | `config.py`, read from the base commit | `test_config_rules.py`, `test_developer_experience.py` |
| FR8 Repository context | Should | `context.py` | `test_rich_context.py`, `test_deep_context.py`, `test_related_context.py` |
| FR9 Semgrep and Pylint hints | Should | `static.py` | `test_pipeline.py`, `test_cli_e2e.py`, `test_scoring.py` |
| FR10 Optional verifier | Could | `Reviewer._verify` | `test_config_rules.py` |
| FR11 Optional agent tools | Could | `agent.py` | `test_pipeline.py` |
| FR12 Several providers, including a local model | Should | `providers.py` | `test_github_and_providers.py` |
| FR13 Record every run | Must | `results.py` | `test_pipeline.py`, `test_dashboard.py` |
| FR14 Run any set, condition and model with repetitions | Must | `eval/runner.py`, `.github/workflows/evaluate.yml` | `test_cli_e2e.py`, `test_deliberate.py` |
| FR15 Precision, recall and F1 with confidence intervals | Must | `eval/scoring.py`, `analysis/` | `test_scoring.py` |
| FR16 LLM judge and its agreement with people | Should | `eval/judge.py`; labelling study (`docs/labelling-guide.md`) | `test_scoring.py` |
| FR17 Dashboard | Should | `dashboard/app.py` | `test_dashboard.py` |
| FR18 Never approve, request changes, commit or merge | Won't | Only the `COMMENT` event and replies are ever sent | `test_github_and_providers.py` |

Beyond the requirements: escalation to a stronger model, merged samples, whole-pull-request review, conversation in
comment threads, learning from rejected comments, one-click suggestions and witnesses (`docs/improvement-log.md`).

## Non-functional requirements

| ID | Target | Evidence | Status |
|---|---|---|---|
| NFR1 Performance | Median under 60 s | 33 s over five live reviews | Met; more live reviews planned for the final report |
| NFR2 Cost | Under £0.05 per review | $0.0005 with the default model; about $0.01 with escalation | Met by two orders of magnitude |
| NFR3 Security | Untrusted text never followed; least privilege | Nonce fences, output checks, configuration from the base commit; no Claude review followed an injected instruction in 120 reviews of D3 | Met for Claude; the local model followed one instruction (reported) |
| NFR4 Precision | 70% on seeded defects | 0.81 | Met |
| NFR5 Reliability | One failure does not stop the review | Failed units are recorded and the rest posted | Met (`test_pipeline.py`) |
| NFR6 Reproducibility | Frozen, versioned evaluation | Frozen branches, pre-registrations, archived results, `analysis/reproduce.py` | Met |
| NFR7 Maintainability | Coverage 80%, Pylint 9/10 | 94%, 10/10, enforced by CI | Met |
| NFR8 Usability | SUS 68 or more | Study protocol ready | Pending ethics approval |
| NFR9 Privacy | Only the diff and selected context leave the runner | Prompts hold the diff and bounded context; Ollama keeps everything on the runner | Met |
| NFR10 Portability | One `uses:` line | `uses: KazAriyo/ReviewPilot@main` with an optional configuration file | Met |
