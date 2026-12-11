# Portable Goose maintenance runner

Run from the repository root in any Bash terminal, including VS Code.

```sh
bash goose/run.sh 'Describe one public, benign maintenance task'
bash goose/run.sh -f docs/task.md                   # the file is the task
bash goose/run.sh -f spec.md -f notes.md 'Extra'    # text first, then each file as an attachment
bash goose/run.sh --files 'spec.md notes.md'        # space-separated list, used by the VS Code task
bash goose/run.sh --resume 123456789 'Use en_US'    # continue a stopped run with an answer or guidance
```

Tasks can be multi-line Markdown up to 12,000 characters, and answers up to 4,000. Without text, the first file is the task and the remaining files are appended as attachments. The first line of the task becomes the draft PR title. In VS Code, use **Terminal → Run Task** and choose one of the `Goose:` tasks: run a typed task, run the open file, run several files, or resume a run.

The launcher uses the current branch's pushed runner and watches its exact GitHub Actions run. The candidate always starts from the repository's default branch at a pinned commit. A successful run prints the run link, checks and any draft PR link.

## Install in a GitHub repository

1. Copy the `goose/` folder into a public GitHub.com repo that you control.
2. Set the repo's documentation paths, edit scope, environment and tests in `goose/project.yml`.
3. Run `bash goose/setup.sh`. Commit `goose/` and the generated `.github/workflows/goose.yml`, then review and merge those changes. GitHub registers the manual workflow on the default branch.
4. Add the repository Actions secret `GOOSE_GEMINI_FREE_API_KEY` using a Gemini API key from a Google project without paid billing. Enable GitHub's repository permission for Actions to create pull requests if it is disabled. Only the publisher requests write access and it uses that permission solely to open drafts.
5. Install Git, Bash and the authenticated GitHub CLI on the computer that dispatches the task. Use the command above from a pushed branch containing the runner.

The installer leaves a differing workflow file in place. When updating an existing Goose workflow, review the difference between the template and the installed copy, then explicitly bring them back in sync and commit. The default workflow and launcher have no dependency on VS Code, a repo name, language, account or default branch name. `GOOSE_DISPATCH_WORKFLOW` can point the launcher to a registered workflow filename for a pre-merge migration test.

## Folder layout

```text
goose/
├── README.md        this guide
├── project.yml      per-repository configuration: context, edit scope, image and checks
├── workflow.yml     workflow template; setup.sh installs it as .github/workflows/goose.yml
├── run.sh           local launcher (text, files, resume)
├── setup.sh         installer and configuration check
├── prompts/         one Markdown file of guidance per model stage
├── runner/          code that runs in GitHub Actions
│   ├── action.yml, relay.mjs, package*.json   local action that streams redacted progress
│   ├── pipeline.py  plan, edit, review and verify, plus checkpoints
│   ├── publish.py   revalidate the tested candidate and open the draft
│   └── progress.py  shared event schema, redaction, retry budget and task-text rules
├── dashboard/       local viewer: server.py, index.html, app.js
└── tests/           python3 -m unittest discover -s goose/tests -t .   and   node goose/tests/test_dashboard.mjs
```

The Python code is a package. Run it from the repository root with `python3 -m goose.runner.pipeline`, `goose.runner.publish` or `goose.dashboard.server`. `.github/workflows/goose-tests.yml` runs the tests and checks that the installed workflow still matches `workflow.yml`.

## Resume a stopped run

GitHub-hosted runners are single-use virtual machines, so a later run cannot reattach to the same computer. Keeping a runner alive while it waits for an answer would spend Actions minutes on every question. A persistent self-hosted runner on a public repository would let pull requests from forks run code on that machine. Goose saves a checkpoint instead.

Every run that ends without a passing draft uploads a `goose-checkpoint` artifact, kept for seven days. This includes clarification questions, plan revisions, failing tests, three exhausted attempts, and provider or infrastructure errors. The checkpoint holds the task, earlier clarifications, the validated planning handoffs, and the last review and check feedback. It never holds candidate file contents, because artifacts of a public repository are publicly downloadable. Unsafe stops write no checkpoint.

`bash goose/run.sh --resume RUN_ID "answer"` starts a new run on a fresh runner. The launcher prints this command whenever a run ends without a draft. The new run checks that `RUN_ID` is a completed manual dispatch in the same repository, downloads its checkpoint and pins the current default branch. It then revalidates each saved handoff against freshly collected evidence. The run continues at the first stage that is missing, stopped or no longer valid, so a question asked by `think-before-coding` is answered by rerunning `think-before-coding` with the answer added as a clarification. When the whole plan is restored, editing starts again from the base with the earlier review and test feedback, with a fresh budget of three attempts. Up to five clarifications are kept across chained resumes.

## Configure the project and prompts

The config uses JSON syntax, a subset of YAML, so setup only needs Python 3. `context` lists specific tracked public files. `search` lists Git globs for finding additional relevant paths. `edit` lists allowed regular UTF-8 file paths or globs, with `**/` including zero or more subdirectories. Use narrow patterns for ordinary docs, code and tests. The runner protects dotfiles, build and dependency config, tooling, workflow files, credentials, and symlinks independently of the edit list.

Set `image` to a trusted Linux Docker image with `/bin/sh` and `/usr/bin/env`. Prefer an image digest for reproducibility. Define `setup`, `focused` and `full` as lists of literal command argument arrays. No shell expansion runs on those arguments. The optional setup runs in a network-enabled container with a clean, read-only checkout at `/repo`. It installs dependencies into the image. Each check then runs in a fresh unprivileged container with no network, a read-only candidate at `/repo` and writable `/tmp` for caches or temporary output. Test fixtures must work under those conditions. Base snapshots support regular-file Git trees without symlinks, submodules or content-changing archive attributes.

Edit the Markdown files in `goose/prompts/` to add local skill or checklist text. Each prompt is at most 6,000 characters and must not contain `{{`, `{%` or `{#`, because Goose renders recipe prompts as templates. The tests enforce both rules. To add or reorder planning calls, add the corresponding Markdown file and change `PLAN_STAGES` in `runner/pipeline.py`.

The stages follow a blueprint like the one Stripe describes for its Minions agents: deterministic steps (context collection, scope validation, isolated checks, publication) alternate with agent steps that have narrow inputs and a bounded number of repair rounds, and the result is handed to a human as a draft PR. The planning prompts adapt the four principles in [andrej-karpathy-skills](https://github.com/forrestchang/andrej-karpathy-skills) (think before coding, simplicity first, surgical changes, goal-driven execution). The brainstorm, plan-review, edit, repair and change-review prompts adapt practices from [obra/superpowers](https://github.com/obra/superpowers): brainstorming, writing-plans, test-driven-development, systematic-debugging, requesting-code-review and verification-before-completion. Both sources are MIT licensed. The prompts are rewritten to fit each stage's JSON contract. Each call has its own isolated Goose session. It receives selected public excerpts and validated handoffs. Goose proposes small, exact text substitutions and the runner applies them to temporary test snapshots. The model's only tool reads its bounded evidence packet.

## Outcomes

- **Passed** opens a draft after review and all configured checks pass on the candidate bytes. The PR shows the task, the plan and review notes, the tested base and candidate digests, and the attempt history.
- **Tests failing** opens a clearly marked draft if a reviewed candidate still fails checks after all three attempts. The draft includes the check results, tested commit, attempt history and run link. The Actions run finishes with a failure status.
- **No draft** covers clarification (the question is printed in the terminal and the dashboard), no change, an unsafe or unvalidated candidate, provider or infrastructure errors, and a base that moved before publishing. See the run for the exact reason. If GitHub advances the base during PR creation, the draft still records the original tested SHA and the run reports the race.

Each run has a unique branch and reruns reuse any draft already created for that run. Tests run without provider credentials or GitHub write access. A fresh publisher checks the candidate digest and scope, applies it as data and never executes it. Review the draft and its exact tested SHA before merging. A repo that requires human approval should enforce it through GitHub's branch protection or rulesets.

Use only public, non-sensitive task text and evidence. Google's terms allow some free-tier inputs and outputs to be reviewed or used to improve products. Gemini 3.1 Flash-Lite is available free of charge on the free tier, with limits shared by project. Separate runs can overlap, so concurrent tasks can hit quotas. This runner paces calls and retries a transient provider failure once. See [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite), [rate limits](https://aistudio.google.com/docs/rate-limits) and [terms](https://aistudio.google.com/docs/terms).

## Run dashboard

The same task command prints one dashboard URL on `127.0.0.1`. Open it in a browser on the dispatching machine. Share the GitHub run link for remote troubleshooting and keep the local URL on your machine. Its random path grants access to that single run's progress. The local viewer runs independently of the terminal and keeps the same URL until 30 minutes after it observes completion, or up to two hours if it cannot observe completion. Reopen the original URL during that period. GitHub retains the redacted progress artifacts for one day and the run's normal logs remain available separately.

GitHub Actions uploads small, immutable batches of stage events while the job runs. The local viewer reads those batches through the existing authenticated GitHub CLI. Its progress is typically a few seconds behind the runner. A missing batch or a run that stops before the first stage is shown explicitly. The terminal still prints the run and final logs.

The workflow publishes only bounded task instructions, selected public repository excerpts, validated observations, change summaries and redacted check results. The dashboard never needs the API key, GitHub token, raw rejected responses or candidate source patches. Submit only public, non-sensitive tasks. The publisher independently verifies the tested candidate and any existing run branch and draft before treating a retried publication as successful.

A model stage can retry one transient failure and make one safe format correction. Those retries are separate from the three candidate attempts. Verification can repeat once after a container or transport failure. Publication can repeat once after a transient GitHub API failure, using the same run branch and checking the existing draft against the tested candidate. Failed project tests still go through the candidate repair path.
