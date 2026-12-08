# Labelling guide

This guide is used, word for word, by the human labeller and by every model annotator. Label each item on its own
evidence. Do not look at any other label for the item, including the LLM judge's verdict, the benchmark's own label or
another annotator's answer.

Each item names a benchmark case. Its code is in `benchmark/cases/<case>/repo/`. You may read those files. Do not
open `case.yaml` or any other file outside `repo/`: they hold the benchmark's own labels. Do not run any code.

For every item record three things:

- **label**: one of the labels for the item's kind (below);
- **confidence**: `high`, `medium` or `low`;
- **reason**: one sentence that names the evidence, such as the line or condition that decides it.

Use `unsure` only when the evidence in the item and the case files cannot decide it. Do not use it for a close call;
pick the better-supported label and set confidence to `low`.

## Kind 1: judge items (J001-J108)

You see a review comment on a real bug and the developer's fix for that bug.

- **correct**: the comment describes the fault that the fix repairs. The wording may differ, and it may describe only
  the symptom, as long as acting on it would lead a developer to the same repair.
- **wrong_reason**: the comment points at or near the right lines but describes a different problem, or describes the
  fixed behaviour as the problem.

Judge the diagnosis, not the wording, length or politeness. A comment that names the right fault and adds a wrong
detail is still `correct` if the main claim matches the fix.

## Kind 2: witnessed comments (W001-W040)

You see a review comment and a test the reviewer wrote to support it. The test fails on the code. Read the code at the
named file and line. The question is whether the behaviour the comment describes is a real defect.

- **real_defect**: the behaviour exists in the code and a maintainer would reasonably accept a fix: a wrong result, a
  crash on input the code accepts, a broken contract stated in a docstring, type hint or nearby code, or a security
  weakness.
- **not_defect**: the behaviour is intended or documented, needs input the code does not accept or that callers never
  pass, is a matter of style, or the comment's claim about the code is false.

A failing test shows only that the code behaves as the comment says. It does not show that the behaviour is wrong.

## Kind 3: seeded matches (S001-S030)

You see a defect that was planted in the code on purpose, with its description, and a review comment at the same place.

- **describes**: the comment describes the planted defect, possibly in other words or as its symptom.
- **different_issue**: the comment is at the same place but is about something else.

## Output format

One JSON object per line, in item order:

```json
{"id": "J001", "label": "correct", "confidence": "high", "reason": "Names the dropped state change that the fix restores."}
```
