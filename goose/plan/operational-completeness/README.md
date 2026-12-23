# Goose operational completeness

**22 December 2026 · Engineering assessment and proposed implementation sequence · No implementation changes**

Can an engineer close the terminal, inspect a run later and establish exactly what happened and what to do next? **Only in some cases.** Actions owns job status, the controller owns verification, GitHub owns the resulting objects, and the local viewer interprets fragments of all three. A passing work job can precede a failed publication. A failed publication can leave a real commit. A comment missing from the next poll is insufficient evidence of a reply.

The first milestone should make these facts independently visible. Keep the existing controllers, isolated verification, separate trusted publisher, manual intervention and local viewer. Give the launcher and dashboard the same rules for interpreting evidence. Where the evidence runs out, report what remains unknown and link to the relevant run or PR.

## Reading order

| Document | Engineering question |
|---|---|
| [01 · Current state](01-current-state.md) | Where do control and data actually move? |
| [02 · Gap register](02-gap-analysis.md) | Which findings are defects, risks or missing evidence? |
| [03 · Lifecycle and outcomes](03-task-lifecycle-and-outcomes.md) | How should a run be interpreted, including late evidence? |
| [04 · Recovery and delivery](04-recovery-and-delivery.md) | What can safely be repeated, restored or confirmed? |
| [05 · Observability and accounting](05-observability-and-accounting.md) | What can users see and trust about actions, freshness and spend? |
| [06 · Implementation roadmap](06-implementation-roadmap.md) | What ships together and what must pass first? |
| [07 · Testing and validation](07-testing-and-validation.md) | How can each claim be disproved or established? |
| [08 · Decisions and risks](08-open-questions-and-risks.md) | Which policies still require agreement? |

**Scope.** Existing single, swarm and PR feedback paths only. Keep the current roles, serial specialists, manual rounds, commands and verification gates. No additional engineering stages, workflow modes, browsers, application servers, runtime testing service or infrastructure migration. Chapters 1–2 describe evidence. Chapters 3–8 specify proposed behavior and explicitly identify current exceptions.

**Evidence boundary.** Local branch `goose/workflow-redesign` at `168476444571cc2fd833ad07a87dc6af1b5a9823` plus existing working changes. All 58 digests in the [audit index](../current-system-audit/16-evidence-index.md) matched. The installed workflow matched the template. The assessment used source inspection, archived events and in-memory function checks. No live dispatch, remote writes, paid calls or new full-suite run. Historical model evidence comes from the [private evaluation](../2026-12-22-behaviour/README.md). Its wrapper omitted normal publication and progress transport.
