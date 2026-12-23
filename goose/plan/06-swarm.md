# 06 · Manager-directed swarm

Run `bash goose/run.sh --swarm "task"`. The default command still uses the single-agent plan. Roles share a provider and run sequentially to respect pacing.

```mermaid
flowchart TD
 M[Autonomous manager] -->|Edit and test directly| D
 M -->|Keep own workspace| X[Direct session]
 X --> D
 X -->|Consult| S
 V -->|Repair own work| X
 M -->|Scoped question| S{Select specialist}
 S --> R[Researcher]
 S --> A[Architect]
 S --> T[Test investigator]
 R & A & T -->|Private report| M
 M -->|Integrated proposal| G[Independent plan review]
 G --> C[Manager assigns files]
 C --> I[Source and docs]
 C --> W[Tests]
 I & W --> D[Trusted integration and independent diff review]
 D --> V[Isolated checks]
 V -->|Up to two repairs| C
 V -->|Reviewed result| P[Draft gate]
```

The manager can act directly, retain ownership for further sessions, or coordinate separate writers. It chooses zero to three consultations by default, including repeat visits. It can stop for clarification. The rest of this section describes the split-writer route. A separate reviewer sees the proposed plan and original evidence. The orchestrator chooses either writer or both and supplies separate objectives and exact file lists. Each gets a separate workspace, only its own earlier work, assigned evidence and permission to read its write targets. No peer edits or report history enter its packet. The manager can summarize relevant findings in its assignment. Prompt wording alone cannot guarantee independence.

The manager assigns every [pending file](11-execution-contracts.md) to its owner before any writer starts. No assignment can add a write outside the plan. Integration checks for missing files and can submit a [smaller candidate](12-harness-review.md) for extra verification. Only the runner executes tests on integrated changes. The independent diff reviewer sees the task, evidence and actual diff without manager deliberations. Each round is subject to path ownership, file limits, review and deterministic checks. For a PR review the grouped feedback plan replaces exploration. Resume rebuilds manager context from the task and clarifications.

See [swarm.yml](../swarm.yml) for allowed specialists, delegation budget and test ownership. The dashboard receives assignment and report events. It has more visibility than an individual worker. Reviewers retain merge authority.

[Guide](README.md) · [Next — Evaluation](07-evaluation.md)
