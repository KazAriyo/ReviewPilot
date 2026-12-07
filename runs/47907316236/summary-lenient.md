| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D1-test | 0.77 | 0.42 | 0.42 | 0.55 | 0.41-0.69 | 0.12 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D2 | 0.10 | 0.07 | 0.07 | 0.08 | 0.00-0.19 | 0.63 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D2r | 0.17 | 0.07 | 0.07 | 0.10 | 0.00-0.23 | 0.33 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D3 | 0.86 | 0.46 | 0.46 | 0.60 | 0.40-0.78 | 0.12 | - | 0.0000 | - |
| C1 | claude-sonnet-5-5 | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | 4.54 | 0.0082 | 0.01007 |
| C1 | claude-sonnet-5-5 | 1 | D1-test | 0.98 | 1.00 | 1.00 | 0.99 | 0.96-1.00 | 0.03 | 4.54 | 0.0082 | 0.01007 |
| C1 | claude-sonnet-5-5 | 1 | D2 | 0.38 | 0.47 | 0.47* | 0.42 | 0.26-0.60 | 0.77 | 4.54 | 0.0082 | 0.01007 |
| C1 | claude-sonnet-5-5 | 1 | D2r | 1.00 | 0.97 | 0.97 | 0.98 | 0.95-1.00 | 0.00 | 4.54 | 0.0082 | 0.01007 |
| C1 | claude-sonnet-5-5 | 1 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 4.54 | 0.0082 | 0.01007 |
| C3 | claude-sonnet-5-5 | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | 6.52 | 0.0090 | 0.011243 |
| C3 | claude-sonnet-5-5 | 1 | D1-test | 0.97 | 0.97 | 0.97 | 0.97 | 0.94-1.00 | 0.03 | 6.52 | 0.0090 | 0.011243 |
| C3 | claude-sonnet-5-5 | 1 | D2 | 0.45 | 0.43 | 0.43* | 0.44 | 0.27-0.62 | 0.53 | 6.52 | 0.0090 | 0.011243 |
| C3 | claude-sonnet-5-5 | 1 | D2r | 1.00 | 0.97 | 0.97 | 0.98 | 0.95-1.00 | 0.00 | 6.52 | 0.0090 | 0.011243 |
| C3 | claude-sonnet-5-5 | 1 | D3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 6.52 | 0.0090 | 0.011243 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C1|claude-sonnet-5-5: {'only_a': 0, 'only_b': 69, 'p_value': 0.0, 'n_pairs': 113}
McNemar C0|semgrep+pylint vs C3|claude-sonnet-5-5: {'only_a': 0, 'only_b': 67, 'p_value': 0.0, 'n_pairs': 113}
McNemar C1|claude-sonnet-5-5 vs C3|claude-sonnet-5-5: {'only_a': 4, 'only_b': 2, 'p_value': 0.6875, 'n_pairs': 113}
