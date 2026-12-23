# 04 · Operate and debug a run

## Dashboard controls

One local URL follows one run. Views without corresponding data stay unavailable.

- **Single Agent** opens a stage rail, mascot and activity feed. Select a reached stage to pin its details. Select the central character to expand the stage history. Repairs appear when reached. Use Follow latest or Escape to follow live work again.
- **Swarm** shows the six roles. The highlighted role and moving connector indicate a current assignment. A tick means the role sent a handoff, not that every downstream check passed. Select a specialist to inspect handoffs, tools or referenced files. Roles work sequentially. Run stages shows the full timeline.
- **PR Reviews** opens automatically on a review dispatch. Choose a conversation for the accepted feedback preview, its reply and any verified round diff. The diff covers the combined commit. The viewer reads up to six files with 4,000 characters per patch from GitHub locally after matching the commit SHA and run message. Older runs can lack these events. Previous rounds links up to ten earlier runs found in recent GitHub Actions bot receipts on this PR. These links are best effort.
- **Motion** uses one local WebGL 2 context for articulated characters. Hover or focus a character to get its attention. Move the pointer over it to guide its gaze and click to inspect its work. Independent movements include blinks, beak expressions, typing, waving and tool gestures. A local sprite sheet covers unsupported devices. Animation stops in background tabs. Pause motion or enable the system reduced-motion setting. Use Tab and Enter to inspect details. Activity text is rendered as plain text.

Treat the viewer and repository artifacts as sensitive. Review previews include up to 600 characters of accepted feedback with author and file location. Pattern redaction cannot guarantee removal of every secret. Do not enter credentials. The viewer does not run patches or render comment HTML. A missing preview is not proof of a missing commit. Check the PR and run links.

The Python runner writes redacted events as newline-delimited JSON. The Node relay attempts to upload new batches roughly every 12 seconds and on exit, with a ceiling of 180 batches per phase. The loopback viewer polls GitHub through your authenticated CLI. Delays, missed uploads or the batch limit can leave gaps. Check Actions for the authoritative job conclusion.

The random local URL grants access to that run. Keep it private. You can close the browser or terminal and reopen the same URL while the separate viewer lives. It expires 30 minutes after observing completion or after two hours if it cannot observe completion. After that use the GitHub run link. Progress and candidate artifacts request one day of retention, checkpoints seven days.

## Read the usage bar

The first row stays visible when you switch between single-agent, swarm and review views. Each dashboard covers one GitHub run attempt. A resume gets its own totals. Compare equivalent tasks and remember to add prior attempts when comparing the cost of a complete solution.

| Display | Meaning |
|---|---|
| Model cost | USD for requests with a known price. Excludes GitHub Actions, discounts, credits, tax and any separate services. The label distinguishes a CLI report from a Vertex estimate. A dash means the price is unavailable. |
| Total tokens | Input and output combined. Cached input is part of input. Reasoning tokens are part of output. A partial total has an asterisk. |
| Elapsed time | GitHub run start to the current browser clock while live, then the recorded run finish. Includes runner setup, tool work, tests and intentional pacing. |
| Observations or AI sessions | Vertex HTTP measurements including tool turns, or one session per other CLI invocation. A session that ends without any observation adds one unavailable placeholder, so this is not an invoice request count. The coverage label counts records that supplied token totals. |
| Retries | Observed retry starts. A wait or a suppressed retry does not increment this counter on current runs. The separate repair count describes follow-up editing rounds. Edits count successful write tool actions and can include repeated changes to one file. |

**Usage details** separates stages, individual agent steps and sessions. These are three views of the same spend. Do not add them together. For example, a swarm editing stage can include coordination, a test writer and an implementer. A review round can have several triage calls. The terminal also prints a final summary when usage is available.

The activity panel counts successful operations by owner, including manager edits before an implementation stage. A replacement followed by reversal counts twice. The last collected net file count compares the workspace with its base. Review cards distinguish the decision, supporting evidence, unresolved work and publication receipt.

Each phase numbers complete events and closes with a final count. The viewer retains 400 recent activity rows plus counters. Gaps, expired artifacts, missing final counts and legacy batches restrict coverage. After 90 seconds of quiet activity the feed can be stale while the job is still running. A delayed Actions poll is separate from a silent agent. Inspect the independent job and delivery records before acting.

### Pricing and coverage

Budget checks happen before retry waits and harness sessions, again after pacing, and before each observable Vertex request. Internal calls inside other CLI processes cannot be individually admitted. A missing required measurement blocks more model work. An already admitted operation can exceed the allowance. Cost admission rounds each observation up to a microdollar. Resume gives the new run a separate allowance. Historical unknown usage remains unknown.

[Google's standard global text rates](https://cloud.google.com/model-garden/pricing) for Vertex Gemini 3.8 Flash are recorded in [usage.py](../runner/usage.py). Rates are USD per million tokens.

| Effective date in UTC | Noncached input | Cached input | Output including reasoning |
|---|---:|---:|---:|
| Through 31 December 2026 | $0.75 | $0.075 | $3.75 |
| From 1 January 2027 | $1.50 | $0.15 | $7.50 |

Each Vertex stream contributes its last available [usage record](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/GenerateContentResponse) once. The runner prices only consistent counts for this model. Check the rate table before relying on future estimates. For other Goose providers the viewer uses CLI token totals when available and leaves price unknown. This includes free-tier keys whose billing status cannot be established from the transcript. Claude Code can report a session cost directly.

Each observation carries run, attempt, role, time, session, observation ID, model, metering quality, pricing basis and allowlisted numeric usage. Unknown dimensions stay absent. The work receipt stores independent attempt totals. When totals disagree the bar uses that receipt and the breakdown remains partial. Uploaded duplicates are ignored. Totals survive the rolling event window. Missing batches, interrupted connections or withheld provider metadata can make totals incomplete. A coverage count is relative to events received. Use the provider invoice for exact charges.

## What to do next

| Signal | Interpretation and action |
| --- | --- |
| Launcher rejects the branch | Check the remote, local changes and pushed SHA. Commit and push the intended runner before dispatch. |
| No run ID returned | Look in Actions for an existing dispatch before trying again. |
| No usable evidence | Check tracked paths, search globs and task identifiers. Revise the request if its scope is unclear. |
| Clarification or planning revision | Read the findings. Resume with a specific answer if the checkpoint is available. |
| Incomplete JSON | Look for `Vertex finish MAX_TOKENS` and `JSON incomplete`. A completed transcript alone does not establish a valid answer. Diagnose the model budget before resuming. The runner logs only the category, counts and parser offset. |
| Provider wait | Read the classified error. A transient error can recover. A quota code and an authentication failure require different responses. Check the provider account for actual limits. |
| Invalid candidate | Inspect file scope, unique replacement anchors and syntax diagnostics. The next repair can use the existing files. |
| Tests failing draft | On the third candidate attempt, an approved diff with ordinary check failures can still produce a marked draft. Actions reports failure. Inspect each failed check. |
| No change, unsafe stop or unresolved review | No draft qualifies. Inspect the reason before submitting another task. |
| Base moved | Start a new task against the current default branch. If a draft was created during the race, compare its recorded SHA before review. |
| Viewer unavailable | Follow the GitHub run directly. The terminal has a fallback watcher. |

## Three different recovery mechanisms

| Mechanism | What carries forward | Limit |
| --- | --- | --- |
| Retry a model stage | Same stage data, plus a safe correction when appropriate. Editing retries can see workspace state. | Two transient retries with 60 and 120 second waits, plus one recoverable format correction. |
| Repair a candidate | Current files, selected plan, diff, available review findings and failed checks. | One initial edit plus two repairs. A session allows 40 turns, 15 minutes and six test requests, subject to the job deadline. |
| Resume by run ID | Original task, all accepted clarifications and the valid prefix of the plan. Validated review and check feedback return only with a complete restored plan. | A new dispatch with a fresh base, fresh files and three candidate attempts. A sixth clarification is refused. A changed policy, base or new answer invalidates decisions. |

Verification and publication each allow one transient retry. Permanent authentication failures and unsafe content stop the relevant operation. A lost final edit summary or exhausted provider retries can still leave useful files for validation and review.

**Resume example.** Suppose Think Before Coding asks which exception to keep. Answer with `bash goose/run.sh --resume 123456789 'Keep ValueError for invalid input.'` using the actual run ID. The runner recollects evidence, revalidates saved handoffs in order and reruns the first missing or invalid stage. Even a valid handoff may need human reconsideration if the project changed substantially. Start a new task if the original assumptions no longer apply.

Checkpoints exclude candidate files. Only a completed manual run of the same workflow can supply a checkpoint. A clarification during editing or change review, a missing base or a different base commit restarts planning with the original task and clarifications. Unsafe stops, setup failures and some late publication failures can leave no checkpoint. A resume gets a new run ID and can create a separate draft. Check existing drafts first.

[Guide](README.md) · [Next — File map](05-files.md)

### Reading a run

Open a stage, then expand an activity. Task, instructions, earlier decisions and cited paths appear separately. Review discussions show who wrote each message and preserve fenced code. Expand Structured data for the underlying fields. Tool actions show attempted changes. The publication stage can show a local preview of the published patch (up to six files and 4,000 characters each) after checking the commit. Use the PR for the complete diff. A preview may be absent on older runs. No patch is uploaded in progress events.

Tool events show fixed refusal categories where available, including unmatched or ambiguous replacement text, assignment boundaries and exhausted test budgets. Unknown errors retain the generic refusal label. Error text containing excerpts stays out of the event.
