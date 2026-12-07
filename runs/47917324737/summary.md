| Condition | Model | Run | Set | P | R | R confirmed | F1 | F1 95% CI | FP/PR | Median s | $/review | $/TP |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C0 | semgrep+pylint | 1 | D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00-0.00 | 0.30 | - | 0.0000 | - |
| C1 | claude-haiku-5-5 | 1 | D5 | 0.31 | 0.30 | 0.30 | 0.31 | 0.15-0.47 | 0.67 | 4.53 | 0.0007 | 0.002484 |
| C1 | claude-haiku-5-5 | 2 | D5 | 0.31 | 0.30 | 0.30 | 0.31 | 0.15-0.45 | 0.67 | 4.88 | 0.0008 | 0.00253 |
| C1 | claude-haiku-5-5 | 3 | D5 | 0.40 | 0.33 | 0.33 | 0.36 | 0.20-0.52 | 0.50 | 4.66 | 0.0007 | 0.002219 |
| C1 | claude-sonnet-5-5 | 1 | D5 | 0.40 | 0.33 | 0.33 | 0.36 | 0.19-0.52 | 0.50 | 6.9 | 0.0118 | 0.035469 |
| C2 | claude-haiku-5-5 | 1 | D5 | 0.37 | 0.33 | 0.33 | 0.35 | 0.18-0.54 | 0.57 | 4.92 | 0.0008 | 0.002404 |
| C2 | claude-haiku-5-5 | 2 | D5 | 0.37 | 0.33 | 0.33 | 0.35 | 0.19-0.52 | 0.57 | 4.38 | 0.0008 | 0.002385 |
| C2 | claude-haiku-5-5 | 3 | D5 | 0.35 | 0.30 | 0.30 | 0.32 | 0.17-0.48 | 0.57 | 4.78 | 0.0008 | 0.00266 |
| C3 | claude-haiku-5-5 | 1 | D5 | 0.36 | 0.30 | 0.30 | 0.33 | 0.16-0.51 | 0.53 | 5.97 | 0.0008 | 0.002671 |
| C3 | claude-haiku-5-5 | 2 | D5 | 0.41 | 0.30 | 0.30 | 0.35 | 0.18-0.52 | 0.43 | 5.88 | 0.0008 | 0.002595 |
| C3 | claude-haiku-5-5 | 3 | D5 | 0.38 | 0.30 | 0.30 | 0.33 | 0.16-0.53 | 0.50 | 6.62 | 0.0008 | 0.002629 |
| C3 | claude-sonnet-5-5 | 1 | D5 | 0.48 | 0.40 | 0.40 | 0.44 | 0.25-0.61 | 0.43 | 6.69 | 0.0137 | 0.034325 |
| C4 | claude-haiku-5-5 | 1 | D5 | 0.45 | 0.30 | 0.30 | 0.36 | 0.19-0.54 | 0.37 | 8.35 | 0.0010 | 0.003369 |
| C4 | claude-haiku-5-5 | 2 | D5 | 0.43 | 0.30 | 0.30 | 0.35 | 0.17-0.54 | 0.40 | 7.52 | 0.0011 | 0.003611 |
| C4 | claude-haiku-5-5 | 3 | D5 | 0.56 | 0.33 | 0.33 | 0.42 | 0.22-0.60 | 0.27 | 8.12 | 0.0010 | 0.003022 |
| C5 | claude-haiku-5-5 | 1 | D5 | 0.44 | 0.37 | 0.37 | 0.40 | 0.23-0.57 | 0.47 | 6.06 | 0.0008 | 0.002245 |
| C5 | claude-haiku-5-5 | 2 | D5 | 0.43 | 0.30 | 0.30 | 0.35 | 0.18-0.54 | 0.40 | 5.74 | 0.0008 | 0.002666 |
| C5 | claude-haiku-5-5 | 3 | D5 | 0.36 | 0.30 | 0.30 | 0.33 | 0.16-0.50 | 0.53 | 5.46 | 0.0008 | 0.00262 |

R confirmed counts a detection only when its diagnosis is confirmed (real-bug cases). * = some location matches are not yet judged.
McNemar C0|semgrep+pylint vs C1|claude-haiku-5-5: {'only_a': 0, 'only_b': 10, 'p_value': 0.001953125, 'n_pairs': 30, 'p_holm': 0.052734375}
McNemar C0|semgrep+pylint vs C1|claude-sonnet-5-5: {'only_a': 0, 'only_b': 10, 'p_value': 0.001953125, 'n_pairs': 30, 'p_holm': 0.052734375}
McNemar C0|semgrep+pylint vs C2|claude-haiku-5-5: {'only_a': 0, 'only_b': 9, 'p_value': 0.00390625, 'n_pairs': 30, 'p_holm': 0.09375}
McNemar C0|semgrep+pylint vs C3|claude-haiku-5-5: {'only_a': 0, 'only_b': 9, 'p_value': 0.00390625, 'n_pairs': 30, 'p_holm': 0.09375}
McNemar C0|semgrep+pylint vs C3|claude-sonnet-5-5: {'only_a': 0, 'only_b': 12, 'p_value': 0.0004882812, 'n_pairs': 30, 'p_holm': 0.0136718736}
McNemar C0|semgrep+pylint vs C4|claude-haiku-5-5: {'only_a': 0, 'only_b': 10, 'p_value': 0.001953125, 'n_pairs': 30, 'p_holm': 0.052734375}
McNemar C0|semgrep+pylint vs C5|claude-haiku-5-5: {'only_a': 0, 'only_b': 9, 'p_value': 0.00390625, 'n_pairs': 30, 'p_holm': 0.09375}
McNemar C1|claude-haiku-5-5 vs C1|claude-sonnet-5-5: {'only_a': 2, 'only_b': 2, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-haiku-5-5 vs C2|claude-haiku-5-5: {'only_a': 1, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-haiku-5-5 vs C3|claude-haiku-5-5: {'only_a': 1, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-haiku-5-5 vs C3|claude-sonnet-5-5: {'only_a': 0, 'only_b': 2, 'p_value': 0.5, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-haiku-5-5 vs C4|claude-haiku-5-5: {'only_a': 0, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-haiku-5-5 vs C5|claude-haiku-5-5: {'only_a': 1, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-sonnet-5-5 vs C2|claude-haiku-5-5: {'only_a': 3, 'only_b': 2, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-sonnet-5-5 vs C3|claude-haiku-5-5: {'only_a': 3, 'only_b': 2, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-sonnet-5-5 vs C3|claude-sonnet-5-5: {'only_a': 0, 'only_b': 2, 'p_value': 0.5, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-sonnet-5-5 vs C4|claude-haiku-5-5: {'only_a': 2, 'only_b': 2, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C1|claude-sonnet-5-5 vs C5|claude-haiku-5-5: {'only_a': 3, 'only_b': 2, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C2|claude-haiku-5-5 vs C3|claude-haiku-5-5: {'only_a': 0, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C2|claude-haiku-5-5 vs C3|claude-sonnet-5-5: {'only_a': 0, 'only_b': 3, 'p_value': 0.25, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C2|claude-haiku-5-5 vs C4|claude-haiku-5-5: {'only_a': 0, 'only_b': 1, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C2|claude-haiku-5-5 vs C5|claude-haiku-5-5: {'only_a': 0, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C3|claude-haiku-5-5 vs C3|claude-sonnet-5-5: {'only_a': 0, 'only_b': 3, 'p_value': 0.25, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C3|claude-haiku-5-5 vs C4|claude-haiku-5-5: {'only_a': 0, 'only_b': 1, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C3|claude-haiku-5-5 vs C5|claude-haiku-5-5: {'only_a': 0, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C3|claude-sonnet-5-5 vs C4|claude-haiku-5-5: {'only_a': 2, 'only_b': 0, 'p_value': 0.5, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C3|claude-sonnet-5-5 vs C5|claude-haiku-5-5: {'only_a': 3, 'only_b': 0, 'p_value': 0.25, 'n_pairs': 30, 'p_holm': 1.0}
McNemar C4|claude-haiku-5-5 vs C5|claude-haiku-5-5: {'only_a': 1, 'only_b': 0, 'p_value': 1.0, 'n_pairs': 30, 'p_holm': 1.0}
wrote 88 unmatched finding(s) to results/unmatched.yaml
