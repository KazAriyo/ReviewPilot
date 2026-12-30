| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D2 | 0.62 | 0.27 | 0.00* | 0.37 | 0.18-0.55 | 0.17 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D5 | 0.32 | 0.15 | 0.00* | 0.20 | 0.12-0.30 | 0.32 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D6 | 0.35 | 0.20 | 0.00* | 0.25 | 0.16-0.34 | 0.36 | - | 0.0000 | - |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
wrote 134 unmatched finding(s) to results/unmatched.yaml
