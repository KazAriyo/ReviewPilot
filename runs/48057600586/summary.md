| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D6 | 0.35 | 0.20 | 0.00* | 0.25 | 0.16-0.33 | 0.37 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D6-fixed | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.66 | - | 0.0000 | - |
| C7b | gpt-oss:20b | 1 | D6 | 0.59 | 0.28 | 0.00* | 0.38 | 0.20-0.54 | 0.19 | 195.98 | 0.0000 | 0.0 |
| C7b | gpt-oss:20b | 1 | D6-fixed | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.33 | 195.98 | 0.0000 | 0.0 |
| C7c | gpt-oss:20b | 1 | D6 | 0.72 | 0.50 | 0.00* | 0.59 | 0.44-0.72 | 0.19 | 193.76 | 0.0000 | 0.0 |
| C7c | gpt-oss:20b | 1 | D6-fixed | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.53 | 193.76 | 0.0000 | 0.0 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C7b|gpt-oss:20b: {'only_a': 4, 'only_b': 7, 'p_value': 0.548828125, 'n_pairs': 36, 'p_holm': 0.548828125}
McNemar C0|semgrep+pylint vs C7c|gpt-oss:20b: {'only_a': 2, 'only_b': 13, 'p_value': 0.0073852539, 'n_pairs': 36, 'p_holm': 0.0221557617}
McNemar C7b|gpt-oss:20b vs C7c|gpt-oss:20b: {'only_a': 4, 'only_b': 12, 'p_value': 0.0768127441, 'n_pairs': 36, 'p_holm': 0.1536254882}
wrote 202 unmatched finding(s) to results/unmatched.yaml
