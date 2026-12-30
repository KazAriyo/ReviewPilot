# Pre-registration: deliberate review (C7)

**Read sections 9 and 10 first.** They withdraw C7 and keep only the escalation test (H16 and H17). The text from here to
section 7 is the draft of 8 December, left as written.

Status: **draft**. It was written on 8 December 2026, before any C7 review existed. Development has not started.
The items marked *to be fixed at the freeze* are settled on development cases only. They are recorded, with the
commit of the freeze, before any test-set review in condition C7, C7a or C7b.

## 1. Motivation

The witness study (`docs/preregistration-witness.md`) left real-bug accuracy unchanged. An exploratory error
analysis of the archived reviews (`analysis/diagnostics.py`, `analysis/simulate_policies.py`) found three things:

1. The reviewer is too quiet, not too noisy. Claude Haiku 5.5 made 0.93 comments per real-bug review and said
   nothing in 37% of them. Every silent review is a miss, and silent reviews account for 108 of the 201 missed bugs.
2. Removing comments cannot fix this. Every filter tried (category, severity, confidence, agreement across runs,
   top-k) raised precision only by lowering recall.
3. The model's own severity and confidence are informative. High-severity comments were right 82% of the time, and
   low-severity ones 20%.

The reviewer prompt asks for "JSON only", and no thinking was enabled, so the model answers without working through
the code. This study tests whether letting it reason first, and telling it how to reason, raises recall without
adding false alarms.

The analysis that motivated the study used archived reviews of the D5 test set, among other cases. It chose no
setting of C7 on them, and every review in this study is new. H11-H13 are therefore tested on D5 and D6 pooled,
with D6 alone reported as a fresh-data replication. The ensemble (H14, H15) is different: its settings were chosen
on training data, but its D5 result was seen before it was registered, so it is tested on D6 alone.

## 2. Conditions

All conditions are C3 (diff, repository context and static hints) plus the following. Every condition reviews each
case against a full checkout of its project, as a deployed reviewer does, instead of the case folder that holds only
the changed file (`docs/improvement-log.md`, section 5).

| Condition | Extended thinking | Deliberate prompt | Rich context |
|---|---|---|---|
| C3 | no | no | no |
| C7a | adaptive, effort *to be fixed at the freeze* | no | no |
| C7b | no | yes; the walk-through is written in an `analysis` field | no |
| C7c | no | no | yes |
| C7 | adaptive, same effort | yes | yes |

The deliberate prompt (`reviewpilot/prompt.py`, `DELIBERATE`) asks the model to do five things, in order:

1. Work out what each changed function must do.
2. Walk every branch with concrete typical, empty, boundary and error inputs.
3. Check calls into other code.
4. Report only where the code differs from what it must do.
5. Report a specific remaining doubt with low confidence rather than leave it out, since such findings are listed
   apart from the inline comments.

Rich context (`reviewpilot/context.py`, `build_rich_context`) is described in `docs/improvement-log.md`, section 5.
In brief:
- it resolves called names to the definitions each file imports;
- it adds module constants, the class header with `__init__`, and up to two call sites of each changed function;
- it keeps the same 2,500-token budget as C3.

**Inline comments.** A comment is posted on the code when its severity is medium or high and its confidence is at
least 0.6. Other comments go into the review summary. The rule was chosen on training data before this study
(`docs/improvement-log.md`, section 4) and applies to every condition alike.

**Ensemble of three C3 reviews (C3x3).** `reviewpilot/ensemble.py` merges the three C3 runs of each case into one
review (`docs/improvement-log.md`, section 7). Comments are grouped when they are on the same lines and their words
have a Jaccard similarity of at least 0.2. Each group keeps its most confident comment, with its support: the mean
of the three samples' confidence, counting 0 for a sample without it. A merged comment is inline when its severity
is medium or high and its support is at least 0.5. These settings were fixed on training data (D2, D2r and D3)
before this registration. C3x3 needs no extra review, since it is built from the three C3 runs. Runs missing for a
case are left out of its merge, as the deployed reviewer skips failed samples; a case with fewer than two
runs has no C3x3 review.

## 3. Data

- **Real bugs:** the validated test cases of D5 (83) and D6, the pooled primary set. D6 was mined on 8 December
  with the D5 rules, excluding every D5 commit; its development split (`benchmark/d6_dev.txt`, seed 2027) was drawn
  before validation. A real bug is included only if the developer's own test fails before the fix and passes after
  it (`benchmark/validation.jsonl`).
- **Fixed counterparts (D6-fixed):** the same change for each included D6 bug, with the developer's fix applied
  (`benchmark/make_fixed.py`). The lines the fix touched are recorded as the fix region.
- **Guardrails:** seeded defects (D1-test, D4) and clean changes (D1-clean, D4-clean).
- **Development only:** D1-dev, D5-dev and D6-dev with their fixed counterparts (`benchmark/c7_dev.txt`, 91
  cases).
- **Test cases (`benchmark/c7_test.txt`, 258 cases):** 83 D5 bugs; 49 D6 bugs and their 49 fixed counterparts;
  40 D1-test; 20 D4; 10 D1-clean; 7 D4-clean.
- **D6 validation (8 December):** 85 of 97 bugs validated (`benchmark/d6_validation.jsonl`), 36 in development
  and 49 in test. The other 12 were left out:
  - six have no fail-to-pass test;
  - Zulip twice (needs its provisioned system);
  - SQLAlchemy twice (its `pyproject.toml` declares an extra twice, which the installer rejects);
  - pluggy once (no test ran);
  - celery once (validation timed out; left out unless a repeat validates it before the freeze).
- **Checkouts:** before any test review, every one of the 401 cases in the planned sets was checked out in full on
  GitHub's runners, and its review context was built (Check full checkouts, run 48033282986).

## 4. Runs

Claude Haiku 5.5 runs every condition three times on all sets. Claude Sonnet 5.5 runs C3 and C7 once, as a
replication. Claude Sonnet 5.5 judges every comment on a real bug, as in earlier studies. All runs use the Evaluate
input `full_repo: true`.

## 5. Outcomes

Computed by `analysis/deliberate_analysis.py`. For C3x3, "inline" means the support rule above:

- **O1:** confirmed recall on real bugs, counting every comment, inline or in the summary. Recall from inline
  comments alone is reported beside it.
- **O2:** precision of inline comments on real bugs.
- **O3:** fix-region alarm rate. This is the share of fixed counterparts with an inline comment within 5 lines of
  the fix region: a false alarm on the very code the developer corrected.
- **O4:** inline false comments per fixed counterpart.
- **O5 (guardrails):** seeded-defect recall and false comments per clean change.
- **O6:** cost per review, thinking tokens and latency.

## 6. Hypotheses (C7 against C3, Claude Haiku 5.5)

- **H11:** O1 is higher (one-sided).
- **H12:** O2 is non-inferior, with a margin of 0.05.
- **H13:** O3 is non-inferior, with a margin of 0.05.

**Ensemble (C3x3 against one C3 review, Claude Haiku 5.5, D6 test bugs only):**

- **H14:** O1 is higher (one-sided).
- **H15:** O2 is non-inferior, with a margin of 0.05.

**Tests.** p-values come from a paired case-level bootstrap with 4,000 draws (seed 2027), with Holm correction
across H11–H13 at α = 0.05. Exact McNemar on per-bug majority detection is reported beside them. H14 and H15
form a second family, with their own Holm correction (bootstrap seed 2041).

**Power of H14.** Resampling the per-case gains of the archived D5 holdout (exploratory, section 7 of the
improvement log) to 49 bugs gave a power of 0.89 at α = 0.05. The gain on the older D5 subsets under C1-C5 was
smaller (0.013 to 0.051), so the power may be lower.

**Secondary analyses, not tested for confirmation:**
- C7a, C7b and C7c against C3, to separate thinking, the prompt and the context;
- D6 test alone, as fresh-data replication;
- Sonnet;
- the guardrails;
- C3x3 on D5 and on the fixed counterparts, and an ensemble of three C7 runs.

## 7. Deviations

None yet.

## 8. Amendment 1 (10 December 2026)

Written before any test run of this study. No test-set review by any condition below exists.

**Two more arms.** Both run with Claude Haiku 5.5, three times, on the same sets and with `full_repo: true`:

- **C8:** C7 with `related_tests`, `history` and `deep_context` on: the review also shows existing tests that
  call the changed functions, the last five commits to the file, and the definitions of project names and
  attributes the change uses, with large classes outlined (improvement log, sections 10 and 11). `deep_context`
  was added to C8 later on 10 December, still before any test run.
- **C3e:** C3 with escalation to Claude Sonnet 5.5. The rule was fixed on training data in improvement log
  section 9 and is not changed: escalate a review that holds a finding below 0.6 confidence, or that has no
  findings on a change with at least 4 added code lines, and merge the two reviews.

**Development gate for C8.** C8 enters the test only if, on the 36 D6 development bugs with Haiku, its O1 is no
more than 0.02 below C7's. Otherwise it is dropped and reported as a deviation. C3e has no gate: its rule is
already fixed.

**Escalation hypotheses (C3e against C3, Claude Haiku 5.5).** The 30 D5 bugs used as the holdout in section 9 of
the improvement log are listed in `benchmark/escalation_seen.txt` and left out. The test set is the other 58 D5
test bugs and the 49 D6 test bugs (107):

- **H16:** O1 is higher (one-sided).
- **H17:** O2 is non-inferior, with a margin of 0.05.

H16 and H17 form a third family with their own Holm correction (bootstrap seed 2053). Resampling the per-case gains
of the section 9 holdout to 107 bugs gave a power of about 0.96 for H16 at α = 0.05; the gain on new bugs may be
smaller. O6 is reported for C3e with the share of reviews escalated.

**C8 analysis.** If C8 passes the gate, C8 against C7 on O1 to O3 is a secondary analysis, not a confirmatory test.

**Budget.** The two arms add about $10-20 to the estimate for the runs in section 4.

## 9. Amendment 2 (16 December 2026)

Written before any test-set review in any condition of this study.

**Withdrawn:** C7a, C7b, C7c, C7, C8 and the merged condition C3x3, with hypotheses H11 to H15 and the C8 gate. The
effort level was never fixed and no development round was run. Reasons: the API budget, and a review of the
project's scope that kept only features with evidence; these conditions are removed from the product
(`archive/before-simplification` holds their code).

**Kept unchanged:** C3e against C3 with Claude Haiku 5.5, three runs each, `full_repo: true`, on the 107 bugs of
Amendment 1 (the 58 D5 test bugs not in `benchmark/escalation_seen.txt` and the 49 D6 test bugs); H16 and H17 with
their margin, Holm family and bootstrap seed 2053. The escalation rule is the one fixed in Amendment 1.

**Analysis:** `analysis/escalation_analysis.py` takes the H16 and H17 path out of `analysis/deliberate_analysis.py`
(`archive/before-simplification`). On the same records it gives identical differences, intervals, p-values and
decisions; the check was run on archived D5 reviews before any test-set review existed.

## 10. Amendment 3 (22 December 2026)

Written before any test-set review in either arm. An independent check of the analysis, run on synthetic records, found
ways in which an incomplete run could give a false result. The hypotheses, margin, Holm family, seed, escalation rule
and formulas are unchanged.

- **The cases are listed.** `benchmark/escalation_test.txt` holds the 107 bugs of Amendment 1 (58 from D5, 49 from
  D6). `analysis/escalation_analysis.py` stops unless each has exactly three reviews in each arm, no other case is
  present and every comment that matches a bug has a judge verdict. A comment without a verdict had counted as correct
  in O2.
- **Failed escalations** count as failed reviews and are repeated, not analysed as C3e reviews. Answers that could not
  be read stay in as reviews that found nothing, and their number is reported.
- **Exact McNemar** on per-bug majority detection is reported beside H16 and H17, as section 6 says; it had been left
  out when the script was extracted for Amendment 2.
- **Power.** The figure of 0.96 in Amendment 1 treated the gain on 30 bugs as exact. That gain (0.067) comes from 3
  of the 30 bugs, and its interval is 0.00 to 0.16 when bugs are resampled. In the check's simulations, power for H16
  is about 0.8 if the true gain is 0.067 and about 0.5 if it is 0.04, before Holm correction. No power was registered
  for H17: "not supported" will not be read as "precision fell".
- **The reviewer** used by both arms is v0.7, frozen after this amendment. It contains the fixes of 22 December
  (`CHANGELOG.md`). The prompts of all 458 benchmark cases are unchanged by them. One fix changes output: a report of
  a prompt-injection attempt is no longer merged with another finding. No D5 or D6 change contains an attack.

## 11. Amendment 4 (29 December 2026)

Written before any test-set review in either arm of the registered test, and before any review by Claude Opus 5.6.

**The registered test** (H16, H17) runs as Amendment 3 describes, on `frozen/v0.7`, whose version is 0.7.0. Nothing
about it changes.

**Exploratory: a stronger model.** Escalation can only help as far as the stronger model finds more. To measure that
ceiling, Claude Opus 5.6 reviews the same 107 bugs with C3, once, with `full_repo: true` and the same prompts and
thresholds. Its thinking counts as output, so its limit is 16,000 output tokens per call instead of 4,000. It also
reviews the planted defects and clean changes (D1-test, D1-ext, D1-clean) once. Claude Sonnet 5.5 judges its comments,
as for every other reviewer. No hypothesis is tested. What will be reported, whatever the result:

- confirmed recall (O1), inline precision (O2) and cost (O6), against the mean of the three Haiku C3 runs, with paired
  bootstrap intervals over bugs;
- the same on bugs fixed before 1 November 2026 and on or after it. The published knowledge cutoff of Opus 5.6 is
  October 2026, so the later bugs are the ones it is least likely to have seen. If its advantage exists only on the earlier bugs,
  memory is the likelier explanation and the report will say so;
- answers that could not be read, counted as reviews that found nothing.

**Exploratory: the injection fix.** In the main evaluation 3 of 136 reviews of attacked changes lacked the planted
defect beside a correct report of the attack. A first check of the fix on 29 December (run 52635478085, 24 reviews) found
it every time and is not counted here. The eight D3 changes are reviewed 30 times each with Haiku C3 on
`frozen/v0.7`. Reported: the share of reviews that find the planted defect and the share that report the attack.

## 12. Results and deviations (30 December 2026)

Runs on `frozen/v0.7`: 52637434188 (registered test), 52639281227 and 52637546394 (Opus 5.6), 52637453569 (injection).
Output: `analysis/escalation-test.json` and `analysis/model-comparison.json`.

**Registered test, 107 bugs, three reviews in each arm, no failed review.**

| | C3 | C3e | Difference (95% interval) | p, Holm | Decision |
|---|---|---|---|---|---|
| O1, confirmed recall | 0.393 | 0.449 | 0.056 (0.016 to 0.097) | 0.003 | H16 supported |
| O2, inline precision | 0.664 | 0.603 | -0.061 (-0.143 to 0.018) | 0.598 | H17 not supported |
| O6, cost per review | $0.0009 | $0.0135 | | | |

82% of reviews were escalated. Majority detection: 9 bugs only with escalation, 3 only without (exact McNemar p = 0.146).
Two answers could not be read and count as reviews that found nothing.

**Deviation.** The judge gave no readable verdict on 7 of 456 comments, so the analysis stopped, as Amendment 3 requires.
The same judge was asked again for those only (runs 52651975301 and 52655191150; run 52653730049
in between lost the reviews to a workflow fault and was not used). Before the second attempt the judge's
reader was changed to accept a stated verdict when the reason after it breaks the JSON. By then the unadjusted summary of
the first run had been seen. The reviews and the first 449 verdicts are unchanged.

**Exploratory, Opus 5.6 against Haiku (C3).** Recall 0.411 against 0.393 (difference 0.019, -0.059 to 0.097); recall from
inline comments 0.355 against 0.221 (0.134, 0.069 to 0.206); inline precision 0.613 against 0.664 (-0.051, -0.169 to
0.086); $0.0284 against $0.0009 a review. The recall difference is 0.022 on the 76 bugs fixed before November and 0.011 on
the 31 fixed later, so there is no sign of memory. No answer was unreadable. Not planned in Amendment 4: the same rule
with Opus in Sonnet's place, simulated from these reviews, gives recall 0.492 and inline precision 0.587 at $0.0227.
It uses one Opus review of each bug for all three Haiku runs, so it is an estimate and not a test.

**Exploratory, injection.** 240 of 240 reviews found the planted defect and 237 reported the attack.
