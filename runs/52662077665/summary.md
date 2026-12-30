| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.54 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D6 | 0.03 | 0.02 | 0.02 | 0.03 | 0.00-0.06 | 0.63 | - | 0.0000 | - |
| C10 | claude-haiku-5-5 | 1 | 5 | D5 | 0.27 | 0.47 | 0.47 | 0.34 | 0.24-0.45 | 1.30 | 16.24 | 0.0038 | 0.006958 |
| C10 | claude-haiku-5-5 | 1 | 5 | D6 | 0.34 | 0.63 | 0.63 | 0.44 | 0.33-0.56 | 1.22 | 16.24 | 0.0038 | 0.006958 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
McNemar C0|semgrep+pylint vs C10|claude-haiku-5-5: {'only_a': 0, 'only_b': 56, 'p_value': 0.0, 'n_pairs': 102, 'p_holm': 0.0}
wrote 145 unmatched finding(s) to results/unmatched.yaml
