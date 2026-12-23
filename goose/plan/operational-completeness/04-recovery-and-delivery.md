# 04 · Recovery and publication

[Outcome rules](03-task-lifecycle-and-outcomes.md) · [Current failure matrix](../current-system-audit/08-failures-and-resume.md) · [Current delivery path](../current-system-audit/10-git-and-delivery.md)

## Failure routing

Today [bounded](../../runner/progress.py#L223) retries an operation, [implement](../../runner/pipeline.py#L908) repairs a candidate and [resume_input](../../runner/pipeline.py#L68) starts a new investigation with eligible evidence. These have different costs and risks. Keep them distinct. Below, **possible** means only a safe non-review stop that actually reaches save and upload. A detected failure alone never authorizes resume.

| Detection and classification | Current automatic action and surviving evidence | Required user message and next action |
|---|---|---|
| Launcher preflight or POST failure | Local refusal or uncertain acceptance. No local checkpoint. | Report the exact guard or correlation result. Check Actions before any new submission. |
| Job never starts, checkout or installation fails | Actions job and failed step where available. No application retry or checkpoint. | Show last confirmed step and link. Correct access or setup and start fresh after ruling out an active job. |
| Checks.prepare or run_check infrastructure error | Known transient failures can retry once inside bounded checks. Lazy setup can escape. Possible checkpoint. | Separate setup, timeout and assertion. Identify failed command label. Inspect image or runner before retrying. |
| Provider transport, rate or service interruption | Default model allowance up to two transient waits within deadlines. A required usage observation may be missing. Possible checkpoint unless refusal intervenes. | Show last invocation, safe cause, wait, actual retry or suppression. Verify spend and provider availability. |
| Authentication, policy or unsafe data | Refusal stops execution. Ordinary pipeline Refusal currently suppresses checkpoint. | Explain safe category. Correct authorization or scope. No automatic replay or unsafe restore. |
| Bad tool request or tool process loss | MCP returns a bounded error within session or harness terminates. No per-tool checkpoint. | Show operation, role, refused/error and whether session continued. Never echo denied arguments. |
| Malformed handoff, editor interruption or specialist failure | One eligible format correction. Team exceptions propagate. Non-team editor may salvage changed files. Possible checkpoint. | Distinguish rejected summary from verified candidate. Show owner, stopped work and outstanding paths within grants. |
| Verification or change review failure | Up to three attempts total. Possible checkpoint on non-pass. Failing draft may already exist. | Show failures by digest and actual repair count. Inspect existing branch before fresh work. |
| Budget, pacing or deadline | Admission or stage rejects the next operation. Refusal may prevent save. A hard kill can lose all local evidence. | Show which limit, coverage and whether another call started. Resolve budget policy before new paid work. |
| Question | Workflow exits. Possible checkpoint, or PR pending replies. | Show safe question, origin, answer capacity and validated next action. No live waiting process. |
| Cancellation, job timeout, process kill | No reliable finalizer. Only uploaded evidence and remote effects survive. | Display cancellation or timeout when confirmed, otherwise last known status. Reconcile remote state first. |
| Checkpoint withheld, missing, expired, invalid or download failed | Existing upload ignores missing file. Write failure in finally can obscure original cause. | Preserve primary failure plus secondary recovery error. Withhold command. Recheck access or submit fresh when safe. |
| Candidate validation, upload or publish job setup failure | Passing work generally has no checkpoint. Artifact may exist for one day. | Name last completed boundary. Inspect job and branch. A candidate alone cannot authorize a new write. |
| GitHub read or write failure | Selected transport failures retry once in bounded publish. Initial feedback fetch is outside this loop. No atomic rollback. | Show verified objects, outstanding and unknown effects. Refresh before further action. |
| Progress or viewer failure | Polls can retry. No effect on cloud execution. Last snapshot may be stale. | State observation age and give run URL. Never use resume to reconnect. |

## R1–R3 · Eligibility before instructions

Today `run.sh finish` prints a conditional command. The dashboard only supports GET and has no answer form. [save_checkpoint](../../runner/pipeline.py#L1202) stores version 3, policy, mode, controller, base, task, guidance, handoffs, attempts, feedback, remaining work and sometimes a question. A passing run skips this save before later artifact operations. Files are never included. A failing draft may have both checkpoint and delivery.

1. Use one pure eligibility check for local advice and remote enforcement. Pass trusted run metadata and bounded checkpoint data separately. Verify completed dispatch, same repository/workflow and required branch, source attempt, artifact identity, expiry, size, safe JSON, version, mode, task, guidance and reason. Bind future checkpoints to run and attempt. Treat legacy v2/v3 without provable attribution as unverified when superseded. Fetch only with existing rights. Never persist checkpoint contents in viewer output.
2. Separate `unavailable`, `unknown`, `replan` and `restore prefix`. A listing alone proves neither download nor safe parsing. Hide commands during outage, after unsafe refusal, after ambiguous writes, or when a requested answer would exceed five entries. Recheck immediately at dispatch and on the runner. Preserve earlier source if a new resume fails. No automatic parent traversal.
3. A new answer, legacy decision format, changed policy, changed base or implementation question invalidates prior decisions as applicable. Retain validated task and guidance only. On compatible single runs restore the ordered valid prefix. Derive diagnostic labels from `check_names(settings)` and validate bounds and redaction. Record dropped diagnostics explicitly. Swarm investigates again with permitted historical evidence marked untrusted. Never restore prior verification as a pass.
4. Carry the manager's safe question into the same stop record as single. Distinguish unsafe input from an ordinary limit. A budget stop must never authorize bypass. Show that a new execution has a fresh checkout, new run ID, potential new charges and no previous edits. Display retained versus discarded evidence.
5. Show `bash goose/run.sh --resume 123456789 -f answer.md` only after positive validation, substituting the actual numeric run. For a compatible retry without a required answer use `bash goose/run.sh --resume 123456789`. For PR feedback, inspect receipts first and use `bash goose/run.sh --pr 12 "clarified guidance"` for a new round. No PR checkpoint. If uncertain, show `gh run view 123456789 --repo OWNER/REPO --json status,conclusion,jobs,url` with actual identifiers.

## D1 · New draft

Retain [publish.main and publish](../../runner/publish.py#L341) artifact size, SHA-256, base-bound file digest, manifest history, allowed scope, review, check labels and tree validation. Keep trusted code separate from candidate data. Compute expected effects before making requests.

1. Read default target, matching refs and PRs in all states. Require the tested SHA. Reuse only a unique run-owned branch with expected parent, message, modes and complete tree. Conflicts, closed PRs, conversions and unexpected heads stop writes.
2. After a commit or ref request, verify the resulting object and the named ref independently. Record a created object separately from a visible branch. A timeout requires lookup before any repeat. An unconfirmed write remains unknown. Never force-update, delete or blindly recreate.
3. Create or reuse the draft and verify by read-back against exact repository, head, ref, base SHA, open draft state, generated title/body and verdict. Emit a confirmed delivery only after this check. A changed base after creation leaves an existing object with stale verification. Report both facts. Require human acceptance even on green.
4. Preserve the failing-draft path and nonzero conclusion. For a missing or stale receipt after job loss, read remote evidence under existing permissions. If the expected digest or identity cannot be reconstructed, show the observed link as unconfirmed. A new run ID does not deduplicate prior work.

## D2 · Existing branch and replies

[feedback.snapshot](../../runner/feedback.py#L195) filters items for work. [update.publish_review](../../runner/update.py#L33) needs a separate view of receipt evidence before filtering. Keep eligibility, writer checks, non-deleting passing candidate restriction and `expectedHeadOid`.

- Freeze expected keys and their actions at the reviewed head. Refresh branch, target, base, title, bounded description, rights and versioned conversations before writes. A change beyond the compared description excerpt is currently unverified. Stop on conflicting revisions or new work. Do not equate a missing key with a posted reply.
- After mutation, check parent, message, full tree and live branch head. Reconcile an already-landed commit before attempting another. If only a commit landed, record partial delivery and retain its link.
- For each reply correlate PR, thread/root, version key, trusted bot identity, body fingerprint and run reference. Distinguish final `goose-review` from `goose-pending` with its head/answer digest. Capture remote comment ID and link. Confirm through a matching read, including receipts filtered out of the pending list. An earlier matching response is already satisfied, never count it as newly posted.
- On a timeout perform bounded reads only. If ambiguous, stop, mark this key unknown and later keys unattempted. Record resolved, withdrawn, ineligible or changed items separately when proven. No guessed success, duplicate reply, auto-resolution or rollback. Keep a pending answer outstanding even when the POST succeeded.
- Reconcile at the end and after any caught exception. A missing final record after termination downgrades confidence. Remote inspection remains authoritative for observed effects. Never execute candidate code during reconciliation.
