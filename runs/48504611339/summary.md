| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D6 | 0.35 | 0.20 | 0.00* | 0.25 | 0.16-0.34 | 0.36 | - | 0.0000 | - |
| C3 | gpt-oss:20b | 1 | D6 | 0.61 | 0.28 | 0.00* | 0.38 | 0.23-0.52 | 0.17 | 191.76 | 0.0000 | 0.0 |
| C8 | gpt-oss:20b | 1 | D6 | 0.55 | 0.28 | 0.00* | 0.37 | 0.20-0.52 | 0.23 | 215.63 | 0.0000 | 0.0 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C3|gpt-oss:20b: {'only_a': 3, 'only_b': 6, 'p_value': 0.5078125, 'n_pairs': 40, 'p_holm': 1.0}
McNemar C0|semgrep+pylint vs C8|gpt-oss:20b: {'only_a': 4, 'only_b': 7, 'p_value': 0.548828125, 'n_pairs': 40, 'p_holm': 1.0}
McNemar C3|gpt-oss:20b vs C8|gpt-oss:20b: {'only_a': 5, 'only_b': 5, 'p_value': 1.0, 'n_pairs': 40, 'p_holm': 1.0}
wrote 106 unmatched finding(s) to results/unmatched.yaml
