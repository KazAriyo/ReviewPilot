# Changelog

Versions follow semantic versioning. Each released version is frozen as a `frozen/vX.Y` branch before any
evaluation that uses it.

## 0.8.0 (30 December 2026, `frozen/v0.8`)

### Added
- Three viewpoints (`features.viewpoints`, condition C10): the ordinary review, one that compares the change with its
  callers, overridden methods and similar code, and one that reads it path by path, run in parallel and merged. Each
  comment says how many of the reviews agreed, and only comments that two of them make are posted on the code. Off by
  default: its confirming test (`docs/preregistration-viewpoints.md`) was withdrawn to stop API spending.
- Repeated, merged reviews (`features.repeat`, condition C9).
- `reviewpilot review --format markdown` shows a local review as it would look on GitHub; `reviewpilot --version`.
- `analysis/baseline_check.py` compares the static baseline with stock Bandit, Pylint and Ruff.

### Fixed
- A model outage no longer fails the check of a one-file pull request: the review says that a part was not reviewed.
- The prompt no longer says that repository context comes from the base commit; it comes from the checkout.
- Evaluation only: a judge's verdict is read when its reason breaks the JSON, and scoring an earlier run again keeps all
  of its reviews and verdicts. The evaluation workflow keeps the reviews of a job that stops and continues from them
  (`reuse_run`).
- The dashboard shows the study on 107 recent bugs beside the main evaluation.

## 0.7.0 (29 December 2026, `frozen/v0.7`)

The prompts of all 458 benchmark cases are unchanged by the fixes below, so the published results still apply.

### Removed (16 December 2026)

Every feature was checked against its evidence. Removed from the product, with the evaluated code kept on its
branch: the verifier and agent tools (`frozen/v0.3`), witnesses (`frozen/v0.6.1`), merged samples, the deliberate
prompt, thinking, rich and deep context, related tests and history, the whole-pull-request pass, replies, learning
from feedback and the fork workflows (`archive/before-simplification`). Settings from earlier versions are ignored
with a notice. The C7 study is withdrawn before any test run; the escalation test (H16, H17) stands.

### Added
- Prices for Claude Opus 5.6 and Claude Sonnet 5.6, and `--max-output-tokens` for evaluation runs.
- Escalation of doubtful or silent reviews to a stronger model (`features.escalate`, condition C3e), off until its
  registered test.
- Incremental reviews of new commits and one-click GitHub suggestions (`incremental`, `suggest_changes`).
- Fallback to a second model when the first fails (`fallback`).
- A results dashboard that opens on the main evaluation with no arguments, and a view of what every reviewer said
  about one change.
- `study/`: one command builds the user-study repository; answer keys are fixed before the first participant.
- Product backlog (`docs/backlog.md`) and sprint log (`docs/sprints.md`) mapping each requirement to the release that
  delivered it.
- User-study, field-pilot and second-rater analysis scripts.

### Security
- The configuration is read from the pull request's base commit, so a pull request cannot change its own model
  endpoint and capture the API key.
- Only ReviewPilot's own bot account can mark what was reviewed or already reported; a pull-request author can no
  longer skip commits or silence findings with look-alike comments or markers.
- The diff parser follows each hunk's line counts, so content lines that look like file headers cannot hide code.
- File names cannot become command-line options for Semgrep or Pylint.
- File names are fenced as untrusted in prompts; HTML, hidden markers, `www.` links and
  every form of @-mention are neutralised in posted text.
- A report of a prompt-injection attempt is never merged with another finding. The merge is the likely cause of the
  three reviews in the main evaluation that reported the attack but not the defect beside it.
- Form feeds and other unusual line breaks can no longer hide code from the reviewer or shift line numbers.
- The weakness id must be a CWE number; links rebuilt from entities or reference definitions, mentions after an
  underscore and keys split by a hidden comment are neutralised.

### Fixed
- Findings partly outside the diff are narrowed to the changed lines instead of making GitHub refuse the review.
- Malformed model answers, a failed escalation and API rate limits no longer stop a review.
- A review with failed parts no longer records its commit, so the next push retries them.
- Very large generated files are skipped and reported instead of sent whole to the model.
- An answer that was cut off or could not be read is reported as unread, never as "No issues found".
- The default `max_output_tokens` is 4000, the value used in the evaluation (was 2000).
- When the stronger model cannot be reached the first review is kept and the summary says so; an evaluation counts it
  as failed.
- The workflows check out the pull request's head, the commit its diff describes, instead of the merge commit.
- Repeats are recognised by overlap or by a similar title nearby, so a new defect beside an old comment is posted.
- Files with non-ASCII names are reviewed; one unreadable file no longer stops context for the whole repository.
- Over-long messages, a numeric CWE or a missing file name no longer lose a finding.
- An evaluation without an API key stops at once, and an empty diff is reported as nothing to review.
- The dashboard scores any benchmark file and lets live reviews be read.
- Dropped GitHub connections are retried and a review is never posted twice; Semgrep failures no longer stop a review.
- Findings over `max_comments` are counted in the summary; one-click suggestions appear only when switched on.
- Every dropped or merged finding is kept in the run's record with its reason.
- The registered escalation analysis stops unless each of the 107 bugs in `benchmark/escalation_test.txt` has three
  judged reviews in each arm; the offline escalation interval resamples bugs, not (setup, bug) pairs.
- User study: the analysis also compares within the two arrangements of the crossover and checks usability against the
  whole interval (both proposed to the supervisor beside the approved rules), and refuses to run while an answer key is incomplete.
- Evaluation: failed reviews are left out of the scores and counted, a repeated command continues where it stopped, and
  verdicts already paid for survive a judge failure.

### Changed
- A missing or invalid configuration file given on the command line is an error.
- A finding counts as doubtful for escalation below a fixed 0.6, as registered, whatever `inline_min_confidence` is.
- Unknown configuration keys are refused with an error. The `demo` provider shows the review format without a key.

## 0.6.1 (8 December 2026)
- Real-bug validation logs the import check instead of blocking; four cases repeated under deviation 11 of the
  witness pre-registration.

## 0.6.0 (8 December 2026)
- Witness-gated review (condition C6): a comment is backed by a generated test that must fail on the pull request.
- Witness tests run in a sandbox, apart from the review itself.

## 0.5.0 (7 December 2026)
- Recent real bugs fixed after the training cutoff (D5), injection-report scoring, Holm correction and a
  local-model runner.

## 0.4.0 (7 December 2026)
- Context-dependent defects in real project code with clean counterparts (D4, D4-clean).

## 0.3.0 (7 December 2026)
- Frozen for the main evaluation: prompts, conditions C0-C5 and the seeded, real-bug and injection sets.

## 0.1.0 (4 December 2026)
- Review pipeline, GitHub Action, evaluation harness and dashboard.
