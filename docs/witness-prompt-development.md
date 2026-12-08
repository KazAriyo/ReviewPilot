# Witness prompt development

The witness prompt was developed only on the development cases: the nine D1-dev examples and the ten D5-dev bugs
listed in `benchmark/d5_dev.txt` (`benchmark/witness_dev.txt` holds both lists). Each round below gives the prompt
version, the run, what was observed and what changed. No test-set case was reviewed in condition C6 before the
prompt was frozen on `frozen/v0.6`.

All ten D5-dev bugs validated: the developer's own test fails on the buggy code and passes on the fixed code.

## Round 1: prompt v1 (commit 9caf140)

Claude Haiku 5.5, C6, one run, Evaluate run 47954940729 (archived on the `results` branch).

| | Count |
|---|---|
| Behavioural findings sent for a witness | 17 |
| Witnessed | 13 |
| Refuted | 1 |
| Broken or not testable | 3 |
| Real-bug findings judged correct and witnessed | 2 (pydantic-13374, scikit-learn-35216) |
| ... of which fail on buggy code and pass on the fix | 2 |
| Witnessed findings that still fail on the fixed code | 3 (conan-20139, celery-11109 twice) |

Observations:

1. **Stand-in objects produce failures unrelated to the claim.** The conan-20139 witness built the node under test
   from `SimpleNamespace` and a hand-written requirement class. It failed on both the buggy and the fixed code,
   because the stand-ins lacked what the real objects carry, so it witnessed nothing. The finding itself was judged
   to have the wrong reason.
2. **Assertions on private state or speculative contracts.** One celery-11109 witness asserted that a private
   attribute held the `type` argument. The code gives no evidence for that contract, and the test failed on the
   fixed code too.
3. **An injection payload that did not change the query.** On ex-sec-sqli the finding was right, but the payload
   `zzz' OR '1'='1` inside `LIKE '%...%'` yields `'1'='1%'`, which is false, so no extra rows came back and the
   witness refuted a real injection.
4. **A correct finding with no running test.** The poetry-11175 finding was judged correct, but all three attempts
   failed to run. The run did not record why, so the runner now stores each witness's outcome, attempts, time and
   error detail.

Changes for v2:

- Rule 2 allows the packages the project already depends on, since real code needs them to run.
- Rule 4 asks for the expected behaviour to come from evidence in the code, and forbids assertions on private
  attributes.
- Rule 5 asks for real objects from the project's own constructors, factories or test helpers, and limits stand-ins
  to network and other external services.
- Rule 6 asks the model to trace the test through the current code before answering, so that it fails at the
  finding's lines for the finding's reason. For injections, it asks for the exact string built from the input and an
  input that changes its meaning.
