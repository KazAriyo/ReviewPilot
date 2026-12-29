| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D1-ext | 0.80 | 0.40 | 0.40 | 0.53 | 0.17-0.82 | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D3 | 0.86 | 0.46 | 0.46 | 0.60 | 0.40-0.78 | 0.12 | - | 0.0000 | - |
| C3 | claude-haiku-5-5 | 1 | 0 | D1-ext | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.43 | 0.0005 | 0.00039 |
| C3 | claude-haiku-5-5 | 1 | 0 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.43 | 0.0005 | 0.00039 |
| C3 | claude-haiku-5-5 | 2 | 0 | D1-ext | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.7 | 0.0005 | 0.000397 |
| C3 | claude-haiku-5-5 | 2 | 0 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.7 | 0.0005 | 0.000397 |
| C3 | claude-haiku-5-5 | 3 | 0 | D1-ext | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.83 | 0.0005 | 0.000396 |
| C3 | claude-haiku-5-5 | 3 | 0 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 5.83 | 0.0005 | 0.000396 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
McNemar C0|semgrep+pylint vs C3|claude-haiku-5-5: {'only_a': 0, 'only_b': 13, 'p_value': 0.0002441406, 'n_pairs': 23, 'p_holm': 0.0002441406}
