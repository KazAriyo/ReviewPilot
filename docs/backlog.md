# Product backlog

MoSCoW-prioritised backlog for ReviewPilot. Requirements come from the report (FR1-FR23, NFR1-NFR10); evidence for
each is in [`traceability.md`](traceability.md) and the order of delivery in [`sprints.md`](sprints.md). Status as
of 18 December 2026.

## Functional requirements

| Item | Priority | Status | Release |
| --- | --- | --- | --- |
| FR1 Run on pull-request events (forks skipped: no secrets) | Must | Done | 0.1.0 |
| FR2 Review only added or changed lines of included file types | Must | Done | 0.1.0 |
| FR3 Logic, security and quality findings with location, severity, confidence, fix and CWE | Must | Done | 0.1.0 |
| FR4 Inline comments and one summary, COMMENT event only | Must | Done | 0.1.0 |
| FR5 Reject malformed, out-of-diff or below-threshold findings | Must | Done | 0.1.0 |
| FR6 Never re-post a finding | Must | Done | 0.1.0 |
| FR7 YAML configuration | Must | Done | 0.1.0 |
| FR8 Repository context | Should | Done | 0.1.0 |
| FR9 Semgrep and Pylint hints | Should | Done | 0.1.0 |
| FR10 Optional verifier | Could | Evaluated (C4), removed in week 7: recall cost | 0.1.0 to 0.6.1 |
| FR11 Optional read-only agent tools | Could | Evaluated (C5), removed in week 7: no effect | 0.1.0 to 0.6.1 |
| FR12 Several providers, including a local model | Should | Done | 0.1.0; local runner 0.5.0 |
| FR13 Record every run | Must | Done | 0.1.0 |
| FR14 Run any set, condition and model with repetitions | Must | Done | 0.3.0 |
| FR15 Precision, recall and F1 with confidence intervals | Must | Done | 0.3.0 |
| FR16 LLM judge checked against people | Should | In progress: 95 items to label, 50 by the supervisor as second rater | 0.3.0 |
| FR17 Dashboard | Should | Done | 0.1.0 |
| FR18 Approve, request changes, commit or merge | Won't | Never built | - |
| FR19 Review only new commits; one-click suggestions | Should | Done | 0.7.0 |
| FR20 Fall back to a second model | Should | Done | 0.7.0 |
| FR21 Whole-pull-request summary and cross-file problems | Won't | Built, removed in week 7 before release: unmeasured | - |
| FR22 Answer replies; withdraw wrong comments | Won't | As FR21 | - |
| FR23 Stop repeating rejected kinds of comment | Won't | As FR21 | - |

## Non-functional requirements

| Item | Target | Status |
| --- | --- | --- |
| NFR1 Performance | Median review under 60 s | Met on twelve live reviews (median 32 s); larger pull requests to be timed |
| NFR2 Cost | Under £0.05 per review | Met ($0.0006) |
| NFR3 Security | Untrusted text never followed; least privilege | Controls in place and audited; H5 not supported (3 of 136 reviews lacked the real defect beside the attack report, most likely merged by ReviewPilot; fixed, rerun due) |
| NFR4 Precision | 70% on seeded defects | Met (0.81) |
| NFR5 Reliability | One failure does not stop a review | Met |
| NFR6 Reproducibility | Frozen, versioned evaluation | Met |
| NFR7 Maintainability | Coverage 80%, Pylint 9/10 | Met (96%, 10/10) |
| NFR8 Usability | SUS of at least 68 | To do: user study in weeks 10-14 (ethics approved in week 7) |
| NFR9 Privacy | Only the diff and bounded context leave the runner | Met |
| NFR10 Portability | Install with one `uses:` line | Met |

## Remaining work

| Item | Priority | Milestone |
| --- | --- | --- |
| Human labelling; the supervisor labels 50 items as second rater | Must | M3, by week 10 |
| Development round, then freeze 0.7.0 | Must | 10 January |
| Claude runs on the ten D1-ext cases | Must | 10 January |
| Pre-registered escalation test (C3e against C3, H16 and H17) | Must | M5 |
| User study (8-12 participants), weeks 10-14 | Must | M5 |
| Field pilot on two or three repositories, weeks 10-14 | Should | M5 |
| Live demonstration of the 0.7.0 features | Must | M6 |
| Final report | Must | M6 |
