| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.54 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D6 | 0.05 | 0.03 | 0.03 | 0.04 | 0.00-0.08 | 0.59 | - | 0.0000 | - |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
wrote 67 unmatched finding(s) to results/unmatched.yaml
