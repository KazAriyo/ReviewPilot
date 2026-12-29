| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D1-ext | 0.50 | 0.30 | 0.30 | 0.38 | 0.00-0.63 | 0.30 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D1-test | 0.60 | 0.38 | 0.38 | 0.46 | 0.32-0.61 | 0.25 | - | 0.0000 | - |
| C3 | claude-opus-5-6 | 1 | 0 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.00 | 4.12 | 0.0121 | 0.015844 |
| C3 | claude-opus-5-6 | 1 | 0 | D1-ext | 0.80 | 0.80 | 0.80 | 0.80 | 0.50-1.00 | 0.20 | 4.12 | 0.0121 | 0.015844 |
| C3 | claude-opus-5-6 | 1 | 0 | D1-test | 0.83 | 0.95 | 0.95 | 0.88 | 0.80-0.96 | 0.20 | 4.12 | 0.0121 | 0.015844 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
McNemar C0|semgrep+pylint vs C3|claude-opus-5-6: {'only_a': 1, 'only_b': 29, 'p_value': 5.77e-08, 'n_pairs': 50, 'p_holm': 5.77e-08}
wrote 24 unmatched finding(s) to results/unmatched.yaml
