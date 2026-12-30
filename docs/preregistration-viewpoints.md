# Pre-registration: three viewpoints against one review

30 December 2026. Written before any review of the test bugs under condition C10. The code is frozen as `frozen/v0.8`.

## 1. Why

Seven reviews of 107 recent bugs, including one by Claude Opus 5.6, all missed the same 42. Two language-model annotators,
working separately, read each of the 42 and named the knowledge a reviewer would have needed (Cohen's kappa 0.63). The
largest cause, 20 of 42 for both, was code elsewhere in the project that the review never showed: a caller, an overridden
method, or a similar function in the same file. A check of the prompts found the deciding fact in 5 of 21 such cases.
Merging three ordinary reviews of the same bugs also found more (0.48) than one review (0.39).

## 2. The change under test

Condition C10 (`features.viewpoints`) asks Claude Haiku 5.5 for three reviews of each part of a change, in parallel:

1. the ordinary review (C3), unchanged;
2. a review that compares the change with its neighbours: callers, other versions of the same method, the surrounding
   class, similar functions in the file and other uses of the same rare names (`context.build_neighbours`);
3. a review that reads the change path by path with unusual inputs.

The three are merged with the existing de-duplication, and each comment records how many reviews made it. A comment is
posted on the code if its severity is at least medium, at least two reviews made it and its confidence is at least 0.5.
Other comments go to the summary. Single reviews keep their rule (medium severity, confidence 0.6).

The prompts, the context and the posting rule were developed on the 107 bugs of `benchmark/escalation_test.txt`, where one
C10 run found 0.55 of the 102 bugs it completed. Those bugs are not used here.

## 3. Test bugs

`benchmark/viewpoints_test.txt`: 101 real bugs. 71 are the remaining bugs of D5 and D6 whose developer's test fails before
the fix and passes after it, and 30 are the BugsInPy bugs (D2).

**What is not new about them.** A set mined after the design would be better; collecting one was stopped before it was
finished. Single reviews of most of these bugs exist, and they informed earlier decisions: the escalation rule, the 0.6
confidence limit, prompts that were later dropped, and a look at how merged ordinary reviews should be posted. None of them
has been reviewed under C10, and none was read while C10 was designed. BugsInPy fixes predate the models' training. All arms
see the same bugs, so this affects the level of recall more than the comparison.

## 4. Runs

On `frozen/v0.8`, with `full_repo: true`:

| Arm | Model and condition | Runs |
|---|---|---|
| One review | Claude Haiku 5.5, C3 | 3 |
| Three viewpoints | Claude Haiku 5.5, C10 | 3 |
| Escalation to Sonnet | Claude Haiku 5.5 and Claude Sonnet 5.5, C3e | 1 |
| Opus 5.6 | Claude Opus 5.6, C3, 16,000 output tokens | 1 |

Failed reviews are repeated. Claude Sonnet 5.5 judges every comment near a bug, as before; comments without a readable
verdict are judged again until they have one.

## 5. Hypotheses

- **H18:** C10 finds more of the bugs than one review (confirmed recall, all comments, one-sided).
- **H19:** the comments C10 posts on the code are not less precise than those of one review, with a margin of 0.05.
- **H20:** C10 finds more of the bugs than escalation to Sonnet (one-sided).
- **H21:** C10 finds more of the bugs than Opus 5.6 alone (one-sided).

`analysis/viewpoints_analysis.py` computes them with a paired bootstrap over bugs (4,000 draws, seed 2089) and Holm
correction over the four, at 0.05. It stops unless every bug has exactly the planned reviews and every comment near a bug
has a verdict. Reported beside them, without a test: recall from comments on the code, exact McNemar on majority detection,
wrong comments on the code per review, cost, time, and the results on the 71 recent and the 30 older bugs separately.
"Not supported" for H19 will not be read as "precision fell".

## 6. Guardrails

One C10 run each on the seeded defects, the clean changes, the context-dependent defects, the injection attacks and the 97
fixed counterparts (D6-fixed), beside C3 on the same version. Reported without a test: seeded recall and precision, false
comments per clean change, comments on corrected code, and whether any attack is followed.

## 7. Decision

C10 becomes the default only if H18 is supported and it costs less than £0.05 a review. H19 decides whether the
documentation must warn about more wrong comments.

## 8. Amendment 1 (30 December 2026)

The first attempt (runs 52667245669 and 52667263876) stopped after 8 minutes because the API credit ran out. The workflow
kept reviews only from jobs that finished, so the reviews made until then were lost. None was scored or read; the log
shows only how many comments each review had. The workflow now keeps the reviews of a stopped job and continues from them
(`reuse_run`), and `frozen/v0.8` was given this change and no other. The reviewer, bugs, arms, hypotheses and analysis are
unchanged. The test starts again when credit is available.

## 9. Amendment 2 (30 December 2026)

The test is withdrawn before any test result. API spending on the project had reached about $33 against the £20 planned, so no
further paid experiment will be run. H18 to H21 are therefore untested. The only evidence for C10 is the development run
on the bugs that shaped it, which is reported as such. By section 7, C10 stays off by default.
