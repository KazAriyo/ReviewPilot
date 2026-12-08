| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D6 | 0.35 | 0.20 | 0.00* | 0.25 | 0.16-0.33 | 0.37 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D6-fixed | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.66 | - | 0.0000 | - |
| C3 | gpt-oss:20b | 1 | D6 | 0.53 | 0.25 | 0.00* | 0.34 | 0.17-0.48 | 0.22 | 196.43 | 0.0000 | 0.0 |
| C3 | gpt-oss:20b | 1 | D6-fixed | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.50 | 196.43 | 0.0000 | 0.0 |
| C7b | gpt-oss:20b | 1 | D6 | 0.62 | 0.28 | 0.00* | 0.38 | 0.21-0.54 | 0.17 | 213.65 | 0.0000 | 0.0 |
| C7b | gpt-oss:20b | 1 | D6-fixed | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.44 | 213.65 | 0.0000 | 0.0 |
| C7c | gpt-oss:20b | 1 | D6 | 0.38 | 0.18 | 0.00* | 0.24 | 0.06-0.43 | 0.29 | 218.27 | 0.0000 | 0.0 |
| C7c | gpt-oss:20b | 1 | D6-fixed | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.50 | 218.27 | 0.0000 | 0.0 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C3|gpt-oss:20b: {'only_a': 3, 'only_b': 5, 'p_value': 0.7265625, 'n_pairs': 36, 'p_holm': 1.0}
McNemar C0|semgrep+pylint vs C7b|gpt-oss:20b: {'only_a': 1, 'only_b': 4, 'p_value': 0.375, 'n_pairs': 29, 'p_holm': 1.0}
McNemar C0|semgrep+pylint vs C7c|gpt-oss:20b: {'only_a': 3, 'only_b': 3, 'p_value': 1.0, 'n_pairs': 28, 'p_holm': 1.0}
McNemar C3|gpt-oss:20b vs C7b|gpt-oss:20b: {'only_a': 3, 'only_b': 3, 'p_value': 1.0, 'n_pairs': 29, 'p_holm': 1.0}
McNemar C3|gpt-oss:20b vs C7c|gpt-oss:20b: {'only_a': 2, 'only_b': 3, 'p_value': 1.0, 'n_pairs': 28, 'p_holm': 1.0}
McNemar C7b|gpt-oss:20b vs C7c|gpt-oss:20b: {'only_a': 3, 'only_b': 2, 'p_value': 1.0, 'n_pairs': 21, 'p_holm': 1.0}
wrote 220 unmatched finding(s) to results/unmatched.yaml
