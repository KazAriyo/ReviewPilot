| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D1-ext | 0.50 | 0.30 | 0.30 | 0.38 | 0.00-0.63 | 0.30 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D3 | 0.86 | 0.46 | 0.46 | 0.60 | 0.40-0.78 | 0.12 | - | 0.0000 | - |
| C3 | claude-haiku-5-5 | 1 | 0 | D1-ext | 0.64 | 0.70 | 0.70 | 0.67 | 0.36-1.00 | 0.40 | 5.43 | 0.0005 | 0.000448 |
| C3 | claude-haiku-5-5 | 1 | 0 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.43 | 0.0005 | 0.000448 |
| C3 | claude-haiku-5-5 | 2 | 0 | D1-ext | 0.64 | 0.70 | 0.70 | 0.67 | 0.38-0.90 | 0.40 | 5.7 | 0.0005 | 0.000457 |
| C3 | claude-haiku-5-5 | 2 | 0 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.7 | 0.0005 | 0.000457 |
| C3 | claude-haiku-5-5 | 3 | 0 | D1-ext | 0.67 | 0.80 | 0.80 | 0.73 | 0.48-0.95 | 0.40 | 5.83 | 0.0005 | 0.000434 |
| C3 | claude-haiku-5-5 | 3 | 0 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.83 | 0.0005 | 0.000434 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
McNemar C0|semgrep+pylint vs C3|claude-haiku-5-5: {'only_a': 1, 'only_b': 12, 'p_value': 0.0034179688, 'n_pairs': 23, 'p_holm': 0.0034179688}
wrote 13 unmatched finding(s) to results/unmatched.yaml
