# User study materials

The study is a counterbalanced crossover: each participant reviews four pull requests, two with ReviewPilot's
comments and two without. The protocol, information sheet, consent form and questionnaires are in the study pack;
this folder holds what the sessions and the analysis need. Everything here is fixed before the first session.

| File | Purpose |
| --- | --- |
| `groups.csv` | Which pull request each group reviews in each task, and whether the tool's comments are shown |
| `answer_keys.yaml` | The labelled defects of each pull request, with file, line and whether the tool's comments found them |
| `build_repository.py`, `pull_requests/` | Builds the separate repository the participants use |
| `../analysis/user_study.py` | The registered analysis; run it on the session data only after the last session |

## Preparing the pull requests

The four changes were chosen before any session, from code whose results are already published:

| | Change | Lines | Why |
| --- | --- | --- | --- |
| P1 | Checkout, written for the project | 39 | Four defects; one needs `demo_app/money.py` to see |
| P2 | Store, written for the project | 35 | Four defects, all visible in the change |
| P3 | Folder check, a real bug in luigi | 16 | Claude Haiku found it in 3 of 3 archived reviews |
| P4 | Marker joining, a real bug in pipenv | 26 | Claude Haiku missed it in 3 of 3 archived reviews and commented wrongly on the same line |

P3 and P4 are chosen this way on purpose, so that help and over-trust can both be measured. The tool's results on
these four changes are therefore not reported as its accuracy.

1. Build the study repository, so participants never see the project's own pull requests, whose descriptions list
   their defects:

   ```bash
   python study/build_repository.py ../review-study --ref <commit of frozen/v0.7>
   ```

   It makes a plain copy (`p1-a`) and a tool copy (`p1-b`) of each change, with neutral descriptions that say what
   the code should do but not what is wrong with it.
2. Create an empty private repository on GitHub, push every branch (`git push --all`), add the `ANTHROPIC_API_KEY`
   secret, and run the generated `review-study-open-pull-requests.sh` inside the folder.
3. ReviewPilot reviews each `-b` copy once, when it is opened. Make no further commits, so the comments never change.
4. Fill in `tool_found` for every defect in `answer_keys.yaml`, commit, and record the commit in the study pack
   before the first session.

## Running a session

Assign groups 1, 2, 3, 4, 1, 2, ... in booking order. Participants work only in the study repository: this one is
public and holds the answers. Give each task 8 minutes and record the minutes used. After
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

## Analysis plan

The approved study pack decides on the Wilcoxon signed-rank test (p < 0.05) and a mean SUS score of at least 68. That
stays the rule unless the supervisor agrees to the changes below, proposed on 22 December 2026, before any participant.
The script reports both.

- **Main outcome:** the share of labelled defects a participant finds with the tool minus the share without it. Each
  participant sees the tool on P1 and P3 or on P2 and P4, so the two arrangements are averaged separately and then
  together; otherwise a difference in difficulty between the pairs would hide or imitate an effect. The
  proposed main test is the t-test on that estimate (`defects_found.adjusted`), with the Wilcoxon and sign-flip tests
  beside it.
- **Size:** 8 to 12 people can show only a large effect. In simulations with 12 people, a tool that turns half of the
  misses into finds is detected about half of the time. The study is therefore reported as an estimate with its interval.
- **Usability (H6):** proposed as supported only if the whole 95% interval of the mean SUS score is above 68
  (`sus.above_benchmark`), because a mean of exactly average usability passes the approved rule half of the time
  (`sus.mean_at_benchmark`).
- **Ratings of comments:** intervals resample participants, because one person's ratings are not independent.
- The script refuses to run while any `tool_found` in `answer_keys.yaml` is empty.

```
python analysis/user_study.py path/to/session-data --out study-results.json
```
