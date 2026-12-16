# Changelog

Versions follow semantic versioning. Each released version is frozen as a `frozen/vX.Y` branch before any
evaluation that uses it.

## Unreleased (0.7.0, freeze planned for 10 January 2027)

### Removed (16 December 2026)

Every feature was checked against its evidence. Removed from the product, with the evaluated code kept on its
branch: the verifier and agent tools (`frozen/v0.3`), witnesses (`frozen/v0.6.1`), merged samples, the deliberate
prompt, thinking, rich and deep context, related tests and history, the whole-pull-request pass, replies, learning
from feedback and the fork workflows (`archive/before-simplification`). Settings from earlier versions are ignored
with a notice. The C7 study is withdrawn before any test run; the escalation test (H16, H17) stands.

### Added
- Escalation of doubtful or silent reviews to a stronger model (`escalation`, condition C3e).
- Deeper context: definitions of classes and attributes a change uses, tests that exercise the changed functions,
  and the recent history of changed files (`deep_context`, `related_tests`, `history`; condition C8).
- Whole-pull-request pass with a walkthrough and a list of callers a changed signature may break (`pr_pass`).
- Answers to developers' replies, with withdrawal of wrong comments (`conversation`).
- Learning from rejected comments: similar new findings move to the summary (`learn_from_feedback`).
- Incremental reviews of new commits and one-click GitHub suggestions (`incremental`, `suggest_changes`).
- Fallback to a second model when the first fails (`fallback`).
- Reviews of pull requests from forks through two optional workflows, without exposing secrets to fork code.
- Product backlog (`docs/backlog.md`) and sprint log (`docs/sprints.md`) mapping each requirement to the release that delivered it.
- Merged reviews from several samples (`samples`, condition C3x3), and the careful-reasoning switches of C7.
- User-study, field-pilot and second-rater analysis scripts.

### Security
- The configuration is read from the pull request's base commit, so a pull request cannot change its own model
  endpoint and capture the API key.
- Only ReviewPilot's own bot account can mark what was reviewed or already reported; a pull-request author can no
  longer skip commits or silence findings with look-alike comments or markers.
- The diff parser follows each hunk's line counts, so content lines that look like file headers cannot hide code.
- File names cannot become command-line options for Semgrep or Pylint, and replies read code only inside the
  workspace.
- File names and verifier candidates are fenced as untrusted in prompts; HTML, hidden markers, `www.` links and
  every form of @-mention are neutralised in posted text.
- Team feedback counts only votes from collaborators and is limited to the same folder.

### Fixed
- Findings partly outside the diff are narrowed to the changed lines instead of making GitHub refuse the review.
- Malformed model answers, a failed escalation and API rate limits no longer stop a review.
- A review with failed parts no longer records its commit, so the next push retries them.
- Very large generated files are skipped and reported instead of sent whole to the model.

### Changed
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
