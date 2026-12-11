# Portable Goose maintenance runner

Run from the repository root in any Bash terminal, including VS Code.

```sh
bash goose/run.sh 'Describe one public, benign maintenance task'
```

The launcher uses the current branch's pushed runner and watches its exact GitHub Actions run. The candidate always starts from the repository's default branch at a pinned commit. A successful run prints the run link, checks and any draft PR link.

## Install in a GitHub repository

1. Copy the `goose/` folder into a public GitHub.com repo that you control.
2. Set the repo's documentation paths, edit scope, environment and tests in `goose/project.yml`.
3. Run `bash goose/setup.sh`. Commit `goose/` and the generated `.github/workflows/goose.yml`, then review and merge those changes. GitHub registers the manual workflow on the default branch.
4. Add the repository Actions secret `GOOSE_GEMINI_FREE_API_KEY` using a Gemini API key from a Google project without paid billing. Enable GitHub's repository permission for Actions to create pull requests if it is disabled. Only the publisher requests write access and it uses that permission solely to open drafts.
5. Install Git, Bash and the authenticated GitHub CLI on the computer that dispatches the task. Use the command above from a pushed branch containing the runner.

The installer leaves a differing workflow file in place. When updating an existing Goose workflow, review the difference between the template and the installed copy, then explicitly bring them back in sync and commit. The default workflow and launcher have no dependency on VS Code, a repo name, language, account or default branch name. `GOOSE_DISPATCH_WORKFLOW` can point the launcher to a registered workflow filename for a pre-merge migration test.

## Configure the project and prompts

The config uses JSON syntax, a subset of YAML, so setup only needs Python 3. `context` lists specific tracked public files. `search` lists Git globs for finding additional relevant paths. `edit` lists allowed regular UTF-8 file paths or globs, with `**/` including zero or more subdirectories. Use narrow patterns for ordinary docs, code and tests. The runner protects dotfiles, build and dependency config, tooling, workflow files, credentials, and symlinks independently of the edit list.

Set `image` to a trusted Linux Docker image with `/bin/sh` and `/usr/bin/env`. Prefer an image digest for reproducibility. Define `setup`, `focused` and `full` as lists of literal command argument arrays. No shell expansion runs on those arguments. The optional setup runs in a network-enabled container with a clean, read-only checkout at `/repo`. It installs dependencies into the image. Each check then runs in a fresh unprivileged container with no network, a read-only candidate at `/repo` and writable `/tmp` for caches or temporary output. Test fixtures must work under those conditions. Base snapshots support regular-file Git trees without symlinks, submodules or content-changing archive attributes.

Edit the Markdown files in `goose/prompts/` to add local skill or checklist text. To add or reorder planning calls, add the corresponding Markdown file and change `PLAN_STAGES` in `pipeline.py`. Each call has its own isolated Goose session. It receives selected public excerpts and validated handoffs. Goose proposes small, exact text substitutions and the runner applies them to temporary test snapshots. The model's only tool reads its bounded evidence packet.

## Outcomes

- **Passed** opens a draft after review and all configured checks pass on the candidate bytes.
- **Tests failing** opens a clearly marked draft if a reviewed candidate still fails checks after all three attempts. The draft includes the check results, tested commit, attempt history and run link. The Actions run finishes with a failure status.
- **No draft** covers clarification, no change, an unsafe or unvalidated candidate, provider or infrastructure errors, and a base that moved before publishing. See the run for the exact reason. If GitHub advances the base during PR creation, the draft still records the original tested SHA and the run reports the race.

Each run has a unique branch and reruns reuse any draft already created for that run. Tests run without provider credentials or GitHub write access. A fresh publisher checks the candidate digest and scope, applies it as data and never executes it. Review the draft and its exact tested SHA before merging. A repo that requires human approval should enforce it through GitHub's branch protection or rulesets.

Use only public, non-sensitive task text and evidence. Google's terms allow some free-tier inputs and outputs to be reviewed or used to improve products. Gemini 3.1 Flash-Lite is available free of charge on the free tier, with limits shared by project. Separate runs can overlap, so concurrent tasks can hit quotas. This runner paces calls and retries a transient provider failure once. See [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite), [rate limits](https://aistudio.google.com/docs/rate-limits) and [terms](https://aistudio.google.com/docs/terms).

## Run dashboard

The same task command prints one dashboard URL on `127.0.0.1`. Open it in a browser on the dispatching machine. Share the GitHub run link for remote troubleshooting and keep the local URL on your machine. Its random path grants access to that single run's progress. The local viewer runs independently of the terminal and keeps the same URL until 30 minutes after it observes completion, or up to two hours if it cannot observe completion. Reopen the original URL during that period. GitHub retains the redacted progress artifacts for one day and the run's normal logs remain available separately.

GitHub Actions uploads small, immutable batches of stage events while the job runs. The local viewer reads those batches through the existing authenticated GitHub CLI. Its progress is typically a few seconds behind the runner. A missing batch or a run that stops before the first stage is shown explicitly. The terminal still prints the run and final logs.

The workflow publishes only bounded task instructions, selected public repository excerpts, validated observations, change summaries and redacted check results. The dashboard never needs the API key, GitHub token, raw rejected responses or candidate source patches. Submit only public, non-sensitive tasks. The publisher independently verifies the tested candidate and any existing run branch and draft before treating a retried publication as successful.

A model stage can retry one transient failure and make one safe format correction. Those retries are separate from the three candidate attempts. Verification can repeat once after a container or transport failure. Publication can repeat once after a transient GitHub API failure, using the same run branch and checking the existing draft against the tested candidate. Failed project tests still go through the candidate repair path.
