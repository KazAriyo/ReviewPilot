# Improvement log

This log records what was tried after the witness study (8 December 2026), what the evidence showed, and what was
kept. Every analysis here uses archived reviews, so it is exploratory. Anything kept is confirmed on new data under
`docs/preregistration-deliberate.md`.

## 1. Where the reviewer fails

`analysis/diagnostics.py`, on the C6 runs (pre-gate view). Claude Haiku 5.5, three runs on 98 real bugs (D5 test and
D2):

| Observation | Value |
|---|---|
| Comments per review | 0.93 |
| Reviews with no comment at all | 108 of 294 (37%) |
| Missed bugs from silent reviews | 108 of 201 |
| Missed bugs with a comment near the bug but about something else | 57 of 201 |
| Precision of high / medium / low severity comments | 0.82 / 0.34 / 0.20 |
| Precision of quality comments | 0.09 |
| Precision of comments made in all three runs / in one run | 0.40 / 0.10 |

Claude Sonnet 5.5 shows the same pattern: silent in 32% of reviews, with 1 of 21 quality comments right.

The reviewer is too quiet more often than it is wrong. Its prompt demanded "JSON only", and no thinking was
enabled.

## 2. Filtering cannot fix recall

`analysis/simulate_policies.py` applies twelve comment filters to the same reviews, with case-level bootstrap
intervals:

- every filter that raised precision lowered recall;
- none raised both;
- dropping quality comments lost seeded quality defects.

Filtering can decide what is shown first. It cannot find more bugs.

## 3. A learned comment scorer adds little (not shipped)

`analysis/train_scorer.py` and `analysis/comment_features.py` fit a logistic model of whether a comment is right.

- **Features:** 14, all known when the comment is written: severity, confidence, category, hedging words,
  assertive words, length, span, static-analysis agreement and position.
- **Training data:** 2,885 labelled comments outside D5, with folds grouped by project.
- **Test data:** 834 D5 comments.

| Measure on D5 | Scorer | Model confidence | Severity |
|---|---|---|---|
| AUC | 0.747 | 0.731 | 0.693 |
| Expected calibration error | 0.159 | 0.229 | |
| Precision of the top 10% | 0.78 | 0.76 | 0.68 (severity, then confidence) |

**First version.** It reached an AUC of 0.776 and top-10% precision of 0.90, using the number of comments in the
review and each comment's rank. Both features encode the benchmark's one-labelled-bug-per-case design: a third
comment is right 24% of the time only because no case has a third bug. They would bury true comments on real pull
requests with several bugs, so they were removed.

**Grounding check.** A test of whether a comment mentions names that are not in the code found no hallucination
signal: such comments were right more often, at 0.69 against 0.59.

**Decision.** Learned re-ranking is not shipped, because the model's own confidence already carries most of the
signal.

## 4. Inline comments: severity and confidence

The analysis above shows that confidence ranks comments better than severity. The rule for which comments are posted
on the code was therefore chosen on training data only, by a criterion fixed in advance: the highest confidence
cut-off that keeps at least 90% of the correct comments that the severity rule keeps. That gives
`inline_min_confidence: 0.6`.

| Inline rule | Data | Inline comments | Precision | Correct kept |
|---|---|---|---|---|
| severity ≥ medium | training | 2,254 | 0.792 | 1,786 |
| severity ≥ medium, confidence ≥ 0.6 | training | 1,975 | 0.847 | 1,673 |
| severity ≥ medium | D5 (held out) | 524 | 0.487 | 255 |
| severity ≥ medium, confidence ≥ 0.6 | D5 (held out) | 382 | 0.581 | 222 |

The other comments are listed in the review summary, not dropped.

## 5. Context: the evaluation under-stated it, and retrieval can be better

`analysis/context_audit.py` checks, on development cases only (D5-dev and D6-dev), whether the context given to the
reviewer contains the definitions of the repository names that the developer's fix touched. These are names
defined one to three times in the project, taken from code tokens and not from comments or strings. 28 of the 50
cases needed such a definition.

| Context | Needed definitions present | Cases fully covered | Tokens | Cases with call sites |
|---|---|---|---|---|
| Case folder, current retrieval (every evaluation so far) | 0.18 | 4 | 866 | 0 |
| Full repository, current retrieval | 0.31 | 7 | 1,253 | 0 |
| Full repository, new retrieval | 0.38 | 9 | 1,347 | 37 |

The benchmark case folders hold only the changed file. All evaluations so far therefore gave the reviewer far less
of the repository than a real GitHub Action sees. The earlier finding that context did not help on self-contained
bugs may partly reflect this.

The new retrieval (`rich_context`) differs in four ways:

1. It resolves each called name to the definition the file imports. Ambiguous names fall back to the closest
   package.
2. It adds the constants the change reads, and the class header with `__init__` for methods.
3. It adds up to two call sites of each changed function.
4. It puts the callee definitions before everything else.

A first ordering that put class outlines and call sites before callee definitions covered only 0.20 and was
corrected. A larger budget barely helped: 0.40 at 6,000 tokens, against 0.38 at 2,500. The budget therefore stays
at 2,500 tokens for every condition.

Evaluation runs can now review each case against a full checkout: `validate_env.py --trees`, then
`reviewpilot eval run --repo-map`, or the Evaluate input `full_repo: true`.

## 6. Mis-anchored comments are rare

Of 473 comments on real bugs scored as being about something else, 64 quote code from the defect's lines. Most
describe a different issue in shared code. Only 17 (3.6%) are anchored more than 5 lines from the code they quote
themselves, the case that automatic re-anchoring could fix. That is too few to justify a correction step that could
also flatter the scores, so it was not built.

## 7. Engineering fixes made along the way

- **Lost case files:** `.gitignore` excluded every `build/` folder, which silently dropped the source files of the
  cases from the `pypa/build` project. The rules now apply only at the repository root. The affected cases are D5
  `rec-build-1294` and four D6 cases. For `rec-build-1294`, every earlier evaluation reviewed the diff without the
  file it came from, so context retrieval had nothing to search.
- **Account errors:** a run stops at the first credit or authentication error. Before, every review failed in
  turn; the Evaluate run of 8 December recorded 396 failures.
- **Timeouts:** output captured before a timeout is decoded, which fixes a crash in environment validation.
- **Data-driven tests:** tests whose data is a Python file run through the project's own driver (Pylint functional
  tests, loguru exception sources).
