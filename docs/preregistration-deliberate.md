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

The deliberate prompt (`reviewpilot/prompt.py`, `DELIBERATE`) asks the model to do four things, in order:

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

Computed by `analysis/deliberate_analysis.py`:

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

**Tests.** p-values come from a paired case-level bootstrap with 4,000 draws (seed 2027), with Holm correction
across H11–H13 at α = 0.05. Exact McNemar on per-bug majority detection is reported beside them.

**Secondary analyses, not tested for confirmation:**
- C7a, C7b and C7c against C3, to separate thinking, the prompt and the context;
- D6 test alone, as fresh-data replication;
- Sonnet;
- the guardrails.

## 7. Deviations

None yet.
