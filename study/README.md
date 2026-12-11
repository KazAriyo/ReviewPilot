# User study materials

The study is a counterbalanced crossover: each participant reviews four pull requests, two with ReviewPilot's
comments and two without. The protocol, information sheet, consent form and questionnaires are in the study pack;
this folder holds what the sessions and the analysis need. Everything here is fixed before the first session.

| File | Purpose |
| --- | --- |
| `groups.csv` | Which pull request each group reviews in each task, and whether the tool's comments are shown |
| `answer_keys.yaml` | The labelled defects of each pull request, with file, line and whether the tool's comments found them |
| `../analysis/user_study.py` | The registered analysis; run it on the session data only after the last session |

## Preparing the pull requests

1. Create a separate repository for the study, so participants never see the project's own history or labels.
2. For each of P1 to P4, open two pull requests from identical branches: a tool copy and a plain copy. Install
   ReviewPilot from the frozen v0.7 release on the tool copies only, with the default configuration.
3. Let ReviewPilot review each tool copy once. Then make no further commits, so the comments never change.
4. P1 is `demo/checkout-bugs` and P2 is `demo/seeded-bugs` from this repository. P3 and P4 are two real bugs
   from the development cases, under 60 changed lines each, shown as new code: P3 one whose bug the tool's
   comment finds, P4 one it misses. This choice is deliberate, so complacency can be measured, and the tool's
   recall on these four pull requests is not reported as an accuracy result.
5. Fill in `tool_found` for every defect in `answer_keys.yaml` and add the P3 and P4 defects from the developer's
   fix. Commit, and record the commit in the study pack before the first session.

## Running a session

Assign groups 1, 2, 3, 4, 1, 2, ... in booking order. Give each task 8 minutes and record the minutes used. After
the four tasks, run the usability questionnaire and the short questions, then show the answer keys and the wrong
comments.

## Recording the data

Four CSV files under participant codes, in a folder kept on university storage:

| File | Columns |
| --- | --- |
| `tasks.csv` | participant, group, pr, tool (1 or 0), minutes, false_reports |
| `detections.csv` | participant, pr, defect, found (1 or 0); one row per labelled defect of each pull request |
| `ratings.csv` | participant, pr, comment, truth (correct or wrong), rated (correct, incorrect, not_sure), useful (useful, partly, not), action (fix, investigate, ignore) |
| `sus.csv` | participant, q1 to q10 (1 to 5) |

Match each noted problem to the answer key with the tool column hidden. A noted problem that matches no labelled
defect counts as a false report only if it is wrong on inspection.

```
python analysis/user_study.py path/to/session-data --out study-results.json
```
