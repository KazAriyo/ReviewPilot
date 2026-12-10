| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D1-ext | 0.80 | 0.40 | 0.40 | 0.53 | 0.17-0.82 | 0.10 | - | 0.0000 | - |
| C1 | gpt-oss:20b | 1 | D1-ext | 1.00 | 0.90 | 0.90 | 0.95 | 0.82-1.00 | 0.00 | 102.29 | 0.0000 | 0.0 |
| C3 | gpt-oss:20b | 1 | D1-ext | 1.00 | 0.90 | 0.90 | 0.95 | 0.82-1.00 | 0.00 | 113.1 | 0.0000 | 0.0 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C1|gpt-oss:20b: {'only_a': 1, 'only_b': 6, 'p_value': 0.125, 'n_pairs': 10, 'p_holm': 0.25}
McNemar C0|semgrep+pylint vs C3|gpt-oss:20b: {'only_a': 0, 'only_b': 5, 'p_value': 0.0625, 'n_pairs': 10, 'p_holm': 0.1875}
McNemar C1|gpt-oss:20b vs C3|gpt-oss:20b: {'only_a': 1, 'only_b': 1, 'p_value': 1.0, 'n_pairs': 10, 'p_holm': 1.0}
