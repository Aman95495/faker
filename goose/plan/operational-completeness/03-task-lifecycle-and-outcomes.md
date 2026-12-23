# 03 · Proposed lifecycle and outcome rules

[Register](02-gap-analysis.md) · [Recovery and delivery](04-recovery-and-delivery.md)

## Minimum contract

Add a small validated summary at the existing work and publish boundaries. Use the current artifact channel and one deterministic Python interpretation shared by the local server, terminal follower and fallback. Keep the current stage events for detail. Summaries are evidence for display only. They grant no write permission and cannot replace candidate validation.

| Fact | Owner and required data |
|---|---|
| Submission | Launcher generates opaque random correlation ID before the single POST. Include it in a validated dispatch input and visible run name. Print it alongside repository and workflow. Never include task text in that identifier. |
| Attempt | GitHub repository, workflow path, run ID, attempt, controller SHA and actual project base. Record mode, optional PR/head and source run/attempt for resume. Distinguish controller and tested revisions. |
| Execution | Work summary includes schema version, identity, controller stop reason, last stage and role, attempt history references, verification verdict, candidate digest when present and expected effects. |
| Delivery | Publisher summary binds the same identity and artifact digest to ref, commit, PR, tested base, reply keys, observed IDs and per-effect state. Never require the candidate contents in the viewer. |
| Recovery | Question or safe reason, checkpoint artifact identity and validity, restore scope, conditions to proceed. |
| Observation | Last successful cloud poll, last event time, phase completeness, source of each fact and reconciliation timestamp. |

Write bounded, redacted phase summaries even on caught failures. Upload independently of verbose batches using the existing jobs' finalization paths where possible. Missing summaries remain possible. Validate schema, repository, workflow, run, phase, attempt, digest linkage and bounds before use. Treat conflicts as unconfirmed. Preserve the original job error if finalization fails. Have the workflow report the same verdict in its log or job summary when it has the evidence. GitHub's own conclusion stays visible.

## Transitions

```mermaid
stateDiagram-v2
    [*] --> Validating
    Validating --> Rejected
    Validating --> Dispatching
    Dispatching --> Unconfirmed
    Dispatching --> Queued
    Unconfirmed --> Queued: unique run identified
    Queued --> Running
    Queued --> Ended: cancelled or setup failure
    Running --> Running: bounded retry or repair
    Running --> Publishing: eligible artifact
    Running --> Ended: no-op, stop or failure
    Publishing --> Ended
    Ended --> [*]
```

- Submission and acceptance are milestones. A run ID is acknowledgement. Display provisioning as the observed setup job or step under queued/running. If GitHub gives no step, say so. A first poll may already see an ended run. Allow skipped observations.
- On missing acknowledgement, query matching workflow runs by correlation ID, repository, event, ref and SHA with bounded polling. One match attaches the watcher. Zero, multiple or inaccessible matches yield **dispatch unconfirmed** and an Actions link. Never retry the POST automatically. Identical ticket text alone proves nothing.
- Validate monotonic transitions per attempt. Ignore stale polls and mismatched artifacts. A newer attempt resets events, deadlines, question, totals, links and terminal timers. Retain older evidence only under its own identity. Resume creates a distinct run with lineage.
- Retry is a temporary operation status. A repair increments candidate attempt. Clarification terminates the job and may require a new dispatch. Recoverability is an independently validated property. There is no suspended machine.
- A terminal execution never becomes active through a late event. Evidence can refine unknown effects after termination. Timestamp later PR changes separately. Never turn a historical confirmed delivery into a claim that the PR is still open.

## Outcome table

Evaluate exact identity first. Display execution, delivery, recovery and observation quality side by side. An effect can be expected, confirmed, definitively absent/refused, unknown or inapplicable. Mark a partial result whenever some expected effects landed and others remain unconfirmed or blocked. Keep unknown items visible even with confirmed partial delivery.

| Evidence | Headline and next action |
|---|---|
| Active attempt with stale locally held data | Last observed running, status refresh delayed. Open Actions. No stop or retry inferred. |
| Work passed, publish pending | Checks passed, awaiting delivery. No completion yet. |
| Passed work, publish skipped unexpectedly or no receipt | Delivery unconfirmed or blocked if explicitly refused. Inspect publish job and run branch. |
| Passed, matching draft and successful run | Draft verified, awaiting human acceptance. Show PR and tested SHA. |
| Reviewed ordinary failing candidate and confirmed failing draft | Needs repair, draft delivered. Show failing checks. Exit unsuccessful. |
| Draft created against moved base | Draft exists, tested base stale. Show both revisions and require review. |
| Review with explicit zero eligible items and successful work | Completed without action. Show eligible count zero. No reply claim. |
| All expected review effects verified and no outstanding requests | Round complete. Counts by action, commit if any, links. Checks may be inapplicable for answers. |
| Pending replies delivered for clarification | Input needed. Show which replies landed and which decisions remain. A pending reply does not close a request. |
| Commit confirmed, reply two unknown | Partially delivered. Show confirmed commit and reply IDs, unknown and unattempted keys. Inspect before another round. |
| Cancelled or failed after writes | Keep cancellation/error and confirmed effects together. Never infer rollback. |
| No usable work summary, no remote evidence | Display GitHub conclusion and unknown task result. Link job. No success, resume or automatic redispatch. |

**Precedence.** Attach proven effects even when the run failed. Lead with partial writes requiring reconciliation, then cancellation, required input or specific blocking reason, then verification and successful delivery. Retain secondary causes. An observer error changes freshness only. Require successful execution plus verified expected effects or explicit no-op for exit zero. Preserve nonzero incomplete and failed paths and the internal follower fallback signal. Reuse the same verdict in shell fallback even if logs contain `Goose draft:`. If no trustworthy summary can be read, print the durable link and uncertainty.
