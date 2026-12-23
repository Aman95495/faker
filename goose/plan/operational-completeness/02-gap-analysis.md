# 02 · Evidence and work register

[Index](README.md) · [Audit priorities](../current-system-audit/15-operational-completeness.md) · [Test oracles by ID](07-testing-and-validation.md)

Each row is a work item. The source column describes the issue and its cause. The contract states the required change and affected workflow. The last column names prerequisites and the test that must demonstrate completion. **All** includes review, **draft** means single and swarm. A reproduced function result establishes that behavior only. A possible remote race remains a risk until observed.

## Confirmed defects

| ID | Evidence, location and cause | Required behavior and scope | Depends on · proof |
|---|---|---|---|
| R1 | [pipeline.restored_feedback](../../runner/pipeline.py#L740) accepts focused/full only while [check_names](../../runner/publish.py#L274) includes controls. A mixed map returns empty. | Single restoration must retain valid configured control diagnostics with the same safety limits. Derive accepted labels and capacity from the validated profile. Reject unsafe data explicitly. | None · T3 round trip |
| R2 | [pipeline](../../runner/pipeline.py#L825) emits manager clarification via finish_handoff and returns without assigning the question as the single loop does. save_checkpoint defaults to empty. | Swarm must persist the safe question and origin for eligible stops, or say why withheld. | R3 · T3 manager stop |
| O1 | [app.js derive](../../dashboard/app.js#L97) counts tools only for agent-kind stages. Team.plan can write during model-kind context. Archived run 51008671620 replay produced 3 parsed replacements and 0 counted edits. | Swarm and shared counters must reflect successful operations independent of display stage, distinguish owner, failure and net changes. | L1 · T7 replay |
| O2 | [reviews](../../dashboard/app.js#L826) maps ok to Question. [review_round](../../runner/review.py#L125) emits action independently, including verify and decline. | PR cards show action, disposition, checks and posted state independently. | L1, D2 · T6 triage matrix |
| O3 | [bounded](../../runner/progress.py#L223) emits retrying before checking remaining delay. The next admission can refuse before a request. [Historical flags trial](../2026-12-22-behaviour/07-performance.md) recorded a scheduled retry that never ran. | All modes distinguish scheduled, started and suppressed retries. Preserve both trigger and blocking reason. | L1, U1 · T4 no extra call |
| O4 | [tools.summary and serve](../../runner/tools.py#L366) strip failed read targets in reader mode but editor summaries can retain a denied filename. [Prior canary](../2026-12-22-behaviour/06-security.md) showed the name only. | All tool summaries must suppress denied targets before buffering, saving or emitting. Keep operation class and safe denial reason. | None · T7 canary |

## Reliability and delivery gaps

| ID | Evidence, location and cause | Required behavior and scope | Depends on · proof |
|---|---|---|---|
| L1 | [terminal](../../runner/pipeline.py#L80), [follow](../../dashboard/server.py#L473), app.js render and [shell fallback](../../run.sh#L95) infer outcomes differently. Successful review can simply mean an empty batch. Discovery of an open draft checks less than publish. | All modes need one interpretation of attempt, verification, expected effects, observed effects and intervention. Keep unknown distinct from failed. | None · T1 shared fixtures |
| L2 | [run.sh POST](../../run.sh#L90) has no submission identity before acknowledgement. Network loss can hide acceptance. A later manual submission has another run ID. No observed duplicate claimed. | All modes correlate one submission to one verified run if possible. Block automatic redispatch on ambiguity. | L1 · T2 lost acknowledgement |
| R3 | [finish](../../run.sh#L95) suggests conditional resume on non-draft stops. [main](../../runner/pipeline.py#L1306) suppresses all caught Refusal checkpoints including budget stops. Upload tolerates missing files. Generic checkpoint name does not bind attempt. | Draft paths offer a command only for a validated available checkpoint with safe delivery state. Separate cause from eligibility. PR feedback always starts a new round. | L1, delivery evidence for positive eligibility · T3 |
| D1 | [publish](../../runner/publish.py#L341) checks matching branches and PR metadata but prints the URL before final base comparison. [final_draft](../../dashboard/server.py#L244) can discover an object without proving its verdict. | Draft paths record exact commit, ref, PR and base confirmation individually. Preserve existing collision checks. Surface stale-after-write alongside the object link. | L1 · T5 remote comparison |
| D2 | [publish_review](../../runner/update.py#L33) skips missing eligible keys, ignores the successful POST response and cannot confirm a lost final reply from a filtered list. A prior commit and earlier replies can survive failure. | PR delivery needs direct receipt evidence for every version, independent branch result and unresolved list. Reconcile before any repeat. | L1 · T6 side-effect ledger |
| W1 | [Team.execute](../../runner/swarm.py#L323) forwards points and paths, but final status can be ok if any files exist. `session_result` permits an error annotation that this path does not forward. | Swarm retains individual owner status, missing work and interruption even if integrated files exist. Keep file validation authoritative. No proven bypass of final checks. | L1 · T8 mixed owners |
| W2 | [review.classify inside review_round](../../runner/review.py#L74) handles low confidence and explicit clarification. [Observed review](../2026-12-22-behaviour/04-pr-review.md) declined an undefined convention. Confidence cannot establish evidence. | PR decisions retain cited rationale, separate unresolved requests and surface missing decisions. Test actual answer content, including mistaken advice. | L1, D2 · T6, T10 |

## Observability and accounting gaps

| ID | Evidence, location and cause | Required behavior and scope | Depends on · proof |
|---|---|---|---|
| O5 | [relay](../../runner/relay.mjs#L46) advances sequence on failed upload while retaining offset. [poll](../../dashboard/server.py#L95) detects some internal holes but has no final expected range. Local HTTP success can hide old upstream data. | All modes show attempt-specific freshness, incomplete history and confirmed final evidence despite transport loss. | L1 · T7 lost tail |
| U1 | [measure/admit](../../runner/agents.py#L140) coalesce exhausted and unknown. [Vertex bridge](../../runner/vertex.py#L121) can send missing data in finally. Six unpriced observations and four affected runs in the prior evaluation. | All modes track observations, missing dimensions, session identity, retries and outcome separately. Preserve fail-closed admission when a required measure is unknown. | L1 · T4, T9 |
| U2 | Agent counters are local to each run. A single CLI session spans many calls. Historical feature estimate $0.739781 on a $0.60 admission threshold. | All modes disclose per-session overshoot risk, check before new work, separate attempt and lineage spend and refuse unsupported hard guarantees. | U1, R3 · T9 |

## Architectural limits and missing evidence

- **A1 · Non-atomic writes.** GitHub branch updates, PR creation and reply POSTs are separate operations. D1/D2 must tolerate divergence. No evidence supports exactly-once remote effects after an ambiguous response.
- **A2 · Ephemeral execution.** VM loss before a final upload can remove all work. R3 and O5 must make lost evidence explicit. A checkpoint is a planning aid. It cannot recover file bytes.
- **A3 · Semantic coverage.** [Historical verification](../2026-12-22-behaviour/05-verification.md) found a stream regression after approval and passing configured checks. T8/T10 must distinguish tested coverage from acceptance. General task correctness remains a human decision.
- **Missing tests.** The [test audit](../current-system-audit/13-testing-and-reliability.md) records selected local passes. It leaves normal authenticated transport plus publisher, real specialist participation, expiry, cancellation during writes and organization policy unestablished. T10–T11 cover the feasible parts.
- **Deferred.** Durable viewer restoration, saving candidate files across jobs, cross-repository spending coordination and provider invoice reconciliation are unnecessary to tell the truth about the current run.

## Reproduction notes

This assessment called `restored_feedback({"feedback": [], "failures": {"focused 1": "failed", "controls 1": "failed"}}, {})` in Python with bytecode disabled. Result `({}, [], {})`. This demonstrates diagnostic loss when restoration reaches this helper. It does not remove checks from a future run.

For O1 the local swarm manifest and archived small-swarm event lines were passed to the current pure `Goose.derive` in Node. All three `replace_in_file` messages had stage `context` and parsed successfully. See the [archived trace](../2026-12-22-behaviour/traces.json). This isolates display filtering from transport. No raw private events were copied.
