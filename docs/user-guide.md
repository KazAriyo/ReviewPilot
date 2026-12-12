# ReviewPilot user guide

ReviewPilot reads each pull request in a GitHub repository and comments on logic, security and code-quality defects
in the changed Python code. It never approves or blocks a pull request: every review is posted as a plain comment,
and the decision stays with the people reviewing.

This guide covers setting it up, choosing a configuration, reading its reviews and keeping it safe. How it was
evaluated is in the README and in `docs/`.

## What to expect

On defects planted in real projects ReviewPilot found 94% of them, against 38% for Semgrep and Pylint together. On
real bugs from open-source projects it found about a third, which is in line with published results for other AI
reviewers. Treat it as a second pair of eyes that catches a share of problems early, not as a replacement for human
review or for tests.

It reviews Python files only (`.py`). Other files in a pull request are left alone.

## Setting it up

You need a GitHub repository where you can add workflows and secrets, and an API key for a model provider (or a
local model, see Private below).

1. Copy `examples/workflow/reviewpilot.yml` into your repository as `.github/workflows/reviewpilot.yml`.
2. Optionally, copy `examples/reviewpilot.yml` into the root of your repository as `.reviewpilot.yml` and edit it.
   Without it the defaults apply. Its two example `custom_rules` are switched off; write your own if you want them.
3. Add your API key as a repository secret: Settings, then Secrets and variables, then Actions, then New repository
   secret. Name it `ANTHROPIC_API_KEY`. Never put a key in a file in the repository.
4. Open a pull request that changes a Python file. The review appears on the pull request within about a minute.

**OpenAI or Gemini instead.** Add the secret `OPENAI_API_KEY` or `GEMINI_API_KEY`, uncomment the matching line under
`env:` in the workflow, and set the model in `.reviewpilot.yml`, for example
`model: {provider: openai, name: gpt-5-mini}`. Without the `env:` line the key never reaches ReviewPilot and the run
skips with "OPENAI_API_KEY is not set". Prices of models missing from the built-in table can be set with
`model.input_price_per_mtok` and `model.output_price_per_mtok`; otherwise their cost shows as $0.

Settings are checked when the configuration is read: a misspelt or misplaced key (for example `pr_pass` outside
`features:`) stops the run with a clear error instead of being ignored.

Draft pull requests are skipped. They are reviewed when they are marked ready for review.

## Pull requests from forks

GitHub gives no secrets to workflows started by a pull request from a fork, so the main workflow skips those pull
requests. To review them too, copy two more files into `.github/workflows/`:

1. `examples/workflow/reviewpilot-fork-request.yml` runs on every fork pull request with no secrets and no access.
   It only records the pull request number and commit.
2. `examples/workflow/reviewpilot-fork-review.yml` starts when that run finishes. It runs the workflow and code
   from your default branch, with the secret, checks that the recorded commit is the one that run was for and is
   still the pull request's latest, copies in the changed Python files as text through the API, and reviews them.

The fork's code is never run: Pylint ignores any configuration in the reviewed code, witnesses are switched off, and
only `.py` files inside the repository are copied. GitHub may ask a maintainer to approve the first run for a new
contributor; approve the "fork request" run as usual.

## Choosing a configuration

All settings live in `.reviewpilot.yml`. Three starting points cover most teams. Costs are per review of a typical
small pull request, from the evaluation, at the prices of 4 December 2026.

| Configuration | Settings | Cost per review | Use it when |
|---|---|---|---|
| Low cost (default) | Claude Haiku 5.5, repository context, Semgrep hints | about $0.0005 | You want a quick check on every pull request |
| Thorough | Low cost plus `escalation` to Claude Sonnet 5.5 | about $0.004 to $0.010 | You want the most bugs found per dollar |
| Private | `provider: ollama` with a local open model | no API cost | Code must not leave your own machines |

**Thorough** sends a review to the stronger model only when Haiku is unsure or says nothing about a sizeable change,
then combines both reviews. In an offline simulation on 30 recent real bugs it found 38% of them against 32% for
Haiku alone, at about 70% of the cost of using Sonnet for everything. Turn it on with:

```yaml
escalation:
  model: {provider: anthropic, name: claude-sonnet-5-5, max_output_tokens: 2000}
```

**A fallback model** keeps reviews coming when the main model fails (an outage, a rate limit or an exhausted
credit balance) or its key is missing. Failed requests are sent to the fallback, and the summary says how many:

```yaml
fallback: {provider: ollama, name: "gpt-oss:20b", timeout_s: 900}
```

A local fallback needs Ollama on the runner. Add this step before ReviewPilot in the workflow (a standard
`ubuntu-latest` runner is enough for gpt-oss-20b, at one to three minutes per review):

```yaml
      - name: Start a local model
        run: |
          curl -fsSL https://ollama.com/install.sh | sh
          (OLLAMA_CONTEXT_LENGTH=16384 OLLAMA_KEEP_ALIVE=-1 nohup ollama serve > /tmp/ollama.log 2>&1 &)
          sleep 5
          ollama pull gpt-oss:20b
```

Raise the job's `timeout-minutes` to 60: downloading the model takes a few minutes and each review one to three.

A cloud fallback, such as another provider, needs its own key as a secret.

**Private** runs the model on the runner itself, and no code is sent to a provider. Add the "Start a local model" step
above, remove `ANTHROPIC_API_KEY` from the workflow, and use:

```yaml
model: {provider: ollama, name: "gpt-oss:20b", timeout_s: 900}
```

It needs a runner with about 16 GB of memory (a standard `ubuntu-latest` runner) and takes one to three minutes per
review. `model.base_url` points to a model server elsewhere, such as `http://my-host:11434/v1`. Local models found planted defects well but few real bugs
in the evaluation, and one of them followed an instruction hidden in a pull request, so read its comments with more
care.

## Reading a review

Each review has two parts.

**Comments on the code.** Serious and confident findings are posted on the lines they concern. Each comment starts
with a short title and its category and severity, then explains what is wrong and why it matters. The last line
gives the model's confidence. Some comments carry a **suggested change** that you can apply with one click; check
it as you would any code you did not write.

**The summary.** With `features.pr_pass` on, the summary opens with a short walkthrough of what the pull request
does, and lists code outside the pull request that may break, such as a caller of a function whose arguments
changed. The summary also counts the findings by category and shows the time and cost of the review.
Findings that are low in severity or confidence are listed in a collapsed section of the summary instead of on the
code, where they do not crowd the pull request. They are worth a glance: some real bugs first appear there as doubts.

**After a new push** ReviewPilot reviews only the commits added since its last review, and it does not repeat a
comment it has already made on the same lines. If the history was rewritten (for example after a rebase), it reviews
the whole pull request again.

## Talking to ReviewPilot

Reply to any ReviewPilot comment and it answers in the same thread, usually within a minute:

- Ask why ("Why is this a problem?") and it explains with reference to the code.
- Ask for a fix ("Can you fix this?") and, when the fix is a change to the commented lines, it replies with a
  suggested change you can apply with one click.
- Explain why it is wrong ("This list is never empty, the caller checks it") and, if you are right, it says so and
  withdraws the comment.

Only replies from the repository's owners, members and collaborators are answered, at most five per thread, and
never replies from bots. Turn this off with `conversation: false`. The example workflow already listens for review
comments (`pull_request_review_comment`).

## Teaching it what your team does not want

ReviewPilot treats two things as a rejection of one of its comments: more thumbs-down than thumbs-up reactions on
the comment, or a reply after which it withdrew the comment. Before each review it reads the recent ReviewPilot
comments in the repository (the last 500 review comments) and collects the rejected ones. The model is shown up
to ten of them, those on the same file first, and asked not to raise the same kind of issue unless the code
clearly differs. A new finding of the same category whose wording is close to a rejected one is listed in the
summary instead of on the code, with a note saying why. Nothing is stored outside GitHub. Turn this off with
`learn_from_feedback: false`.

To use it, react with a thumbs-down to comments that are wrong or not useful, or reply to say why.

## Tuning

| Setting | Default | What it changes |
|---|---|---|
| `inline_min_severity` | `medium` | Lowest severity posted on the code; lower findings go to the summary |
| `inline_min_confidence` | `0.6` | Lowest confidence posted on the code |
| `min_confidence` | `0.3` | Findings below this are dropped entirely |
| `max_comments` | `25` | Most findings kept per review |
| `min_severity` | `low` | Findings below this are dropped; values are `low`, `medium` and `high` |
| `ignore_paths` | migrations, lock files | Paths never reviewed, as glob patterns |
| `custom_rules` | none | Your team's own rules, in plain sentences, given to the model as trusted instructions |
| `features.pr_pass` | `false` | One more pass over the whole pull request: a walkthrough in the summary, problems that span files, and callers outside the pull request that a changed function may break |
| `suggest_changes` | `false` | One-click suggested changes in comments |
| `incremental` | `true` | Review only new commits after a push |
| `conversation` | `true` | Answer replies to ReviewPilot comments |
| `fallback` | none | A second model used when the main model fails or its key is missing |
| `learn_from_feedback` | `true` | Use thumbs-down reactions and withdrawn comments to avoid repeating rejected comments |
| `features.related_tests` | `false` | Show the model existing tests that call the changed functions |
| `features.history` | `false` | Show the model the file's last five commits; set `fetch-depth: 50` in the checkout step |
| `features.deep_context` | `false` | Add definitions of the classes and attributes the change uses |
| `samples` | `1` | Review each change this many times (up to 5) and merge; inline comments then need `inline_min_support` (0.5) |
| `model.timeout_s` | `90` | Seconds to wait for one model answer; 900 for a local model on a CPU |

Settings added in 0.7 (`escalation`, `fallback`, `pr_pass`, `suggest_changes`, `incremental`, `conversation`,
`learn_from_feedback`, `samples`, `deep_context`) are on `main`; a pinned older commit refuses them as unknown.

Fewer, surer comments: raise `inline_min_confidence` to 0.7. More bugs caught at the cost of more noise: lower it to
0.5, or use the Thorough configuration.

## Safety

Anyone who opens a pull request controls its title, description and code. ReviewPilot is built on the assumption
that this text may try to manipulate the model:

- The workflow uses the `pull_request` and `pull_request_review_comment` triggers, never `pull_request_target`.
  Pull requests from forks get no secrets; ReviewPilot skips them and says why in the log.
- The example workflow pins `actions/checkout` to a full commit SHA. Pin ReviewPilot the same way
  (`KazAriyo/ReviewPilot@<commit SHA>`) on any repository that matters; `@main` follows the latest code.
- The workflow token can read the code and write review comments, nothing else. ReviewPilot never approves,
  requests changes or merges.
- The configuration is read from the pull request's base branch, never from the pull request itself, so a pull
  request cannot change its own review rules, model or endpoint. Changes to `.reviewpilot.yml` take effect once
  merged.
- Pull-request code is read but never run, unless you turn on witnesses (below).
- Text from the pull request is marked as untrusted in every prompt, and the model is told never to follow it.
  Attempts to give it instructions are reported as security findings.
- Comments are checked before posting: links are removed, @-mentions are neutralised and anything that looks like
  a key or token is redacted.
- Only ReviewPilot's own account counts when it checks what it reviewed before, what it already reported and which
  comments the team rejected. With the default `GITHUB_TOKEN` that account is `github-actions[bot]`; if you run the
  action with a GitHub App token instead, set `REVIEWPILOT_BOT_LOGIN` to the app's bot name (for example
  `my-app[bot]`) under `env:`.

**Witnesses** (`features.witness`) ask the model to back each logic or security comment with a test that fails on
the code, and run that test. Running pull-request code is a risk, so witnesses run with no network, no secrets, a
temporary folder and a time limit, and only as a separate unprivileged account named in `witness_user`. In the
evaluation they did not make reviews more accurate, and most teams should leave them off.

## Costs

Every review records its token count and cost, shown in the summary comment. The example workflow also writes a
record of each run to `reviewpilot-run.jsonl` and keeps it as an artifact for 90 days. To see costs over time,
download the artifacts from the Actions tab, join them into one file (`cat */reviewpilot-run.jsonl > all.jsonl`) and
open it with the dashboard:

```bash
git clone https://github.com/KazAriyo/ReviewPilot && cd ReviewPilot
pip install -e ".[dashboard]"
streamlit run dashboard/app.py -- --results all.jsonl
```

The dashboard shows reviews, findings by category, latency, cost per review and, when escalation is on, the share of
reviews sent to the stronger model. Prices are in `reviewpilot/providers.py` and can be overridden with
`input_price_per_mtok` and `output_price_per_mtok` under `model`.

## When no review appears

| What you see in the workflow log | Cause | Fix |
|---|---|---|
| `skipping: ANTHROPIC_API_KEY is not set` (or `OPENAI_API_KEY`, `GEMINI_API_KEY`) | The secret is missing, misnamed or not passed to the action | Add the secret with exactly that name and map it under `env:` in the workflow |
| `error: .reviewpilot.yml on the base branch is not valid` | A misspelt or misplaced setting | Fix the key named in the message and merge the fix |
| `part(s) of the change were too large to review` in the summary | A generated or very large file | Add it to `ignore_paths` |
| `skipping: fork pull requests do not receive repository secrets` | The pull request comes from a fork | Add the two fork workflows (see "Pull requests from forks") |
| `skipping: draft pull request` | The pull request is a draft | Mark it ready for review |
| `part(s) of the change could not be reviewed` in the summary | The model request failed | Push again to retry; check the provider's status page |
| Comments listed in the summary instead of on the code | GitHub refused a comment position | Nothing to fix; the findings are all still there |
| The run stops with an account error | Out of credit or the key is invalid | Top up or replace the key |
