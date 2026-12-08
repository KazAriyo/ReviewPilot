| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D1-test | 0.60 | 0.38 | 0.38 | 0.46 | 0.32-0.61 | 0.25 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D2 | 0.10 | 0.07 | 0.07 | 0.08 | 0.00-0.19 | 0.63 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D4 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.35 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D4-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.14 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.85 | - | 0.0000 | - |
| C6 | gpt-oss:20b | 1 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | 160.21 | 0.0000 | 0.0 |
| C6 | gpt-oss:20b | 1 | D1-test | 0.93 | 0.70 | 0.70 | 0.80 | 0.69-0.89 | 0.05 | 160.21 | 0.0000 | 0.0 |
| C6 | gpt-oss:20b | 1 | D2 | 0.17 | 0.07 | 0.07 | 0.10 | 0.00-0.30 | 0.33 | 160.21 | 0.0000 | 0.0 |
| C6 | gpt-oss:20b | 1 | D4 | 0.90 | 0.45 | 0.45 | 0.60 | 0.36-0.79 | 0.05 | 160.21 | 0.0000 | 0.0 |
| C6 | gpt-oss:20b | 1 | D4-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.00 | 160.21 | 0.0000 | 0.0 |
| C6 | gpt-oss:20b | 1 | D5 | 0.20 | 0.05 | 0.05 | 0.08 | 0.02-0.15 | 0.19 | 160.21 | 0.0000 | 0.0 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C6|gpt-oss:20b: {'only_a': 5, 'only_b': 32, 'p_value': 7.4275e-06, 'n_pairs': 158, 'p_holm': 7.4275e-06}
wrote 94 unmatched finding(s) to results/unmatched.yaml
