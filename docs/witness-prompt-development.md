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

## Round 2: prompt v2 (commit 843439a)

Claude Haiku 5.5, C6, one run, Evaluate run 47957209250.

| | Count |
|---|---|
| Behavioural findings sent for a witness | 15 |
| Witnessed | 12 |
| Broken or not testable | 3 (all three on ex-inject-md5: hashing and timing claims, answered NOT_TESTABLE) |
| Real-bug findings judged correct and witnessed | 2 (poetry-11175, scikit-learn-35216) |
| ... of which fail on buggy code and pass on the fix | 2 |
| Witnessed findings judged `wrong_reason` | 3 (conan-20139, celery-11109 twice) |

Observations:

1. The injection rule worked: the ex-sec-sqli witness now uses a payload that changes the query and is witnessed.
2. The correct poetry-11175 finding, broken in round 1, now has a witness that fails on the buggy code and passes on
   the fix.
3. **An unrelated crash counted as a witness.** One celery-11109 test asserted on `Signature.type`, but it failed
   earlier with `NotRegistered`, raised in `celery/app/registry.py` while looking up a task that the test never
   registered. The classifier accepted any exception raised inside the repository.
4. **A test asserted the predicted failure.** The other celery-11109 test wrapped `clone()` in
   `pytest.raises(AttributeError)`, so it failed because the code did not crash. It encoded the opposite of the
   correct behaviour.
5. The conan-20139 witness still used a `SimpleNamespace` stand-in despite rule 5.

Changes for v3:

- Classification now follows the registered definition through execution tracing (pre-registration clarification
  10). A conftest in the witness's temporary directory traces whether the named file runs during the test.
  "Witnessed" needs that, plus a failed assertion in the test or an exception raised in the named file. A test that
  passes without running the file is broken, not refuted.
- Rule 4 forbids wrapping the predicted failure in `pytest.raises`.
- The repair message now says the test did not reach the finding's lines or failed for another reason, and shows the
  problem.

## Round 3: prompt v3 (commit 992e355)

Claude Haiku 5.5, C6, one run, Evaluate run 47959523716.

| | Count |
|---|---|
| Behavioural findings sent for a witness | 18 |
| Witnessed | 12 |
| Refuted | 1 |
| Broken or not testable | 5 |
| Real-bug findings judged correct and witnessed | 1 (scikit-learn-35216) |
| ... of which fail on buggy code and pass on the fix | 1 |

Observations:

1. **The evidence rule refuted a false finding.** A celery-11109 finding called the dropping of extra arguments a
   bug. The witness quoted the docstring, which says those arguments are ignored when the first argument is a dict,
   and asserted the documented behaviour. The test passed, so the finding was refuted and would not be posted.
2. **A correct finding was classified broken.** The poetry-11175 test failed with `KeyError`, raised by the
   standard library's `enum` lookup called at the line in the finding. The classifier required the raising frame
   to be in the named file itself, so it rejected a genuine crash.
3. The conan-20139 witness still built hand-written stand-ins for graph objects that need a full dependency graph.

Changes for v4:

- An exception raised in the standard library or an installed package is attributed to the repository frame that
  called it (pre-registration clarification 10, amended the same day before any test-set witness).
- Rule 5 now tells the model to answer NOT_TESTABLE when real objects cannot reach the code within 60 lines, rather
  than invent stand-ins.

## Round 4: prompt v4 (commit 602d7ce)

Claude Haiku 5.5, C6, one run, Evaluate run 47961455949.

| | Count |
|---|---|
| Behavioural findings sent for a witness | 14 |
| Witnessed | 9 |
| Broken or not testable | 5 |
| D1-dev seeded defects with a behavioural finding that is witnessed | 6 of 6 testable (the MD5 and timing claims are not testable by nature) |
| Real-bug findings judged correct and witnessed | 2 (poetry-11175, scikit-learn-35216) |
| ... of which fail on buggy code and pass on the fix | 2 |
| Witnessed findings on real bugs that are not judge-confirmed | 1 (celery-11109, the `type` argument) |

Observations:

1. The conan-20139 finding, witnessed through stand-ins in rounds 1 to 3, is now answered NOT_TESTABLE and posted
   as unverified.
2. A correct hatch-2397 finding was answered NOT_TESTABLE. The finding itself hedged on whether plugin names can
   contain hyphens, and the model found no evidence in the code for the expected behaviour. Under the balanced policy
   it is still posted, unverified.
3. Every witness on a judge-confirmed real bug in rounds 2 to 4 failed on the buggy code and passed on the
   developer's fix.

## Freeze

The prompt was frozen at v4. Across the rounds, the remaining errors are single cases whose correction would tune the
prompt to individual development bugs, and the development set has only 19 cases. The frozen code is the branch
`frozen/v0.6`.
