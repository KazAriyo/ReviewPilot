# Datasheet: recent real Python bugs (D5, D6, D6-fixed)

Structured after Gebru et al. (2021), *Datasheets for Datasets*.

## Motivation

Public bug benchmarks are old enough to be in the training data of current models, so a reviewer may recognise a
bug rather than find it. D5 and D6 hold only bugs fixed after the June 2026 training cutoff of the Claude 5.5
models, each checked by running the developer's own test. They were built to measure how often an AI reviewer
finds real bugs when memorisation is ruled out.

## Composition

| Set | Cases | Executable | Content |
| --- | --- | --- | --- |
| D5 | 100 | 93 | Buggy function shown as new code in a pull request |
| D6 | 97 | 85 | The same, from fixes no D5 case uses |
| D6-fixed | 97 | - | Each D6 change with the developer's fix applied: a paired clean control |

Fixes were committed between 2 July and 7 December 2026 in 66 open-source Python projects, at most two cases per
project in each set. Each case holds the pull request diff, a snapshot of the repository after the change, the
developer's fix (`fix.diff`) and a label on the lines the fix changed. A case is executable when at least one of
the developer's tests fails on the buggy code and passes with the fix, the check SWE-bench uses.

## Collection

`import_recent.py` walks each project's main-branch history. A commit is a candidate when its subject reports a
fix, it changes exactly one non-test Python file in a single hunk of at most 20 lines inside a function of under
120 lines, and it also changes at least one test file. Cases are drawn with seed 2026. Eight D5 fixes were excluded by
a written rule before any model saw them (logging, message text or third-party workarounds). Environments are
rebuilt with every package resolved as of the fixing commit's date (`validate_env.py`, record in
`validation.jsonl` and `d6_validation.jsonl`).

## Uses

Intended: measuring recall and false alarms of automated reviewers on real, recent bugs, and checking whether a
benchmark result depends on memorised fixes. Not intended: training models, which would defeat the purpose of a
post-cutoff set, or ranking projects.

## Limits

Single-hunk fixes of at most 20 lines are easier to review than typical pull requests. A fix commit can repair
something other than what its tests show; the judge checks diagnoses against `fix.diff`, and a human check of the
judge is in progress. The sets age: once newer models train past December 2026 they stop being contamination-free,
so the mining script is kept to draw a fresh set with a later `--since`.

## Distribution and maintenance

Each case keeps the licence of its source project, recorded with the commit in `case.yaml`. The sets will be
released with the project's code after June 2027. They are maintained by the author; errors can be reported as
issues on the repository.
