# 06 · Coordinated swarm

**Private hosted draft creation verified with two specialists.** Specialists use sequential sessions with shared pacing. Concurrent calls and different models per role remain future experiments. The goal is to compare one editing workflow with several cooperating specialists while keeping the same publication controls.

![Orchestrator, specialist branches, integrated review and repair route](06-coordination.svg)

## User experience

```bash
# Available today and retained as the default
bash goose/run.sh 'Fix the reported behavior and add a regression test.'

# Explicit choices
bash goose/run.sh --single 'Fix the reported behavior and add a regression test.'
bash goose/run.sh --swarm 'Fix the reported behavior and add a regression test.'
```

Use one optional dispatch input with a single-agent default. Reject contradictory modes. Support task files in either mode. A resume should inherit its checkpoint’s mode, treating old checkpoints as single-agent. Keep one run link, one dashboard URL and at most one draft for the combined result.

## Roles and ownership

| Role | Deliverable | Access |
| --- | --- | --- |
| Orchestrator | Break down the task, decide which findings need follow-up, consolidate the plan and assign repairs. | Read findings and propose assignments. Runner validates them. |
| Researcher | Trace existing behavior, dependencies, conventions and gaps. | Approved read-only evidence. |
| Architect | Compare minimal approaches, compatibility risks and trade-offs. | Evidence and research findings. |
| Tester | Define acceptance checks, reproduce the issue and write a regression test. | Isolated test workspace and assigned test paths. |
| Implementer | Fix the agreed behavior and explain the change. | Isolated implementation workspace and assigned paths. |
| Reviewer | Evaluate the integrated diff against the original request, evidence and acceptance criteria. | Read-only combined diff and results. |

These are roles. Start with one provider and model across all roles. A later configuration could select a stronger reasoning model for coordination, a coding model for implementation or another reviewer. Keep model selection separate from authority to edit or publish.

## Worked example

Suppose a user reports that an optional argument breaks an existing input combination. This example illustrates coordination, without asserting a specific Faker bug.

1. The orchestrator extracts the expected behavior. Planning runs in sequence. The researcher identifies the function and callers. The tester describes the failing input and neighboring cases.
2. The architect compares a local condition with a broader refactor. The orchestrator applies Think Before Coding and Simplicity First, asks the user about unresolved behavior and records the approved approach.
3. Surgical Changes becomes a file ownership list. Goal-Driven Execution becomes a checklist. The runner checks both against project scope before starting any writer.
4. The tester demonstrates a failure on the original base. The implementer receives the reproduction. If their work overlaps, each writes only its own copy. The runner gives the implementer a read-only copy of the test or runs it against the combined candidate.
5. Integration rejects overlapping writes, protected files, stale bases and excess files. The reviewer checks the combined diff before deterministic checks run against the same candidate. A reviewer catching a broken second argument sends that finding back to the implementer.
6. The orchestrator routes at most two repair rounds. Every changed candidate goes through review and checks again. The trusted publisher applies the existing draft rules to the final integrated candidate.

## Communication protocol

The coordinator selects a target of `tester`, `implementer` or `both`. Each worker receives the assignment and up to eight recent messages. A check naming a changed file with a line and column includes that file’s owner in repair. Ownership is enforced separately by the workspace and integration checks.

```json
{
  "id": 8,
  "base": "<commit SHA>",
  "round": 1,
  "sender": "tester",
  "recipient": "implementer",
  "points": ["Added a regression check for an omitted argument."],
  "paths": ["tests/test_example.py"]
}
```

## Scheduling and display

One hosted runner runs specialist sessions sequentially. The dashboard shows handoffs inside the shared stages. Inspect the implementation stage to see team messages, workspace tools and the integrated change. Independent parallel lanes and per-role model usage counters are future work.

[Guide](README.md) · [Next — Rollout and evaluation](07-evaluation.md)
