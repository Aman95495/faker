# 05 · Progress, usage and limits

[Current dashboard](../current-system-audit/06-dashboard.md) · [Meter audit](../current-system-audit/12-observability.md) · [Measured history](../2026-12-22-behaviour/07-performance.md)

## O1–O5 · Make the observed action the unit of counting

[emit](../../runner/progress.py#L194) currently carries time, stage, status, message and bounded details. [Team.send](../../runner/swarm.py#L70) and [tools.serve](../../runner/tools.py#L425) contribute human-readable records. [derive](../../dashboard/app.js#L55) reconstructs actions from a subset of events. This loses manager activity and can lose older actions after the viewer trims history.

| Producer | Minimum additional evidence | Consumer rule |
|---|---|---|
| Controller | Actual mode, stage, role, session, candidate attempt, start/end and reason | Use actual mode after resume. Keep PR context separate from execution strategy. Label restored, skipped, failed and repaired individually. |
| Tool server | Stable operation ID, authorized role, operation type, safe outcome, optional allowed path | Count successful replacements, creates and deletes in every stage once. Keep tool tests, deterministic checks, denied calls, distinct files and net candidate files separate. |
| Manager and workers | Assignment ID, sender, recipient, attempt, returned status, interruption and integration result | Direct work has a manager owner. A request alone is no proof of a completed specialist session. Never infer an owner from nearby text. |
| Verification | Base, candidate digest, check label and status, coverage limitations | Group results under the matching attempt. A later repair supersedes earlier bytes only after its own checks. |
| Review and publisher | Per-key classification, action, evidence status and delivery receipt | Show proposed, pending, posted, declined, blocked, stale and unknown on separate decision and delivery fields. Hide private text beyond existing policy. |
| Retry controller | Trigger, operation, requested wait, allowed retry index, actual start or suppression | Count retries started separately from waits, schema corrections and implementation repairs. A deadline refusal supersedes a scheduled wait. |

Use a bounded optional structured section on the current event contract. Update producer, ZIP validation, aggregation and JS together. Preserve legacy parsing for existing runs with an explicit partial-history label. Never place raw tool arguments, denied paths, model transcripts, credentials or checkpoint contents into new records. Filter before action buffering and rendering. Keep text rendering and loopback URL isolation.

## Transport and freshness

[relay.mjs](../../runner/relay.mjs#L46) normally flushes roughly every 12 seconds, with 175 periodic and 180 total batch slots per phase. [Watcher.poll](../../dashboard/server.py#L95) processes at most 20 new artifacts at a time, polls after roughly six seconds and retains 400 ordinary events. `follow` polls locally and can finish review before later receipts arrive. An API error upstream can coexist with successful localhost requests.

- Give each complete event a stable sequence at one serialization boundary per run attempt and phase. Preserve the same event identity across repeated uploads. Include first/last event numbers, count and final produced watermark in independent phase metadata. An upload sequence hole alone may represent retransmitted bytes.
- Deduplicate before aggregation and trimming. Preserve counters, stop reason, question and receipts independently of detail eviction. Validate conflicting duplicate IDs as incomplete. Reset per-attempt data and timers together. Do not mix work and publish sequences.
- Display last successful Actions poll, event age, pending downloads, gap and final coverage separately. After two missed expected polls show delayed observation with time and link. Quiet model time with fresh polls remains quiet. A missing final watermark yields unknown completeness even when no numbered hole exists.
- Prefer a matching final summary over a generic relay stop. Drain within a bounded reconciliation window shared by review and draft. When that expires, return an explicit unconfirmed outcome and durable link. Preserve terminal job state on delayed artifacts. Never leave a spinner as the only explanation.
- Keep the terminal useful without the viewer. Print the same reason, observed effects, retry state, eligibility and next action. A lost local process does not cancel work.

## U1–U2 · Account for what can actually be observed

[Agent.__call__, measure and admit](../../runner/agents.py#L140) share counters within a run. [Vertex](../../runner/vertex.py#L64) meters requests in finally. A timeout or missing session sample can produce an empty observation. [usage.py](../../runner/usage.py#L20) accepts totals separately from complete component counts. Direct Goose CLI gives session totals without this pricing calculation. Claude CLI can include a reported cost. Vertex cost is a model/date-dependent estimate. None establishes a final invoice.

The earlier seven trials used Vertex Gemini 3.8 Flash, 28 sessions and 305 accounting records, 299 priced. The known estimate was $2.113872. Four runs were affected by unpriced observations. The current Faker [profile](../../project.yml) uses Google Gemini 3.1 Flash-Lite and [flow](../../flow.yml) limits 60 calls and 3,000 seconds. Missing cost alone does not trigger that profile's admission refusal.

### Proposed accounting contract

1. Open one session record on admission with role, stage, run, attempt, candidate attempt, reason and stable ID. Track admitted but never started separately. Close on normal return, interruption or caught error. A lost close remains incomplete. Record actual provider requests only where observable. Never add session token totals to the same requests twice.
2. Attribute each measurement to a session and stable observation ID. Store provider/model, metering level, known token components, total, price source, rate version, cost unit, and safe missing reason. Keep numeric zero distinct from missing. Unknown components do not invalidate a valid total. Separate provider or CLI reports, calculated estimates and unavailable values.
3. Aggregate once per ID before filtering UI events. Report known totals and measured/priced denominators, observation completeness, elapsed time, calls and retry counts. Reconcile against the independent work summary. With a missing tail, even the denominator may be unknown. Show partial coverage on every surface.
4. Check remaining time, calls and applicable amounts before scheduling a wait, then revalidate after pacing and immediately before invocation. Keep the existing conservative block on missing required measurements. Identify exhausted versus unknown independently. Non-model verification and reconciliation should not consume a model allowance.
5. A session threshold can overshoot while a session runs. At observable request boundaries recheck applicable limits before forwarding further requests. Do not advertise a hard cap without enforceable upper bounds. If strict spending is required and the adapter cannot enforce it, stop before starting and explain the limitation.
6. Keep run, rerun attempt and resumed lineage totals separate. Reference prior immutable summaries, never trust checkpoint text as monetary authority. Detect duplicate parents and missing history. Show a new allowance explicitly before dispatch. Do not silently grant additional spending under a task-wide cap. See [policy decisions](08-open-questions-and-risks.md).
