# Product backlog

MoSCoW-prioritised backlog for ReviewPilot. Requirements come from the report (FR1-FR23, NFR1-NFR10); evidence for
each is in [`traceability.md`](traceability.md) and the order of delivery in [`sprints.md`](sprints.md). Status as
of 12 December 2026.

## Functional requirements

| Item | Priority | Status | Release |
| --- | --- | --- | --- |
| FR1 Run on pull-request events, including pull requests from forks | Must | Done | 0.1.0; forks 0.7.0 |
| FR2 Review only added or changed lines of included file types | Must | Done | 0.1.0 |
| FR3 Logic, security and quality findings with location, severity, confidence, fix and CWE | Must | Done | 0.1.0 |
| FR4 Inline comments and one summary, COMMENT event only | Must | Done | 0.1.0 |
| FR5 Reject malformed, out-of-diff or below-threshold findings | Must | Done | 0.1.0 |
| FR6 Never re-post a finding | Must | Done | 0.1.0 |
| FR7 YAML configuration | Must | Done | 0.1.0 |
| FR8 Repository context | Should | Done | 0.1.0; deep context 0.7.0 |
| FR9 Semgrep and Pylint hints | Should | Done | 0.1.0 |
| FR10 Optional verifier | Could | Done | 0.1.0 |
| FR11 Optional read-only agent tools | Could | Done | 0.1.0 |
| FR12 Several providers, including a local model | Should | Done | 0.1.0; local runner 0.5.0 |
| FR13 Record every run | Must | Done | 0.1.0 |
| FR14 Run any set, condition and model with repetitions | Must | Done | 0.3.0 |
| FR15 Precision, recall and F1 with confidence intervals | Must | Done | 0.3.0 |
| FR16 LLM judge checked against people | Should | In progress: 95 items to label, 50 by a second rater | 0.3.0 |
| FR17 Dashboard | Should | Done | 0.1.0 |
| FR18 Approve, request changes, commit or merge | Won't | Never built | - |
| FR19 Review only new commits; one-click suggestions | Should | Done | 0.7.0 |
| FR20 Fall back to a second model | Should | Done | 0.7.0 |
| FR21 Whole-pull-request summary and cross-file problems | Could | Done | 0.7.0 |
| FR22 Answer replies; withdraw wrong comments | Could | Done | 0.7.0 |
| FR23 Stop repeating rejected kinds of comment | Could | Done | 0.7.0 |

## Non-functional requirements

| Item | Target | Status |
| --- | --- | --- |
| NFR1 Performance | Median review under 60 s | Met on live reviews (33 s); larger pull requests to be timed |
| NFR2 Cost | Under £0.05 per review | Met ($0.0005) |
| NFR3 Security | Untrusted text never followed; least privilege | Controls in place and audited; H5 not supported (3 of 136 reviews missed the real defect under injection) |
| NFR4 Precision | 70% on seeded defects | Met (0.81) |
| NFR5 Reliability | One failure does not stop a review | Met |
| NFR6 Reproducibility | Frozen, versioned evaluation | Met |
| NFR7 Maintainability | Coverage 80%, Pylint 9/10 | Met (93%, 10/10) |
| NFR8 Usability | SUS of at least 68 | To do: user study after ethics approval |
| NFR9 Privacy | Only the diff and bounded context leave the runner | Met |
| NFR10 Portability | Install with one `uses:` line | Met |

## Remaining work

| Item | Priority | Milestone |
| --- | --- | --- |
| Ethics application (user study and field pilot) | Must | M2, week 7 |
| Design sign-off | Must | M2, week 7 |
| Human labelling and second rater | Must | M3 |
| Development round, then freeze 0.7.0 | Must | 10 January |
| Claude runs on the ten D1-ext cases | Must | 10 January |
| Pre-registered test (C7, C8, C3e, C3x3) | Must | M5 |
| User study (8-12 participants) | Must | M5 |
| Field pilot on two or three repositories | Should | M5 |
| Live demonstration of the 0.7.0 features | Must | M6 |
| Final report | Must | M6 |
