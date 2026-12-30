| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.54 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D6 | 0.05 | 0.03 | 0.03 | 0.04 | 0.00-0.08 | 0.59 | - | 0.0000 | - |
| C3 | claude-opus-5-6 | 1 | 0 | D5 | 0.49 | 0.38 | 0.38 | 0.43 | 0.29-0.55 | 0.40 | 8.7 | 0.0284 | 0.068946 |
| C3 | claude-opus-5-6 | 1 | 0 | D6 | 0.56 | 0.45 | 0.45 | 0.50 | 0.36-0.64 | 0.35 | 8.7 | 0.0284 | 0.068946 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
McNemar C0|semgrep+pylint vs C3|claude-opus-5-6: {'only_a': 0, 'only_b': 43, 'p_value': 0.0, 'n_pairs': 107, 'p_holm': 0.0}
wrote 97 unmatched finding(s) to results/unmatched.yaml
