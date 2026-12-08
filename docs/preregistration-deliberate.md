# Pre-registration: deliberate review (C7)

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

The analysis that motivated the study used the D5 test set, among other cases. The study is therefore confirmed
on D6, which is new data, and D5 is reported beside it.

## 2. Conditions

All conditions are C3 (diff, repository context and static hints) plus the following:

| Condition | Extended thinking | Deliberate prompt |
|---|---|---|
| C3 | no | no |
| C7a | adaptive, effort *to be fixed at the freeze* | no |
| C7b | no | yes; the walk-through is written in an `analysis` field before the findings |
| C7 | adaptive, same effort | yes |

The deliberate prompt (`reviewpilot/prompt.py`, `DELIBERATE`) asks the model to do four things, in order:

1. Work out what each changed function must do.
2. Walk every branch with concrete typical, empty, boundary and error inputs.
3. Check calls into other code.
4. Report only where the code differs from what it must do, with severity set by harm and confidence by certainty.

**Display tiers.** Comments with severity medium or high are posted inline. Low-severity comments go into the
review summary. The tier is fixed in advance and applies to every condition alike.

## 3. Data

- **Real bugs:** the validated test cases of D5 (83) and D6, the pooled primary set. D6 was mined on 8 December
  with the D5 rules, excluding every D5 commit; its development split (`benchmark/d6_dev.txt`, seed 2027) was drawn
  before validation. A real bug is included only if the developer's own test fails before the fix and passes after
  it (`benchmark/validation.jsonl`).
- **Fixed counterparts (D6-fixed):** the same change for each included D6 bug, with the developer's fix applied
  (`benchmark/make_fixed.py`). The lines the fix touched are recorded as the fix region.
- **Guardrails:** seeded defects (D1-test, D4) and clean changes (D1-clean, D4-clean).
- **Development only:** D1-dev, D5-dev and D6-dev with their fixed counterparts (`benchmark/c7_dev.txt`).

## 4. Runs

Claude Haiku 5.5 runs every condition three times on all sets. Claude Sonnet 5.5 runs C3 and C7 once, as a
replication. Claude Sonnet 5.5 judges every comment on a real bug, as in earlier studies.

## 5. Outcomes

Computed by `analysis/deliberate_analysis.py`:

- **O1:** confirmed recall on real bugs.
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

**Tests.** p-values come from a paired case-level bootstrap with 4,000 draws (seed 2027), with Holm correction
across H11–H13 at α = 0.05. Exact McNemar on per-bug majority detection is reported beside them.

**Secondary analyses, not tested for confirmation:**
- C7a and C7b against C3, to separate thinking from the prompt;
- D6 test alone, as fresh-data replication;
- Sonnet;
- the guardrails.

## 7. Deviations

None yet.
