| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D1-dev | 1.00 | 0.67 | 0.67 | 0.80 | 0.55-0.95 | 0.00 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.85 | - | 0.0000 | - |
| C6 | claude-haiku-5-5 | 1 | D1-dev | 0.82 | 1.00 | 1.00 | 0.90 | 0.81-1.00 | 0.22 | 10.55 | 0.0014 | 0.002406 |
| C6 | claude-haiku-5-5 | 1 | D5 | 0.33 | 0.20 | 0.20 | 0.25 | 0.00-0.56 | 0.40 | 10.55 | 0.0014 | 0.002406 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C6|claude-haiku-5-5: {'only_a': 0, 'only_b': 5, 'p_value': 0.0625, 'n_pairs': 19, 'p_holm': 0.0625}
wrote 62 unmatched finding(s) to results/unmatched.yaml
