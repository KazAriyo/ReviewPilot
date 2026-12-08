| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D1-test | 0.60 | 0.38 | 0.38 | 0.46 | 0.32-0.61 | 0.25 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D2 | 0.10 | 0.07 | 0.07 | 0.08 | 0.00-0.19 | 0.63 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D4 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.35 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D4-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.14 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.85 | - | 0.0000 | - |
| C6 | claude-haiku-5-5 | 1 | D2 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 2.00 | 7.25 | 0.0021 | - |
| C6 | claude-haiku-5-5 | 1 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.67 | 7.25 | 0.0021 | - |
| C6 | claude-haiku-5-5 | 2 | D2 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 1.00 | 22.8 | 0.0033 | 0.013302 |
| C6 | claude-haiku-5-5 | 2 | D5 | 0.25 | 0.33 | 0.33 | 0.29 | 0.00-0.67 | 1.00 | 22.8 | 0.0033 | 0.013302 |
| C6 | claude-haiku-5-5 | 3 | D2 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 2.00 | 15.54 | 0.0028 | 0.011093 |
| C6 | claude-haiku-5-5 | 3 | D5 | 0.33 | 0.33 | 0.33 | 0.33 | 0.00-1.00 | 0.67 | 15.54 | 0.0028 | 0.011093 |
| C6 | claude-sonnet-5-5 | 1 | D2 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 18.54 | 0.0474 | 0.094842 |
| C6 | claude-sonnet-5-5 | 1 | D5 | 0.50 | 0.33 | 0.33 | 0.40 | 0.00-1.00 | 0.33 | 18.54 | 0.0474 | 0.094842 |
| C6 | gpt-oss:20b | 1 | D2 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.00 | 140.63 | 0.0000 | - |
| C6 | gpt-oss:20b | 1 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.67 | 140.63 | 0.0000 | - |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C6|claude-haiku-5-5: {'only_a': 0, 'only_b': 1, 'p_value': 1.0, 'n_pairs': 4, 'p_holm': 1.0}
McNemar C0|semgrep+pylint vs C6|claude-sonnet-5-5: {'only_a': 0, 'only_b': 2, 'p_value': 0.5, 'n_pairs': 4, 'p_holm': 1.0}
McNemar C0|semgrep+pylint vs C6|gpt-oss:20b: {'only_a': 0, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 4, 'p_holm': 1.0}
McNemar C6|claude-haiku-5-5 vs C6|claude-sonnet-5-5: {'only_a': 0, 'only_b': 1, 'p_value': 1.0, 'n_pairs': 4, 'p_holm': 1.0}
McNemar C6|claude-haiku-5-5 vs C6|gpt-oss:20b: {'only_a': 1, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 4, 'p_holm': 1.0}
McNemar C6|claude-sonnet-5-5 vs C6|gpt-oss:20b: {'only_a': 2, 'only_b': 0, 'p_value': 0.5, 'n_pairs': 4, 'p_holm': 1.0}
wrote 90 unmatched finding(s) to results/unmatched.yaml
