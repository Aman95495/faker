# 06 · Implementation sequence

[Gap register](02-gap-analysis.md) · [Acceptance tests](07-testing-and-validation.md)

The smallest useful release unit is a trustworthy outcome from an existing command. Keep job ownership and current tool permissions. Use the same redacted summary schema throughout. Build regression fixtures with each change. Reserve P2 for proving the integrated result.

```mermaid
flowchart LR
 A[P0.1 Outcome contract] --> B[P0.2 Delivery receipts]
 A --> C[P0.3 Checkpoint validation]
 B --> D[Enable safe recovery guidance]
 C --> D
 A --> E[P1.1 Events and freshness]
 A --> F[P1.2 Usage and admission]
 D & E & F --> G[P2 Release evidence]
```

## P0.1 · Establish identity and one interpretation

**L1, L2, O4 · all workflows.** Start with typed examples of the conflicting outcomes in [03](03-task-lifecycle-and-outcomes.md). Implement a small pure resolver, schema validators and bounded phase summaries at existing entry and exit points. Use validated job metadata when Python never starts. Correlate dispatches and handle shell errors explicitly. Apply denied-target filtering before adding any telemetry. Wire the watcher, terminal, fallback and job summary to this contract. Treat absent receipts conservatively until P0.2 lands.

**Preserve** one dispatch, existing CLI syntax, default-branch and private guards, no task content in run names, existing conditional job gates. **Risk** older artifacts may yield less confident results. Distinguish legacy evidence and preserve links. **Exit** T1/T2 and T7 denial fixtures pass across normal and fallback output. A lost acknowledgement never issues another POST.

## P0.2 · Reconcile delivery before allowing replay

**D1 then D2 · draft modes then review.** Add exact branch and draft confirmation to the current publisher. Carry expected effects into the observer. Extend the existing feedback collector to retain receipt evidence independently of actionable items. Record the conditional commit and each reply against the original version. Reconcile partial and ambiguous writes, including cancellation. This precedes positive resume advice because a stopped run may already have an externally visible result.

**Preserve** separate publisher rights, tested-base checks, digest validation, no execution of candidate content, existing failing-draft policy, no thread resolution. **Risk** extra reads compete with five-minute publish timeout and API limits. Bound them and return unknown on exhaustion. **Exit** T5/T6 including timeout after successful mutation, stale head and missing receipt. No duplicate side effects in replay fixtures.

## P0.3 · Tell the user whether recovery is possible

**R1, R2, R3 · draft paths, plus PR-specific guidance.** Implement the label and question fixes independently first. Add attempt binding, single eligibility decision, reason codes and validated restore before exposing commands. Show fresh files, evidence retained, answer limits and new-run cost implications. Keep automatic resume disabled. Suppress guidance for unresolved delivery. Budget-blocked work remains stopped pending policy.

**Preserve** safe text and size filters, legacy checkpoint parsing when safe, fresh checkout, PR re-snapshot and refusal behavior. **Risk** stale or unsafe evidence regains influence through an older format. **Exit** T3 and cancellation portions of T1/T5 demonstrate restore, replan, unavailable and unknown outcomes. All three P0 slices must agree on delivered work before release.

## P1.1 · Explain actual operations

**O1, O2, O5, W1, W2 · all workflows.** Bind activity to owner and attempt. Update event validation and aggregation before JS presentation. Carry review intentions, outstanding work and worker results separately from messages. Reconcile publication receipts, coverage and event freshness. Ensure the original error survives secondary failures.

**Preserve** serial ownership, optional delegation, human-triggered feedback, existing stage order and UI access model. **Risk** double counting legacy and new records or losing actor attribution when details expire. **Exit** T6–T8, including the three-replacement replay, stalled watcher and assignment failure.

## P1.2 · Make limits and retries credible

**U1, U2, O3 · all workflows.** Capture observation identity and coverage before changing admission behavior. Give explicit reasons for suppressed retries. Enforce supported limits at the closest observable boundary. Surface parent spend and current allowance when recovering. Decide the hard-limit policy before any claim about maximum charges.

**Preserve** configured pacing, caps, fail-closed unknown usage and bounded repair. **Risk** combining provider requests and harness sessions can double charge accounting, while an unmeasured request can disappear on retry. **Exit** T4/T9 including an interrupted stream, overshoot and parent run with unknown cost. Required before any paid validation.

## P2 · Establish operating evidence

**All IDs.** Replay the offline matrix against one exact release revision and its installed workflow. Then, only under separate authorization, verify the actual launcher, artifacts, observer and remote state on disposable targets. Compare operator-visible outcomes to independent GitHub reads. Record real execution and controlled fault tests separately.

**Preserve** no merges, no broadened rights, no requirement to delegate, no extra workflow modes. **Risk** a synthetic fixture can pass while ordinary dispatch or authenticated reads fail. **Exit** T10–T11 with exact versions, coverage limits and unresolved findings recorded. An unexercised real branch stays unverified. Stop release for false success, duplicate writes, unsafe resume advice, exposure of denied data or spending outside agreed enforcement.
