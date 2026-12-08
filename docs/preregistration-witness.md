# Pre-registered analysis plan: executable witnesses as a gate on review comments

Registered on 7 December 2026, before any witness has been generated or executed and before any result of the
condition described here exists. The commit that adds this file is the registration record. Any later change to the
plan is listed under "Deviations" with its date and reason; the original text stays unchanged above it.

## 1. Question

LLM reviewers post plausible comments that are often wrong, and on real bugs ReviewPilot's precision is 0.25-0.38.
Can a reviewer that must back each behavioural comment with an executable test, a *witness*, before posting it
raise precision without losing real defects?

Related work generates tests from issue reports to reproduce bugs (SWT-bench, Otter, AssertFlip), converts human
review comments into tests to grade review tools (c-CRAB), uses witnesses to track whether review concerns are later
resolved (REVAL) and lets an agentic reviewer run reproducers when judging AI patches for issues that come with a bug
report (SWE-Review). This study tests per-comment witnesses as a posting gate in ordinary pull-request review, where
no bug report exists and the reviewer must hypothesise the defect itself, and measures how often witnesses fire on
correct code.

## 2. Method under test: condition C6

C6 is the default configuration C3 (diff, repository context, Semgrep and Pylint hints) plus a witness stage.

1. For each C3 finding in category `logic` or `security`, the model writes one pytest module of at most 60 lines that
   imports the code under review and asserts the behaviour the finding says the code should have. `quality`
   findings are not behavioural and pass through unchanged.
2. The witness runs against the pull request's code in a sandbox: separate process, no network, no secrets, a copy
   of the repository, 60-second limit.
3. If the witness fails before reaching the code under review (syntax error, import error, name error or fixture
   error inside the test file), the error text is returned to the model for at most two repair rounds.
4. Each finding receives one outcome:
   - **witnessed**: the test fails and the traceback passes through the file the finding names;
   - **refuted**: the test passes;
   - **broken**: errors remain confined to the test after repairs;
   - **timeout**.
5. Gating policies, fixed now:
   - **balanced (primary)**: drop refuted findings; post witnessed findings marked as verified and broken or timed
     out findings marked as unverified;
   - **strict (secondary)**: post witnessed findings only.

Witness prompts are developed only on D1-dev and on D5-dev (Section 3). They are frozen, with the rest of the code,
on a branch named `frozen/v0.6` before the first run on any test set.

## 3. Data

- **Executable real bugs (primary):** the recent real-bug set D5, extended to about 100 bugs fixed between
  1 July 2026 and the freeze date by the existing script `benchmark/import_recent.py` and its written exclusion rule.
  A bug is executable only if its environment validates: the developer's own test from the fixing commit fails on the
  buggy code and passes on the fixed code (`benchmark/validate_env.py`). Bugs that do not validate are excluded before
  any review is run, with the reason recorded.
- **D5-dev:** 10 executable bugs drawn with seed 2026 before any evaluation and used only for prompt development.
  They are reported separately and never pooled with test results.
- **Clean changes:** D1-clean and D4-clean, in environments built from the pinned host commits. They measure how
  often a witness fires on correct code.
- **Seeded and context-dependent defects:** D1-test and D4, as secondary sets.
- **BugsInPy (D2):** included only if environments for its Python versions validate by the same rule; otherwise
  reported as not executable.

## 4. Runs

Claude Haiku 5.5 runs C3 and C6 three times on every set (primary). Claude Sonnet 5.5 and gpt-oss-20b run C3 and C6
once (secondary). The judge is Claude Sonnet 5.5 with the developer's fix, as in earlier runs.

## 5. Outcomes

- **O1, precision** of posted findings on executable real bugs: judge-confirmed true positives divided by posted
  findings.
- **O2, confirmed recall** on executable real bugs.
- **O3, false positives per clean change** on D1-clean and D4-clean.
- **O4, false-witness rate:** among findings that are false positives, the share that ends up witnessed. False
  positives are every finding on a clean change, and every finding on a defect set that matches no defect or that the
  judge labels `wrong_reason`. A witness on such a finding encodes a wrong expectation that the code happens to
  violate.
- **O4b, witness precision:** the share of witnessed findings that are judge-confirmed true positives.
- **O5, witness validity:** on real bugs, the share of witnessed findings whose witness also passes once the
  developer's fix is applied (fail-then-pass). This oracle uses no language model.
- **O6, judge-execution agreement:** Cohen's kappa between the judge's verdict (`correct` or `wrong_reason`) and the
  execution oracle (fail-then-pass or not) on findings whose witness ran.
- **O7, cost and latency** per review, including witness generation and execution.

## 6. Hypotheses and decision rules

- **H7 (precision):** C6-balanced raises O1 over C3 for Haiku. Supported if the case-level paired bootstrap 95%
  interval of the difference lies above zero.
- **H8 (recall):** C6-balanced is non-inferior to C3 on O2 with a margin of 0.05. Supported if the lower bound of the
  paired bootstrap 95% interval of the difference is above -0.05. Per-defect detection is also compared with the
  exact McNemar test.
- **H9 (false witnesses):** O4 is at most 0.10. Supported if the upper bound of its 95% Wilson interval is below 0.10.
- **H10 (judge validity):** O6 is at least 0.6. Supported if the point estimate is at least 0.6; its 95% interval is
  reported.

Holm correction is applied across the p-values of H7, H8 and the McNemar test. Strict-policy results, secondary
models and secondary sets are reported descriptively.

## 7. Analysis rules fixed in advance

- The matching rule (same file, within five lines, any category on real bugs, judge confirmation) is unchanged.
- Bootstrap: 4,000 resamples of cases, seed 2026, runs of the same case kept together.
- Every run that starts is reported; no run is discarded for its results. A run that fails for infrastructure
  reasons (runner lost, provider outage) is repeated once and the failure is recorded.
- A witness never sees the developer's fix or test. The fix is used only after the review, for O5 and O6.

## 8. Security of execution

Witnesses execute code from the pull request. They run in a job that holds no secrets, with the network disabled
and the repository mounted read-only into a temporary copy. In the GitHub Action the stages are split: generation
with the model key and no execution, execution with neither key nor network, posting with the key and no execution.

## Deviations

Clarifications made on 7 December 2026 while implementing the method, before any witness was generated on any
benchmark case:

1. C6 is applied to the findings of the same C3 review, not to an independent C3 run. Each C6 record stores every C3
   finding with its witness outcome, so the C3 view (policy `none`) and both gating policies are scored on identical
   reviews and every comparison is paired.
2. A model answer of `NOT_TESTABLE` is recorded as `broken` with the detail "not testable", so it is posted as
   unverified under the balanced policy.
3. Under the strict policy, `quality` findings, which are never witnessed, pass through unchanged; only `logic` and
   `security` findings must be witnessed.
4. The analysis is implemented in `analysis/witness_analysis.py`, committed before any data exists. Precision and
   recall differences use a case-level paired bootstrap; the one-sided p-value for H7 is the share of resamples with
   no improvement, and the p-value for H8 is the share at or below the margin.
5. Section 8 described a three-job split for live use. The live Action instead runs each witness in a child process
   started through `sudo unshare -n` as a separate unprivileged user (`witness_user`, for example `nobody`) with an
   empty environment. The separate user cannot read the reviewer's process environment or the runner's files, and
   the network namespace has no interfaces. This keeps the repair loop, which a job split cannot support. It
   concerns only live use; the evaluation runs witnesses with network isolation and no secrets in the environment,
   as registered.

Clarifications made on 8 December 2026 while building execution environments, before any witness was generated on
any benchmark case:

6. Environments resolve every package, pytest included, as of the fixing commit's date; only build back-ends are
   exempt, plus two packages for the 2020 Scrapy host whose releases of that date ship only archives that current
   installers refuse (Twisted to March 2021, Protego to June 2022). The tree under review is placed first on the import path, exactly as when a witness runs, so a released
   copy of the same project pulled in by a test dependency cannot shadow it.
7. The oracle runs a witness on the developer's fixed code by copying the fixed versions of the changed files into
   the same tree, running the witness, and restoring the buggy files. A separate fixed checkout would be shadowed by
   the editable install of compiled projects (pandas, matplotlib, scikit-learn), which always serves the buggy tree.
8. Per-project recipes in `benchmark/env_recipes.yaml` record what a project's own continuous integration needs
   (system libraries, test-only packages, services such as Redis, the project's own test runner for Django, Wagtail
   and Tornado). Bugs whose tests cannot run outside a provisioned development system (Zulip; Django's GIS tests)
   are excluded with the reason recorded there. D5-dev bugs that do not validate are dropped from development
   rather than replaced, so the test set is unchanged.
9. BugsInPy (D2) environments follow BugsInPy's own metadata for each bug: its Python version, pinned requirements,
   setup script and failing test. The rewritten variants D2r are not executable, because their code is not in any
   project's history, and are not part of C6.
10. Section 2 defines a witnessed finding as one whose test fails with a traceback that passes through the file the
    finding names. A failed assertion's traceback shows only the test, so the implementation now traces execution
    instead. The code in the named file must run while the test runs; the test is witnessed if it then fails on an
    assertion in the test, or on an exception raised inside the named file. An exception raised in the standard
    library or an installed package counts as raised by the repository code that called it. An exception raised in
    another repository file, for example an unregistered name in a helper module, is an error in the test and goes
    back for repair. A test that
    passes without running the named file cannot refute the finding and is recorded as broken. This was changed on
    8 December 2026 during prompt development, after the second round on the development cases (see
    `docs/witness-prompt-development.md`). No test-set witness existed then.

Deviation recorded on 8 December 2026, after the test-set runs on `frozen/v0.6` (Evaluate runs 47967308133 and
47967331555):

11. Four executable cases (django-rest-framework-10073, pyinstaller-9490, wagtail-14191 and BugsInPy sanic-1) got
    no environment during those runs. All four had passed validation, where the developer's own tests ran in the
    environment. The extra import check in the evaluation's preparation step failed: Django modules need settings,
    the PyInstaller file is a runtime hook that imports only inside a frozen application, and the Sanic check picked
    an example script. A plain repeat would fail the same way. Branch `frozen/v0.6.1` differs from `frozen/v0.6` only
    in that, for real bugs, this check is logged and no longer blocks the case. The four cases
    (`benchmark/rerun_v0.6.1.txt`) were run once more on that branch for every model, and those records replace the
    failed ones. Reviewer, witness and scoring code are unchanged.
