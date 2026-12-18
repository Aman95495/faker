# 04 · Operate and debug a run

## Reading the metro map

Follow the Plan line through evidence and review. Build is the editing session. Prove shows change review and verification. The Repair loop records later attempts. Select a station with events to inspect available instructions, excerpts, responses, tool activity and retry details. A pending station has no results yet. Check the run-level status and GitHub job link when a job fails before a station starts.

The Python runner writes redacted events as newline-delimited JSON. The Node relay attempts to upload new batches roughly every 12 seconds and on exit, with a ceiling of 180 batches per phase. The loopback viewer polls GitHub through your authenticated CLI. Delays, missed uploads or the batch limit can leave gaps. Check Actions for the authoritative job conclusion.

The random local URL grants access to that run. Keep it private. You can close the browser or terminal and reopen the same URL while the separate viewer lives. It expires 30 minutes after observing completion or after two hours if it cannot observe completion. After that use the GitHub run link. Progress and candidate artifacts request one day of retention, checkpoints seven days.

## What to do next

| Signal | Interpretation and action |
| --- | --- |
| Launcher rejects the branch | Check the remote, local changes and pushed SHA. Commit and push the intended runner before dispatch. |
| No run ID returned | Look in Actions for an existing dispatch before trying again. |
| No usable evidence | Check tracked paths, search globs and task identifiers. Revise the request if its scope is unclear. |
| Clarification or planning revision | Read the findings. Resume with a specific answer if the checkpoint is available. |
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
| Resume by run ID | Original task, recent clarifications and the valid prefix of the plan. Validated review and check feedback return only with a complete restored plan. | A new dispatch with a fresh base, fresh files and three candidate attempts. Up to five clarifications are retained. |

Verification and publication each allow one transient retry. Permanent authentication failures and unsafe content stop the relevant operation. A lost final edit summary or exhausted provider retries can still leave useful files for validation and review.

**Resume example.** Suppose Think Before Coding asks which exception to keep. Answer with `bash goose/run.sh --resume 123456789 'Keep ValueError for invalid input.'` using the actual run ID. The runner recollects evidence, revalidates saved handoffs in order and reruns the first missing or invalid stage. Even a valid handoff may need human reconsideration if the project changed substantially. Start a new task if the original assumptions no longer apply.

Checkpoints exclude candidate files. Unsafe stops, setup failures and some late publication failures can leave no checkpoint. A resume gets a new run ID and can create a separate draft. Check existing drafts first.

[Guide](README.md) · [Next — File map](05-files.md)
