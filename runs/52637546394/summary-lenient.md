| Condition | Model | Run | Failed | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | 0 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D1-ext | 0.80 | 0.40 | 0.40 | 0.53 | 0.17-0.82 | 0.10 | - | 0.0000 | - |
| C0 | semgrep+pylint | 1 | 0 | D1-test | 0.77 | 0.42 | 0.42 | 0.55 | 0.41-0.69 | 0.12 | - | 0.0000 | - |
| C3 | claude-opus-5-6 | 1 | 0 | D1-clean | 0.00 | 0.00 | 0.00 | 0.00 | - | 0.00 | 4.12 | 0.0121 | 0.014576 |
| C3 | claude-opus-5-6 | 1 | 0 | D1-ext | 1.00 | 1.00 | 1.00 | 1.00 | 1.00-1.00 | 0.00 | 4.12 | 0.0121 | 0.014576 |
| C3 | claude-opus-5-6 | 1 | 0 | D1-test | 0.98 | 1.00 | 1.00 | 0.99 | 0.96-1.00 | 0.03 | 4.12 | 0.0121 | 0.014576 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged. Failed reviews are left out of the scores.
McNemar C0|semgrep+pylint vs C3|claude-opus-5-6: {'only_a': 0, 'only_b': 29, 'p_value': 3.7e-09, 'n_pairs': 50, 'p_holm': 3.7e-09}
