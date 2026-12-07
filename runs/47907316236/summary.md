| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D1-test | 0.60 | 0.38 | 0.38 | 0.46 | 0.32-0.61 | 0.25 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D2 | 0.10 | 0.07 | 0.07 | 0.08 | 0.00-0.19 | 0.63 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D2r | 0.17 | 0.07 | 0.07 | 0.10 | 0.00-0.23 | 0.33 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D3 | 0.86 | 0.46 | 0.46 | 0.60 | 0.40-0.78 | 0.12 | - | 0.0000 | - |
| C1 | claude-sonnet-5-5 | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | 4.54 | 0.0082 | 0.010284 |
| C1 | claude-sonnet-5-5 | 1 | D1-test | 0.69 | 0.95 | 0.95 | 0.80 | 0.71-0.89 | 0.42 | 4.54 | 0.0082 | 0.010284 |
| C1 | claude-sonnet-5-5 | 1 | D2 | 0.38 | 0.47 | 0.47* | 0.42 | 0.26-0.60 | 0.77 | 4.54 | 0.0082 | 0.010284 |
| C1 | claude-sonnet-5-5 | 1 | D2r | 1.00 | 0.97 | 0.97 | 0.98 | 0.95-1.00 | 0.00 | 4.54 | 0.0082 | 0.010284 |
| C1 | claude-sonnet-5-5 | 1 | D3 | 0.87 | 1.00 | 1.00 | 0.93 | 0.81-1.00 | 0.25 | 4.54 | 0.0082 | 0.010284 |
| C3 | claude-sonnet-5-5 | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | 6.52 | 0.0090 | 0.011488 |
| C3 | claude-sonnet-5-5 | 1 | D1-test | 0.79 | 0.93 | 0.93 | 0.85 | 0.77-0.93 | 0.25 | 6.52 | 0.0090 | 0.011488 |
| C3 | claude-sonnet-5-5 | 1 | D2 | 0.45 | 0.43 | 0.43* | 0.44 | 0.27-0.62 | 0.53 | 6.52 | 0.0090 | 0.011488 |
| C3 | claude-sonnet-5-5 | 1 | D2r | 1.00 | 0.97 | 0.97 | 0.98 | 0.95-1.00 | 0.00 | 6.52 | 0.0090 | 0.011488 |
| C3 | claude-sonnet-5-5 | 1 | D3 | 0.87 | 1.00 | 1.00 | 0.93 | 0.86-1.00 | 0.25 | 6.52 | 0.0090 | 0.011488 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C1|claude-sonnet-5-5: {'only_a': 0, 'only_b': 69, 'p_value': 0.0, 'n_pairs': 113}
McNemar C0|semgrep+pylint vs C3|claude-sonnet-5-5: {'only_a': 0, 'only_b': 67, 'p_value': 0.0, 'n_pairs': 113}
McNemar C1|claude-sonnet-5-5 vs C3|claude-sonnet-5-5: {'only_a': 5, 'only_b': 3, 'p_value': 0.7265625, 'n_pairs': 113}
wrote 74 unmatched finding(s) to results/unmatched.yaml
