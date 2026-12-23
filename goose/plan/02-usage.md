# 02 · Run a task

## In the existing Faker checkout

Open the **faker** folder containing `goose/` and `.git`. Run these checks from its root. They do not dispatch a task.

```bash
git status -sb
git remote get-url origin
gh auth status --hostname github.com
python3 -B -m goose.runner.pipeline config
```

Confirm that origin is your intended repository. Run the launcher from the pushed default branch in every repository. The current branch must be pushed at its local commit, with clean runner and workflow files. The launcher uses that branch’s **runner**. The code it edits comes from the **default branch** at checkout time. For example, a new runner on a feature branch can test itself against Faker’s master even before the runner changes merge. Local uncommitted product edits are absent from that hosted checkout.

## Install in a different project

1. Use a GitHub.com repository you control. For private projects complete the private setup below. Install Git, Bash, Python 3 and GitHub CLI locally. Sign in with `gh auth login` if necessary. GitHub hosts the model CLI and Docker checks.
2. Copy the entire `goose/` directory to the repository root. Review [project.yml](../project.yml) and replace Faker’s settings using the table below. Both configuration files use JSON syntax inside YAML files.
3. Run `bash goose/setup.sh`. It validates the configuration, installs two workflows and adds VS Code tasks when absent. Matching files are accepted. Review conflicting workflow files manually. Merge optional tasks into any existing task list yourself. Inspect the working tree if setup stops partway.
4. Review and commit the folder and installed files. Register the workflow by merging it into the default branch. Check packaging exclusions and test discovery for the destination project.
5. For a public project, in the repository’s **Settings → Secrets and variables → Actions**, configure `GOOSE_MODEL_API_KEY` for your chosen provider. The earlier `GOOSE_GEMINI_FREE_API_KEY` is a fallback. For either visibility, GitHub bundles PR creation and approval in **Settings → Actions → General**. Draft creation needs this setting. The publisher never approves a review. Use trusted branches for dispatch because the selected workflow and runner code receive credentials.

| Setting | What to choose |
| --- | --- |
| `agent` | Harness, provider, model, provider key variable and pacing. Faker uses Goose, Google, Gemini 3.1 Flash-Lite and 40 seconds. Check your project’s quota before dispatch. |
| Read scope and controls | Configure authorized paths and checks against preserved tests. See [delivery](13-delivery.md). |
| `context` and `search` | Approved project guides and patterns for relevant sources and tests. Include local contributor instructions here. |
| `private_agents` | Optional list of additional private profiles matching the agent schema. The approved identity selects one profile. |
| `edit` | Narrow patterns for files the agent can modify. Protected files remain blocked. |
| `image` and `setup` | Trusted Linux environment and dependency installation arguments. Setup has network access. |
| `targeted` | Optional command prefix accepting test paths or selectors. |
| `focused` and `full` | Lists of argument arrays for mandatory verification. Use literal arguments, with no shell expansion. |

## Private organization setup

Private execution is disabled by default. Install reviewed code on the default branch and dispatch from that branch. In Settings → Secrets and variables → Actions, set both repository variables:

- `GOOSE_PRIVATE_ENABLED` to `true` after organization approval.
- `GOOSE_PRIVATE_AGENT` to the exact slash-separated `harness/provider/model/key_env` from your approved project configuration.

Set a separate Actions secret `GOOSE_PRIVATE_MODEL_API_KEY` for ordinary providers. Vertex Express uses its own secret below. A missing private key fails closed. The public model keys are excluded. The approved provider will receive selected code, tasks, comments and tool results. Repository readers can see run artifacts and logs. Confirm provider data handling and the organization’s Actions allowance before enabling. Restrict workflow edits and secret access to trusted maintainers. For both repository types, review instructions require push access, including access inherited through teams.

### Vertex AI Express Mode

Use a [Vertex Express API key](https://docs.cloud.google.com/gemini/platform/models/start/express-mode) approved for this repository. The standard project and region endpoint with Google Cloud IAM credentials is a separate integration.

1. Open **Settings → Secrets and variables → Actions → New repository secret**. Save the key as `GOOSE_PRIVATE_VERTEX_API_KEY`. Keep the original provider secret for switching back.
2. Keep the existing `agent` block and add the object below to the optional `private_agents` array in `goose/project.yml`. Install the matching workflow from `goose/install/goose.yml` and review both changes on the private default branch.
3. Set the repository variable `GOOSE_PRIVATE_AGENT` to `goose/vertex-express/gemini-3.8-flash/GOOGLE_API_KEY`. Retain the private opt-in. Only use models available to your key. Confirm pricing before submitting a task.

```json
{"harness":"goose","provider":"vertex-express","model":"gemini-3.8-flash","key_env":"GOOGLE_API_KEY","pace_seconds":40}
```

The launcher command stays the same. Goose receives a temporary loopback token. The adapter adds the actual key only when sending a streaming request to Google's fixed Vertex endpoint. A missing key or unsupported model stops the run. There is no fallback to the other key. To switch providers on the private benchmark, change only the Actions variable `GOOSE_PRIVATE_AGENT` between runs. All task modes use the selected profile. Use one of these commands from the target repository checkout with an authenticated GitHub CLI.

```bash
# Use the existing Gemini Flash-Lite key
gh variable set GOOSE_PRIVATE_AGENT --body goose/google/gemini-3.1-flash-lite/GOOGLE_API_KEY

# Use the Vertex key
gh variable set GOOSE_PRIVATE_AGENT --body goose/vertex-express/gemini-3.8-flash/GOOGLE_API_KEY
```

Check the selection with `gh variable get GOOSE_PRIVATE_AGENT`. Each change applies to future runs for everyone using that repository.

## Submit one request

Each example below launches a separate cloud run. Pick one. The first is an example task, not a claim that a new run has occurred.

```bash
bash goose/run.sh 'Document en-US normalization to en_US in README.rst. Add a standalone example after the complete locale example. Preserve seeding docs.'
```

For longer tasks, create a Markdown brief suitable for the configured provider with a short title, observed behavior, expected behavior, reproduction, scope and acceptance checks. Substitute real paths in these examples.

```bash
bash goose/run.sh -f task.md
bash goose/run.sh -f task.md -f "sample data.md" 'Use the attached reproduction and add a regression test.'
bash goose/run.sh --files 'task.md notes.md'
```

Inline text comes first. Without it the first file supplies the task. Later files become attachments. Use repeated `-f` for paths containing spaces. The combined task limit is 12,000 characters. The first nonblank line supplies up to 72 characters of the draft title. File contents, excerpts and artifacts can be public. Keep credentials and unapproved data out of requests.

In VS Code select **Terminal → Run Task**. Choose **Goose: run a task**, **Goose: run the open file as a task**, **Goose: run task files** or **Goose: resume a stopped run**. Save the current file first. These tasks call the same launcher.

## Choose the execution strategy

Use `--single` or omit the flag for the existing workflow. Use `bash goose/run.sh --swarm -f task.md` for coordinated specialists. Resume inherits the checkpoint mode. For another project, set the tester’s file patterns and planning roles in [swarm.yml](../swarm.yml).

## Run a review round

Use `bash goose/run.sh --pr 12` or `bash goose/run.sh --swarm --pr 12 'Preserve the public API.'` with the actual PR number. This targets the current PR head, including previous human commits. Submitted inline threads, review summaries and general comments from people with push access are eligible. Common standalone acknowledgments and bot messages are skipped. Each round is manual. See [the review cycle](09-pr-feedback.md).

## Follow the result

Open the local dashboard URL printed by the command. Save the GitHub run link for later. Inspect any draft’s base commit, file diff, check outcomes and attempt history. A draft marked **Tests failing** needs more work. The runner never approves or merges it.

If a stopped run has an available `goose-checkpoint`, replace the example ID with the number from its Actions URL. An answer may contain up to 4,000 characters.

```bash
bash goose/run.sh --resume 123456789 'Keep the existing exception type and add a regression test.'
```

This creates a new run. [Recovery details](04-operations.md) explain which work carries over.

[Guide](README.md) · [Next — Inside the runner](03-runner.md)
