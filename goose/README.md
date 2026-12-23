# Portable Goose maintenance runner

A task goes in from the terminal or VS Code. A fresh GitHub Actions runner plans the change, edits it, reviews it and tests it in isolation, then opens a draft PR for a developer to review.

Run from the repository root in any Bash terminal, including VS Code.

```sh
bash goose/run.sh 'Describe one public, benign maintenance task'
bash goose/run.sh --swarm 'Coordinate a regression test and behavior fix'
bash goose/run.sh --pr 12                         # manually address PR feedback
bash goose/run.sh --swarm --pr 12                 # same PR with coordinated workers
bash goose/run.sh -f docs/task.md                   # the file is the task
bash goose/run.sh -f spec.md -f notes.md 'Extra'    # text first, then each file as an attachment
bash goose/run.sh --files 'spec.md notes.md'        # space-separated list, used by the VS Code task
bash goose/run.sh --resume 123456789 'Use en_US'    # continue a stopped run with an answer or guidance
```

Tasks can be multi-line Markdown up to 12,000 characters, and answers up to 4,000. Without text, the first file is the task and the remaining files are appended as attachments. The publisher shortens the first nonblank task line to at most 72 characters and prefixes it with `Goose:` or `Tests failing:`. In VS Code, use **Terminal → Run Task** and choose one of the `Goose:` tasks: run a typed task, run the open file, run several files, or resume a run.

The launcher requires the pushed default branch and watches its exact GitHub Actions run. New tasks start from the pinned default branch. Review rounds use the latest head of the selected same-repository PR. See [the review guide](plan/09-pr-feedback.md). The terminal shows the run link, stage progress, final outcome and any draft PR link.

The [usage bar](plan/04-operations.md#read-the-usage-bar) stays above every view. It shows model cost when reported or estimable, known tokens, elapsed time, usage observations, started retries and repair attempts for this run. Open **Usage details** for stage, role and session breakdowns. The viewer labels incomplete activity independently of the final delivery receipt. Missing prices display as a dash. An estimate is not a billing limit.

## Install in another repository

Everything Goose needs lives in `goose/`. To move it to another repository:

1. Copy the tracked `goose/` folder, excluding local reports in `result/`, into a repository you control. Private repositories require [explicit opt-in, an approved agent and a separate key](plan/02-usage.md#private-organization-setup).
2. Edit the per-repository files. These are the only files you are expected to change:

   | File | Change it for each repo? | What it controls |
   | --- | --- | --- |
   | `project.yml` | **Yes, always** | `context`, `search` and `edit` paths, the Docker `image`, `setup` commands, `focused` and `full` checks, the optional `targeted` test command, and `agent` (harness, provider, model, key variable, pacing) |
   | `swarm.yml` | When using swarm | Set test ownership, available specialists and the manager’s delegation budget |
   | `prompts/*/*.md` | Optional | Stage guidance. Add repo-specific rules here, or list an `AGENTS.md` in `context` |
   | `flow.yml` | Optional | Which planning stages run, their order, and their roles |
   | `install/goose.yml` | Only to pin a different harness version | The Actions workflow; `setup.sh` copies it to `.github/workflows/` |

3. Run `bash goose/setup.sh`. It validates `project.yml`, `flow.yml`, `swarm.yml` and the required prompts. It installs `install/goose.yml` and `install/goose-tests.yml` into `.github/workflows/`, and `install/vscode-tasks.json` as `.vscode/tasks.json` if that file does not exist yet. It never overwrites a workflow that differs; review the difference and copy it explicitly. Commit `goose/` and the installed files, then merge to the default branch. GitHub registers a manual workflow only from the default branch.
4. For public repositories add the repository Actions secret `GOOSE_MODEL_API_KEY` with the API key of the configured provider. In **Settings → Actions → General**, allow GitHub Actions to create pull requests. Only the publish job gets write access, which it uses to publish the tested files on a run branch and open a draft.
5. On the machine that dispatches tasks, install Git, Bash, Python 3.11 or newer and the GitHub CLI (`gh auth login`). VS Code is optional.

Outside `goose/`, check two repo-specific things:
- **Packaging checks:** exclude development-only Goose packages from your distribution. Faker excludes `goose` and `goose.*` in `setup.py`. The `tox.ini` ignore list affects the manifest check only. Build and inspect both the wheel and source archive.
- **Test discovery:** if the repo's test runner collects from the repository root, keep it out of `goose/tests` (Faker sets `testpaths = tests` in `setup.cfg`).

The launcher detects the repository and the workflow resolves its default branch. The supplied project configuration targets Faker. The runner also checks Python syntax for changed `.py` files. `GOOSE_DISPATCH_WORKFLOW` can point the launcher to another registered workflow file for a migration test.

## Models, providers and harnesses

The `agent` block in `project.yml` selects the default model. Private repositories can also list approved alternatives in `private_agents`. The repository variable `GOOSE_PRIVATE_AGENT` selects exactly one configured identity.

```json
"agent": {"harness": "goose", "provider": "google", "model": "gemini-3.1-flash-lite", "key_env": "GOOGLE_API_KEY", "pace_seconds": 40}
```

- **Vertex AI Express Mode** for a private repository uses a dedicated key and the [private setup instructions](plan/02-usage.md#vertex-ai-express-mode). Check model access and billing before dispatch.
- **Another provider through Goose:** Goose supports many providers. Change `provider`, `model` and `key_env`, for example `"provider": "anthropic", "model": "claude-sonnet-5-5", "key_env": "ANTHROPIC_API_KEY"` or `"provider": "openai", "key_env": "OPENAI_API_KEY"`. Put that provider's key in `GOOSE_MODEL_API_KEY`. The runner passes the key to the harness only under `key_env`.
- **Claude Code** runs with built-in tools and session persistence disabled. Set `"harness": "claude-code"`, choose a Claude model and set `"key_env": "ANTHROPIC_API_KEY"`. The workflow installs a pinned CLI. It receives the packet on stdin and connects to MCP with the permissions assigned to the current role.
- **Pacing** uses `pace_seconds` to space harness invocations. A single editing session can make multiple model requests. Tool replies are spaced at least four seconds apart. Concurrent runs share provider limits.

**Adding another harness**, for example Aider or Codex CLI, means changing three places:
1. In `runner/agents.py`, subclass `Agent`. Implement `run()`, which runs one call and returns the process result, and `reply()`, which extracts the final text. Optionally implement `diagnostics()` for errors the harness reports on stdout. Register the class in `HARNESSES`.
2. Add its install step to `install/goose.yml`, conditioned on `steps.agent.outputs.harness`.
3. Allow its name in the `harness` check in `runner/publish.py`.

The pipeline calls `agent(stage, packet, workspace=None)`. Planning and review return JSON handoffs. Edit and repair receive the workspace server command and return a summary. The runner collects the actual changes from the workspace.

Earlier versions read the secret `GOOSE_GEMINI_FREE_API_KEY`. The workflow still falls back to it when `GOOSE_MODEL_API_KEY` is not set.

## How the agent implements a change

The runner collects evidence and checks the result. Planning and review can search and inspect authorized files through read-only tools. Implementation and repair can explore files, edit them and run configured checks.

| Step | Kind | What happens |
| --- | --- | --- |
| Evidence collection | fixed | Rank navigation hints and include bounded project guidance |
| Planning stages (`flow.yml`) | model, read access | Each stage returns a validated JSON handoff |
| Implementation | **agent session** | Explore, write a failing test, fix, run tests, iterate |
| Scope and syntax validation | fixed | The candidate must stay in `edit` scope, change at most 6 files, pass credential screening and parse successfully for changed Python files |
| Change review | model, read access | Independent review of the actual diff |
| Verification | fixed | `focused` and `full` checks on a clean snapshot in an isolated container |
| Repair 1 and 2 | **agent session** | Same loop, given the failures and review findings |
| Publication | fixed | A fresh job verifies the tested bytes and opens the draft |

A session's only tools come from `runner/tools.py`, an MCP server the harness starts:
- `list_files`, `search` and `read_file`, which shows line numbers.
- `replace_in_file` requires a unique match and reports the edited region. `create_file` can rewrite files created during the same run. Both enforce edit scope, check Python syntax and share a six-file limit.
- `delete_file` can remove only files created during this run.
- `run_tests`, at most six runs per session. With `paths` such as `tests/test_x.py::test_name`, it requires the optional `targeted` command and appends the requested paths; without paths, it runs the `focused` checks.

The agent has no shell. Each check runs in a fresh container with a read-only checkout, no network and no model credentials. The dashboard shows tool activity.

Each editing session has a limit of 40 turns or 15 minutes. If the final summary is malformed, the session reaches a limit or transient provider retries run out, the runner can still validate changes left in the workspace. The files must pass the same scope, syntax and review checks. Retries and repairs within one run share those files. A separate [resumed run](#resume-a-stopped-run) starts with a fresh checkout.

## Choose a workflow

The single-agent flow uses `prompts/singleAgent`. [Swarm mode](plan/06-swarm.md) uses `prompts/multiAgent` and private assignments. [Review rounds](plan/09-pr-feedback.md) use `prompts/reviewAddressAgent` and can delegate the grouped edit with `--swarm --pr`. The swarm manager can implement directly and invoke named tests. Specialists have scoped grants. The trusted runner verifies integrated work. Version 3 checkpoints bind the configuration and prompts. Version 2 loads only for fresh planning.

## Deployment policy

Read the [local delivery report](plan/13-delivery.md) before rollout. Configure the read allowlist, protect the default branch and controller, and independently restrict which refs can use secrets. New private installations require administrative validation. Review project tests and controls for scope. Use synthetic data until those checks pass.

## Change the single-agent flow

`flow.yml` lists 1 to 12 planning stages in order. Each requires an `id` and a dashboard `label`. Optional `about` text describes the stage in the inspector. The stage rail follows the configured order. The swarm selects its roles independently in `swarm.yml`. Three settings connect planning to editing.

- `files_from`: the stage whose `paths` select supporting evidence and whose `work` bounds planned changes. A [smaller bug or feature patch](plan/12-harness-review.md) needs reviewer justification and additional tests. The runner restricts writes to approved paths inside the project scope. See the [execution contract](plan/11-execution-contracts.md) for the required `kind`, per-file actions, checks and PR request mapping. Configure `swarm.yml` test paths even for single-agent use.
- `edit_handoffs`: the stages whose outputs the editor and repair stages see.
- `pr_notes`: the stages whose points appear in the draft PR.

- **Add a stage:** create `prompts/singleAgent/<id>.md` and add `{"id": "<id>", "label": "..."}` to `plan` where it should run. The dashboard, progress events, resume and tests pick it up automatically.
- **Edit a stage:** change its prompt file. Prompts must contain 1 to 6,000 characters and must not contain `{{`, `{%` or `{#`; the tests enforce both.
- **Remove or reorder stages:** change `plan`, and keep the roles pointing at stages that still exist. `setup.sh` and the tests reject a flow whose stage has no prompt, whose id is reserved, or whose roles name a missing stage.

Each planning reply has a status, 1–4 observations and up to six authorized paths. The work stage also returns a typed file plan. Execution settings choose review and verification order, prompts, allowed tool subsets and per-stage limits. Both independent review and deterministic verification remain mandatory. See the [configuration example and limits](plan/13-delivery.md).

## Folder layout

```text
goose/
├── README.md        this guide
├── project.yml      per-repository configuration, including the agent harness and model
├── flow.yml         planning stages, their order and roles
├── run.sh           local launcher (text, files, resume)
├── setup.sh         validates the configuration and installs the files under install/
├── prompts/         one Markdown file of guidance per model stage
├── install/         files copied outside goose/: Goose workflow, Goose test workflow, VS Code tasks
├── runner/          code that runs in GitHub Actions
│   ├── action.yml, relay.mjs, batches.mjs, package*.json   local action that streams redacted progress
│   ├── pipeline.py  plan, edit, review and verify, plus checkpoints
│   ├── vertex.py    private Vertex Express streaming adapter
│   ├── agents.py    harness adapters: Goose and Claude Code
│   ├── tools.py     MCP server enforcing reader, editor and specialist capabilities
│   ├── publish.py   project.yml validation; revalidates the tested candidate and opens the draft
│   └── progress.py  flow loading, event schema, redaction, retry budget and task-text rules
├── dashboard/       local viewer, styles, interactions and mascot sheet
└── tests/           python3 -m unittest discover -s goose/tests -t .   and   node goose/tests/test_dashboard.mjs
```

The Python code is a package. Run it from the repository root with `python3 -m goose.runner.pipeline`, `goose.runner.publish` or `goose.dashboard.server`. The Goose test workflow runs the tests and fails if either installed workflow differs from its template in `install/`.

## Resume a stopped run

GitHub-hosted runners are single-use virtual machines, so a later run cannot reattach to the same computer. Keeping a runner alive while it waits for an answer would spend Actions minutes on every question. A persistent self-hosted runner on a public repository would let pull requests from forks run code on that machine. Goose saves a checkpoint instead.

When the pipeline stops before a passing result, it normally saves a `goose-checkpoint` artifact for seven days. It includes the task, clarifications, validated planning handoffs and available review and check feedback. Candidate files stay out of the checkpoint. Unsafe stops, early setup failures and failures after a passing candidate reaches publication can leave no checkpoint.

Run the resume command with the earlier run ID and an optional answer. Each resume starts from a clean checkout. A new answer, base change, old checkpoint or changed policy triggers replanning. Up to five answers are preserved. A sixth is refused with instructions to consolidate. Eligible prefixes are revalidated. Candidate content stays out of checkpoints. Earlier file names, digests, failed checks and observations describe discarded files and must be verified again. A fresh dispatch starts a new budget. PR rounds always refresh the live head and conversations.

## Configure the project and prompts

The config uses JSON syntax, a subset of YAML, so setup only needs Python 3. `context` lists specific tracked public files. `search` lists Git globs for finding additional relevant paths. `edit` lists allowed regular UTF-8 file paths or globs, with `**/` including zero or more subdirectories. Use narrow patterns for ordinary docs, code and tests. The runner protects dotfiles, build and dependency config, tooling, workflow files, credentials, and symlinks independently of the edit list.

Set `image` to a trusted Linux Docker image with `/bin/sh` and `/usr/bin/env`. Prefer an image digest for reproducibility. Define `setup`, `focused` and `full` as lists of literal command argument arrays. No shell expansion runs on those arguments. The optional setup runs in a network-enabled container with a clean, read-only checkout at `/repo`. It installs dependencies into the image. Each check then runs in a fresh unprivileged container with no network, a read-only candidate at `/repo` and writable `/tmp` for caches or temporary output. Test fixtures must work under those conditions. Base snapshots support regular-file Git trees without symlinks, submodules or content-changing archive attributes.

To change the prompts or stages, see [Change the flow](#change-the-single-agent-flow).

The stages follow a blueprint like the one Stripe describes for its Minions agents: deterministic steps (context collection, scope validation, isolated checks, publication) alternate with agent steps that have narrow inputs and a bounded number of repair rounds, and the result is handed to a human as a draft PR. The planning prompts adapt the four principles in [andrej-karpathy-skills](https://github.com/forrestchang/andrej-karpathy-skills) (think before coding, simplicity first, surgical changes, goal-driven execution). The brainstorm, plan-review, edit, repair and change-review prompts adapt practices from [obra/superpowers](https://github.com/obra/superpowers): brainstorming, writing-plans, test-driven-development, systematic-debugging, requesting-code-review and verification-before-completion. Both sources are MIT licensed. The prompts are rewritten to fit each stage's JSON contract. Each harness invocation starts with a fresh conversation. The runner embeds selected evidence and validated handoffs in the prompt. Edit and repair sessions also receive a summary of workspace changes and recent tool actions.

## Outcomes

- **Passed** opens a draft after review and all configured checks pass on the candidate bytes. The PR shows the task, the plan and review notes, the tested base and candidate digests, and the attempt history.
- **Tests failing** opens a clearly marked draft if a reviewed candidate still fails checks after all three attempts. The draft includes the check results, tested commit, attempt history and run link. The Actions run finishes with a failure status.
- **No draft** covers clarification (the question is printed in the terminal and the dashboard), no change, an unsafe or unvalidated candidate, unrecoverable provider or infrastructure errors, and a base that moved before publishing. See the run for the exact reason. If GitHub advances the base during PR creation, the draft still records the original tested SHA and the run reports the race.

Each run has a unique branch and reruns reuse any draft already created for that run. Tests run without provider credentials or GitHub write access. A fresh publisher checks the candidate digest and scope, applies it as data and never executes it. Review the draft and its exact tested SHA before merging. A repo that requires human approval should enforce it through GitHub's branch protection or rulesets.

Use only content approved for the configured provider. Check your provider's data terms. With the default free Gemini tier, Google's terms allow some free-tier inputs and outputs to be reviewed or used to improve products. Gemini 3.1 Flash-Lite is available free of charge on the free tier, with limits shared by project. Separate runs can overlap, so concurrent tasks can hit quotas. See [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite), [rate limits](https://aistudio.google.com/docs/rate-limits) and [terms](https://aistudio.google.com/docs/terms).

## Run dashboard

The URL opens the appropriate view for the command. Select a stage or a mascot to inspect its activity. In a swarm, choose **Run stages** for the chronological view. **PR Reviews** shows the latest eligible comment per thread, replies and the verified round diff when available. Earlier rounds link to GitHub. See [dashboard controls and privacy](plan/04-operations.md#dashboard-controls).

The same task command prints one dashboard URL on `127.0.0.1`. Open it in a browser on the dispatching machine. Share the GitHub run link for remote troubleshooting and keep the local URL on your machine. Its random path grants access to that single run's progress. The local viewer runs independently of the terminal and keeps the same URL until 30 minutes after it observes completion, or up to two hours if it cannot observe completion. Reopen the original URL during that period. GitHub retains the redacted progress artifacts for one day and the run's normal logs remain available separately.

GitHub Actions uploads small, immutable batches of stage events while the job runs. The local viewer reads those batches through the existing authenticated GitHub CLI. Its progress is typically a few seconds behind the runner. A missing batch or a run that stops before the first stage is shown explicitly. The terminal prints stage updates and the outcome. If the viewer is unavailable, the launcher falls back to GitHub Actions and extracts a summary from the logs.

Progress artifacts contain bounded task text, approved repository excerpts, accepted review previews, validated observations, tool activity and redacted check results. A separate candidate artifact contains the proposed files for publication. The dashboard never needs the API key, GitHub token, raw rejected responses or candidate source patches. Keep credentials out of tasks. The publisher independently verifies the tested candidate and any existing run branch and draft before treating a retried publication as successful.

## Retries and repairs

Each model stage allows up to two retries for transient provider failures, with waits of 60 and 120 seconds, and one correction for a recoverable response format error. Verification can retry a transient operation once. Uncertain publication writes require reconciliation and are never blindly repeated. The publisher checks the existing run branch and draft against the tested candidate before reusing them.

An edit that misses its anchor returns an error to the agent. Python syntax errors are reported after writing so the agent can fix them in place. The runner validates the files again before review. An invalid candidate, a review requesting changes or failed checks can trigger a repair in the same workspace. The run allows one implementation attempt and up to two repairs, independently of provider retries.
