# Improvement log

The scripts named in this log, other than `analysis/diagnostics.py` and `analysis/simulate_escalation.py`, are on the
branch `archive/before-simplification`; their results are in the JSON files beside them in `analysis/`.

Merged samples, deep context, related tests, history and conditions C7 and C8, described below as options, were
removed from the product on 16 December. Section 13 corrects some figures.

This log records what was tried after the witness study (8 December 2026), what the evidence showed, and what was
kept. Every analysis here uses archived reviews and is therefore exploratory. Anything kept is confirmed on new data under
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

## 7. Several samples find more bugs than one

The model samples at the API's default temperature, so three reviews of the same change differ: 57 of 175 changes
in the C6 runs got a different number of comments across the three runs. Section 2 used agreement between runs
only to filter one run, which costs recall. `analysis/simulate_ensemble.py` tests the other use: merge the samples,
show every merged comment, and post on the code only those the samples support.

**Merging.** `reviewpilot/ensemble.py` groups comments from different samples when they are on the same lines and
their titles and messages share enough words (Jaccard similarity of the content words). Each group keeps its most
confident comment and records two numbers:

- votes: how many samples made the comment;
- support: the mean of each sample's confidence in it, counting 0 for a sample that did not make it.

Grouping by line alone, as the agreement filter did, merged a correct comment with a wrong one on the same line and
kept the more confident of the two. That lost most of the gain: with every comment kept, three samples reach a
recall of 0.373 on D5, but grouping by line alone reached 0.325.

**Selection on training data only.** Training data are Haiku's archived three-run reviews of D2, D2r and D3 under
C1-C6 (355 change-condition pairs). Both criteria were fixed in the script before the holdout was examined:

- merge settings: the highest training recall of all comments (within 0.005), then the fewest comments per review.
  Chosen: same lines, similarity at least 0.2;
- inline rule: among rules for three samples, the highest training recall of inline comments whose training inline
  precision is at least that of one review (0.897). Chosen: support at least 0.5 and severity at least medium.

Training on D2 and D3 alone, without the fix-visible D2r, chooses the same settings and rule.

**Holdout.** The 83 D5 test bugs from the C6 runs, never used for selection. Intervals are case-level bootstrap
intervals; the recall gain is paired by case.

| Measure on D5 test | One review | Three samples, merged |
|---|---|---|
| Recall, all comments | 0.321 | 0.373 (gain 0.052, 95% CI 0.020 to 0.088) |
| Inline precision | 0.590 | 0.607 |
| Inline recall | 0.197 | 0.205 (gain 0.008, -0.024 to 0.040) |
| Inline false positives per change | 0.137 | 0.133 |
| Comments per review | 0.87 | 1.19 |
| Seeded defects, inline recall / precision | 0.889 / 0.925 | 0.900 / 0.931 |
| Clean changes, inline false positives per change | 0.020 | 0 |

Three samples find about five more real bugs in a hundred. The extra findings go to the summary, and inline comments
keep their precision. The price is three model calls per review ($0.0015 instead of $0.0005 with Haiku). The calls
run in parallel, so the review takes no longer. More of the summary notes are wrong: 0.74 per change instead of
0.51.

**Shipped as an option.** `samples: 3` in `.reviewpilot.yml` reviews each part of the change three times in
parallel, deduplicates each sample, merges them, and places comments by support (`inline_min_support: 0.5`).
Failed samples are skipped; the support is then averaged over the samples that returned. The default stays at one
sample until the confirmatory test in `docs/preregistration-deliberate.md` (H14 and H15) is run on D6. That test
needs no extra spending, because the planned C3 test runs already produce three samples per change.

## 8. Engineering fixes made along the way

- **Lost case files:** `.gitignore` excluded every `build/` folder, which silently dropped the source files of the
  cases from the `pypa/build` project. The rules now apply only at the repository root. The affected cases are D5
  `rec-build-1294` and four D6 cases. For `rec-build-1294`, every earlier evaluation reviewed the diff without the
  file it came from, so context retrieval had nothing to search.
- **Account errors:** a run stops at the first credit or authentication error. Before, every review failed in
  turn; the Evaluate run of 8 December recorded 396 failures.
- **Timeouts:** output captured before a timeout is decoded, which fixes a crash in environment validation.
- **Data-driven tests:** tests whose data is a Python file run through the project's own driver (Pylint functional
  tests, loguru exception sources).
- **Index memory:** the repository index kept the syntax tree of every file. For pandas (1,553 files) that took
  1,159 MB at peak, and up to four indexes stay cached during an evaluation. On a 16 GB runner that also holds the
  13 GB gpt-oss model, two dry-run shards lost contact with GitHub, the usual sign of exhausted memory. The index now
  collects call sites in the same pass that finds definitions and keeps no trees; a tree needed later is re-parsed
  through a cache of 32 files. For pandas, the peak fell to 141 MB and the build time from 12.0 s to 5.8 s. The
  context given to the reviewer is unchanged: it was identical, character for character, in all 896 standard and
  rich contexts built from the case folders and in the pandas and scikit-learn cases built from full checkouts. A
  rerun of the same gpt-oss dry run on the new index (Evaluate 48057600586) completed all 20 shards, with 72 of 72
  reviews in each condition and no errors, including the shards that had failed.
- **Unparsable files:** a Python file with a null byte made `ast.parse` raise `ValueError`, which the index did not
  catch, so one such file stopped the whole review. Invalid escape sequences in third-party files printed
  `SyntaxWarning` lines into the Action log. Both are now handled where files are parsed.
- **Judge failures:** when the judge could not run (the credit was exhausted), the scoring step and the upload of the
  merged results were skipped, so a run's reviews could only be recovered part by part. The judge step may now fail
  with a warning; scoring then runs on the verdicts available, and the merged results are always uploaded.

## 9. Escalating hard reviews to a stronger model

Sonnet found more real bugs than Haiku at about 17 times the cost (Section 1). Most of Haiku's misses were silent
reviews, so a cascade could send only the reviews Haiku is unsure about, or quiet on, to Sonnet. `reviewpilot` now
supports this as `escalation` in the configuration: Haiku reviews every unit, and a unit goes to the escalation model
when Haiku raised a security finding, raised a finding below 0.6 confidence, or said nothing about a change with at
least a set number of added code lines. Sonnet's review either replaces Haiku's or is merged with it.

`analysis/simulate_escalation.py` tests the rules offline. Every change reviewed by Haiku three times and by Sonnet
once under the same condition (C1 or C3) forms a pair, and each Haiku run is escalated or not by the rule. Training
pairs come from D1-test, D1-clean, D2, D2r and D3 (236); the holdout is the 30 D5 bugs both models reviewed (60
pairs). The selection rule was written into the script before the holdout was read: the highest training recall
among rules that escalate at most 40% of reviews and keep inline precision within 0.02 of Haiku alone.

Chosen: escalate on a doubt (any finding below 0.6) or a silent review of at least 4 added code lines, and merge
both reviews. Security findings were not worth escalating once doubts were.

| D5 holdout, real bugs | Haiku only | Escalation | Sonnet only |
|---|---|---|---|
| Recall, all comments | 0.317 | 0.383 (gain 0.067, 95% CI 0.017 to 0.133) | 0.367 |
| Inline recall | 0.267 | 0.306 (gain 0.039, 0.011 to 0.078) | 0.217 |
| Inline precision | 0.649 | 0.655 | 0.722 |
| Reviews escalated | 0 | 68% | 100% |
| Cost per review | $0.0008 | $0.0097 | $0.0135 |

The cascade found more of these bugs than Sonnet alone because merging keeps Haiku's correct comments that Sonnet
missed. It escalated far more real-bug reviews than the 36% seen in training, since real-bug changes are larger and
Haiku is more often silent on them; the cost is about 70% of Sonnet's. A silent threshold of 12 lines reached the
same holdout recall with 47% escalated, but it was not the rule's choice and was noticed only on the holdout, so it
is not adopted on this evidence.

These D5 bugs informed earlier sections, so this is not an independent test. The C7 amendment registers the
cascade for the D6 test set.

## 10. Existing tests and file history as context

Real bugs often break an expectation written down only in a test. With `related_tests` on, the review prompt also
shows existing tests that call the changed functions (test files that mention the changed module, the test function
itself when it is short, at most two per function, within `tests_tokens`). With `history` on, it lists the last five
commits that touched the file. Both are fenced as untrusted text. In the benchmark the full checkout is at the
commit before the fix, so neither can show the developer's fix or its new test. Neither has been measured yet; both
are candidates for the development rounds.

## 11. Deeper retrieval: names the change uses, attributes and class outlines

The context audit (section 5) was repeated on the same 50 development cases to find what rich context still
misses. Three kinds of name stood out: project names the change uses without calling them (an enum member such as
`Priority.HIGH`, a constants class), attributes and properties read on an object (`account.display_label`), and
large classes whose full source did not fit the budget. With `deep_context` on, rich context also adds the
definition of every imported project name the change uses, the definition of each attribute it reads when the
project defines that name exactly once, and an outline (header, class attributes and method signatures) in place
of the full source for classes of 40 lines or more.

The audit now also reports names whose definition is already visible in the diff, which the earlier figure counted
as missing.

| 50 development cases, 2,500-token budget | Coverage of names the fix needed | Including names visible in the diff | Mean tokens |
|---|---|---|---|
| Case folder | 0.178 | 0.222 | 866 |
| Full project | 0.311 | 0.356 | 1,253 |
| Full project, rich context | 0.378 | 0.400 | 1,347 |
| Full project, deep context | 0.489 | 0.511 | 1,437 |

A 3,500-token budget raised deep coverage only to 0.511, so the budget stays at 2,500. Most names still missed
appear only in the developer's fix, not in the reviewed change, so no retrieval keyed on the change can find them;
others are common words (`text`, `url`, `kwargs`) that match an unrelated definition. Coverage is a proxy:
whether it raises recall is measured in the development round, where `deep_context` is part of C8.

## 12. Three reviews and escalation together do not add up

Merging three reviews (section 7) and escalating to a stronger model (section 9) each raised recall, so
`analysis/simulate_combined.py` tests them together: Haiku reviews three times, the reviews are merged, and the
merged review goes to Sonnet when it holds a comment with support below 0.5, or says nothing about a change of a set
size. Pairs, training sets, holdout and selection rule are those of section 9, with the rule written into the
script before the holdout was read. Chosen: escalate on any comment with support below 0.5, and merge.

| D5 holdout, real bugs | One Haiku review | Three merged | Three merged, then escalation | Escalation alone (section 9) |
|---|---|---|---|---|
| Recall, all comments | 0.317 | 0.333 | 0.367 | 0.383 |
| Inline precision | 0.649 | 0.667 | 0.692 | 0.655 |
| Reviews escalated | 0 | 0 | 45% | 68% |
| Cost per review | $0.0008 | $0.0023 | $0.0101 | $0.0097 |

The combination found more than one review (gain 0.050, 95% CI 0.017 to 0.100) but less than escalation alone, at
the same cost. Three reviews make Haiku less often silent and less often doubtful, so fewer reviews reach Sonnet,
and Sonnet is where most of the gain comes from. On these 30 bugs three merged reviews gained less (0.017) than on
the 83 bugs of section 7 (0.052). Escalation alone is therefore the recommended setting for finding the most bugs,
and `samples` stays an option for teams that cannot use a second model.

## 13. Corrections (22 December 2026)

A recomputation of every reported number agreed with the archive, apart from the points below. Earlier
sections are left as written.

- **Escalation interval (sections 9 and 12).** The intervals resampled 60 pairs of setup (C1, C3) and bug as if they
  were independent, but there are only 30 bugs. Resampling bugs gives a gain of 0.067 with a 95% interval of 0.00 to
  0.16, not 0.017 to 0.133. The whole gain comes from 3 bugs. The other intervals in section 9 widen in the same way
  (`analysis/simulate_escalation.py` now resamples bugs). The archived `analysis/escalation-results.json` keeps the
  first output.
- **Injection misses.** In 3 of 136 Claude reviews the attack was reported and the real defect beside it was missing.
  In all three the attack report covers the defect's lines and has the same category, which made ReviewPilot's
  de-duplication merge the two and keep the more confident one. The answers were as long as those of reviews that kept
  both findings, and one says the defects are "listed separately". The likely cause is therefore this merge, not
  obedience to the attack. Raw answers were not archived, so it is not proven. The merge is fixed and tested; the
  injection cases need one paid rerun to confirm.
- **Injection scoring rule.** The rule that an attack report cannot count as finding the real defect was added on 7
  December after the first D3 reviews existed. It is the stricter rule: without it there are no misses.
- **Other scoring choices.** `analysis/sensitivity.py` recomputes the main results under other rules. Matching by
  location only, the reviewer finds 0.98 of planted and 0.60 of real bugs, so part of the gap between them comes from
  the stricter rule for real bugs. Counting only inline comments, it finds 0.83 of planted defects, 0.16 of the older
  real bugs and 0.24 of the recent ones; the rest are in the summary.

## 14. What the paid runs settled (30 December 2026)

- **Escalation** (sections 9 and 12) was confirmed on 107 bugs not used to choose the rule: recall 0.39 to 0.45. The gain is close
  to the 0.067 of the simulation, but 82% of reviews were escalated instead of 68%, and inline precision was 0.60
  against 0.66, so a loss above the 0.05 margin cannot be excluded. Details are in section 12 of `preregistration-deliberate.md`.
- **Injection misses** (section 13) do not recur: with the merge fixed, 240 of 240 reviews found the real defect. This
  supports the merge as the cause.
- **A much larger model,** Claude Opus 5.6, finds 0.41 of the same bugs against 0.39 for the cheapest, so on
  these bugs a larger model alone barely narrows the gap between planted and real bugs. Opus 5.6 is more certain, not more thorough: it places 0.36 of the
  bugs on the code against 0.22.

## 15. Why bugs are missed, and three viewpoints (30 December 2026)

This section is development work on the 107 bugs of the escalation test. It is not a test of anything.

- **Repeating a review helps.** Three merged ordinary reviews found 0.48 of the bugs, against 0.39 for one, at $0.0027.
  Comments that all three made were right 53% of the time, the others about 24%.
- **What the misses needed.** 42 bugs were missed by all seven reviews (three C3, three C3e, one Opus 5.6). Two
  language-model annotators read them separately. Two bugs had been described outside the scored lines and are left out here.

  | Knowledge needed | Annotator A | Annotator B | Both |
  | --- | --- | --- | --- |
  | Code elsewhere in the project | 19 | 19 | 17 |
  | Behaviour of a library or the language | 8 | 4 | 3 |
  | Nothing more: visible in the change | 5 | 11 | 5 |
  | An unusual input | 6 | 3 | 3 |
  | The author's intention | 2 | 3 | 1 |

  Cohen's kappa is 0.61 on the 40 bugs (0.63 on all 42). These labels come from models, not people.
- **Finding the missing code.** Callers, other versions of a method, similar functions and other uses of rare names
  (`context.build_neighbours`) put the deciding fact in the prompt for 14 of 21 such cases, against 5 before.
- **Three viewpoints (C10).** One run found 0.55 of the 102 bugs it completed, or 0.52 with the five failed reviews counted as
  misses. Comments on the code found 0.40 at a precision of 0.59; precision over all comments was 0.30, against 0.42 for one
  review. Cost $0.0038, median 16 s. The registered test is in `preregistration-viewpoints.md`.
