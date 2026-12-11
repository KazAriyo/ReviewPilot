# Field pilot

The field pilot measures what ReviewPilot's comments lead to on real repositories, in ordinary use, over four to
six weeks. It complements the benchmark (accuracy on known bugs) and the user study (whether people find more
defects with the tool).

## What is measured

`analysis/field_acceptance.py` reads a repository's review comments through the GitHub API and reports, for
ReviewPilot's comments only:

| Measure | Meaning |
| --- | --- |
| changed | GitHub marks the comment outdated: the commented line changed after the comment |
| thumbs_up, thumbs_down | someone reacted with 👍 or 👎 |
| replied | a person replied in the thread |
| withdrawn | ReviewPilot withdrew the comment after a reply |

"Changed" is the measure used in the Atlassian study (Tantithamthavorn et al., 2026), which found 38.7% of LLM
comments led to code changes. It over-counts when a line changes for another reason, so 20 comments drawn at
random are also read by hand to check whether the change addressed the comment.

```
GITHUB_TOKEN=... python analysis/field_acceptance.py owner/name --out field-owner-name.json
```

## Choosing repositories

Two or three repositories with at least a few pull requests a week, Python as the main language and a maintainer
who agrees in writing. Good candidates are student society projects, group coursework repositories and small
open-source projects whose maintainers welcome the trial.

## Installing (five minutes)

1. The maintainer adds the repository secret `ANTHROPIC_API_KEY`. The cost is about $0.0005 per review with the
   default model; a spending limit on the key caps it.
2. Copy `examples/workflow/reviewpilot.yml` to `.github/workflows/`, pinned to the release commit.
3. Optionally add `.reviewpilot.yml` with the team's rules and paths to skip.
4. Open a pull request: ReviewPilot posts one review with comments and a summary.

## Ethics and consent

The maintainer's written agreement is collected before installation, and contributors are told in the
repository's README or contributing guide that an AI reviewer comments on pull requests. Only counts are
reported; no contributor is named, and quoted comments are ReviewPilot's own. The pilot is included in the
ethics application with the user study.
