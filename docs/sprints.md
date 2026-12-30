# Sprint log

The proposal planned four two- to three-week sprints in weeks 10-18. The minimal end-to-end reviewer worked early,
so development was brought forward to weeks 5-6 and run as shorter iterations, each ending in a working increment
and, before any evaluation that used it, a frozen release branch. This log is reconstructed from the commit history;
dates are 2026. The product backlog is in [`backlog.md`](backlog.md).

## Where each planned sprint was delivered

| Planned sprint (proposal) | Planned weeks | Delivered | Release |
| --- | --- | --- | --- |
| 1. GitHub integration: Action on pull requests, diffs, comments | 10-12 | Week 5 (4 Dec) | 0.1.0 |
| 2. AI review engine: prompts, structured output, inline comments | 13-14 | Week 5 (4 Dec) | 0.1.0 |
| 3. Context and security checks: repository context, Semgrep merged into reviews | 14-16 | Week 5 (4 Dec) | 0.1.0 |
| 4. Configuration rules and dashboard: YAML team rules, Streamlit dashboard | 17-18 | Week 5 (4 Dec) | 0.1.0 |
| 4. Local-model fallback | 17-18 | Ollama provider in week 5 (4 Dec); evaluation runner 7 Dec; automatic fallback 10 Dec | 0.1.0; 0.5.0; 0.7.0 |

## Iterations

| Dates | Goal | Increment | Release | Review: what was learned |
| --- | --- | --- | --- | --- |
| Weeks 1-4 | Requirements and design (activities 1-4) | Literature review, MoSCoW requirements, architecture; first code written before the public repository | - | The repository was published at 0.1.0, so earlier work shows as one commit |
| 4 Dec (week 5) | A reviewer that works end to end on a live pull request | Action, diff parser, review units, context, Semgrep and Pylint hints, fenced prompts, providers, validation, COMMENT reviews, results store, dashboard, evaluation workflow; repeats suppressed | 0.1.0 | First live reviews showed repeated comments and a context leak; both fixed the same day |
| 7 Dec (week 6) | Measure it honestly | Seeded, real-bug and injection benchmarks; parallel evaluation; judge adjudications in the dashboard; a failed unit no longer stops a review | 0.3.0 (main evaluation) | Location-only scoring and regression diffs flattered the reviewer; scoring and the real-bug set were changed before the test runs |
| 7 Dec (week 6) | Test context and contamination | Context-dependent defects (D4); recent bugs fixed after the training cutoff (D5); Holm correction; local-model runner | 0.4.0, 0.5.0 | Context lets a small model find what a larger one knows; the seeded-real gap is not memorisation |
| 7-8 Dec (week 6) | Pre-registered witness study | Per-finding executable witnesses, sandboxed execution, validated environments, four prompt rounds on development cases | 0.6.0, 0.6.1 | Witnesses did not raise precision (H7 not supported); the reason was written up |
| 8 Dec (week 6) | Diagnose misses and prepare the next study | Severity tiers, careful-reasoning switches (C7), D6 with fixed counterparts, merged reviews, index memory fix, labelling study | unreleased | The reviewer is silent on 37% of real bugs; this set the next goal |
| 10 Dec (week 6) | Find more real bugs; developer experience | Escalation, deep context, related tests and history, one-click suggestions, incremental reviews, whole-PR pass, replies, learning from feedback, fallback model, D1-ext; configuration read from the base commit | unreleased (0.7.0) | Writing the technical documentation exposed the configuration hole, fixed the same day |
| 11-12 Dec (week 6) | Prove usefulness and harden | User-study, field-pilot and second-rater tooling; security audit fixed with regression tests; newcomer install fixes and keyless demo; reviews of fork pull requests | unreleased (0.7.0) | An audit and a first-time install found problems the author's own tests had missed |
| 16 Dec (week 7) | Keep only what is proven | Every feature checked against its evidence; the verifier, agent tools, witnesses, merged samples, the C7 and C8 additions, the whole-PR pass, replies, feedback learning and fork workflows removed (package 3,919 to 2,342 lines, settings 44 to 19); C7 study withdrawn; main evaluation recomputed identically; live dry run against pull request #1 | unreleased (0.7.0) | Features built faster than they could be measured had become the project's biggest risk; a dry run found that a configuration from an older version would have stopped reviews |
| 22 Dec (week 8) | Audits of code, statistics, report and repository | Every confirmed fault fixed test-first (parser, sanitiser, line splitting, escalation, repeats, evaluation, registered analyses); de-duplication found to be the likely cause of the three injection misses; escalation interval corrected; new dashboard; study repository and analysis plan | unreleased (0.7.0) | The harness had been trusted more than the model: two reported results changed when my own code was checked as hard as the reviewer's |
| 29-30 Dec (week 9) | Freeze v0.7 and run the registered test | v0.7 frozen; escalation tested on 107 other bugs; Claude Opus 5.6 on the same bugs; ten further seeded cases; 240 injection reviews; reused runs keep their verdicts; judge answers with broken JSON are read | 0.7.0 | Escalation finds more bugs but costs 15 times as much; a much larger model finds hardly more than the cheapest. The registered analysis refused to run until the last seven verdicts were complete |
| 30 Dec (week 9) | Find out why bugs are missed, and act on it | 40 missed bugs read and classified; three viewpoints with callers and similar code (C10); baseline checked against stock tools; an outage no longer fails the check; stopped evaluation runs continue where they ended | 0.8.0 | About half of the misses needed code from elsewhere in the project. The first attempt at the registered test ran out of credit and lost its reviews, so the workflow now keeps them |

## Next

The registered test of the three viewpoints (H18 to H21) is withdrawn, to stop API spending. The remaining work is listed in the [backlog](backlog.md) under milestones M3 to M6. M2 was met at the week-7 supervisor
meeting, which signed off the design, approved the ethics application and confirmed the changes from the plan.
