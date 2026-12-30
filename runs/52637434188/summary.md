| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.54 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D6 | 0.05 | 0.03 | 0.03 | 0.04 | 0.00-0.08 | 0.59 | - | 0.0000 | - |
| C3 | claude-haiku-5-5 | 1 | 0 | D5 | 0.42 | 0.38 | 0.38 | 0.40 | 0.29-0.52 | 0.53 | 7.39 | 0.0009 | 0.002196 |
| C3 | claude-haiku-5-5 | 1 | 0 | D6 | 0.48 | 0.45 | 0.43* | 0.46 | 0.33-0.60 | 0.49 | 7.39 | 0.0009 | 0.002196 |
| C3 | claude-haiku-5-5 | 2 | 0 | D5 | 0.37 | 0.33 | 0.33 | 0.35 | 0.23-0.47 | 0.57 | 7.7 | 0.0009 | 0.002574 |
| C3 | claude-haiku-5-5 | 2 | 0 | D6 | 0.44 | 0.39 | 0.39 | 0.41 | 0.28-0.55 | 0.49 | 7.7 | 0.0009 | 0.002574 |
| C3 | claude-haiku-5-5 | 3 | 0 | D5 | 0.38 | 0.36 | 0.36 | 0.37 | 0.26-0.50 | 0.59 | 7.13 | 0.0009 | 0.002184 |
| C3 | claude-haiku-5-5 | 3 | 0 | D6 | 0.47 | 0.49 | 0.47* | 0.48 | 0.35-0.61 | 0.55 | 7.13 | 0.0009 | 0.002184 |
| C3e | claude-haiku-5-5 | 1 | 0 | D5 | 0.39 | 0.40 | 0.40 | 0.39 | 0.28-0.52 | 0.62 | 13.81 | 0.0134 | 0.029862 |
| C3e | claude-haiku-5-5 | 1 | 0 | D6 | 0.45 | 0.51 | 0.49* | 0.48 | 0.35-0.61 | 0.61 | 13.81 | 0.0134 | 0.029862 |
| C3e | claude-haiku-5-5 | 2 | 0 | D5 | 0.39 | 0.43 | 0.43 | 0.41 | 0.30-0.53 | 0.67 | 14.82 | 0.0146 | 0.032568 |
| C3e | claude-haiku-5-5 | 2 | 0 | D6 | 0.39 | 0.47 | 0.43* | 0.43 | 0.30-0.56 | 0.73 | 14.82 | 0.0146 | 0.032568 |
| C3e | claude-haiku-5-5 | 3 | 0 | D5 | 0.38 | 0.45 | 0.45 | 0.41 | 0.29-0.53 | 0.74 | 12.72 | 0.0126 | 0.026967 |
| C3e | claude-haiku-5-5 | 3 | 0 | D6 | 0.39 | 0.49 | 0.49 | 0.44 | 0.31-0.56 | 0.76 | 12.72 | 0.0126 | 0.026967 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
McNemar C0|semgrep+pylint vs C3e|claude-haiku-5-5: {'only_a': 0, 'only_b': 46, 'p_value': 0.0, 'n_pairs': 107, 'p_holm': 0.0}
McNemar C0|semgrep+pylint vs C3|claude-haiku-5-5: {'only_a': 0, 'only_b': 40, 'p_value': 0.0, 'n_pairs': 107, 'p_holm': 0.0}
McNemar C3e|claude-haiku-5-5 vs C3|claude-haiku-5-5: {'only_a': 9, 'only_b': 3, 'p_value': 0.1459960938, 'n_pairs': 107, 'p_holm': 0.1459960938}
wrote 271 unmatched finding(s) to results/unmatched.yaml
