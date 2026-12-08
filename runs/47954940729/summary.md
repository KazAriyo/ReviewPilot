| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D1-dev | 1.00 | 0.67 | 0.67 | 0.80 | 0.55-0.95 | 0.00 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.85 | - | 0.0000 | - |
| C6 | claude-haiku-5-5 | 1 | D1-dev | 0.67 | 0.89 | 0.89 | 0.76 | 0.56-0.93 | 0.44 | 9.97 | 0.0014 | 0.002334 |
| C6 | claude-haiku-5-5 | 1 | D5 | 0.43 | 0.30 | 0.30 | 0.35 | 0.00-0.67 | 0.40 | 9.97 | 0.0014 | 0.002334 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C6|claude-haiku-5-5: {'only_a': 1, 'only_b': 6, 'p_value': 0.125, 'n_pairs': 19, 'p_holm': 0.125}
wrote 66 unmatched finding(s) to results/unmatched.yaml
