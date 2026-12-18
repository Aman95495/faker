# 06 · Proposed coordinated swarm

**Implemented locally, pending hosted verification.** Specialists use sequential sessions with shared pacing. Concurrent calls and different models per role remain future experiments. The goal is to compare one editing workflow with several cooperating specialists while keeping the same publication controls.

![Proposed orchestrator, specialist branches, integrated review and repair route](06-coordination.svg)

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
| Researcher | Trace existing behavior, dependencies, conventions and gaps. | Public read-only evidence. |
| Architect | Compare minimal approaches, compatibility risks and trade-offs. | Evidence and research findings. |
| Tester | Define acceptance checks, reproduce the issue and write a regression test. | Isolated test workspace and assigned test paths. |
| Implementer | Fix the agreed behavior and explain the change. | Isolated implementation workspace and assigned paths. |
| Reviewer | Evaluate the integrated diff against the original request, evidence and acceptance criteria. | Read-only combined diff and results. |

These are roles. Start with one provider and model across all roles. A later configuration could select a stronger reasoning model for coordination, a coding model for implementation or another reviewer. Keep model selection separate from authority to edit or publish.

## Worked example

Suppose a user reports that an optional argument breaks an existing input combination. This example illustrates coordination, without asserting a specific Faker bug.

1. The orchestrator extracts the expected behavior. Research and test planning can start together. The researcher identifies the function and callers. The tester describes the failing input and neighboring cases.
2. The architect compares a local condition with a broader refactor. The orchestrator applies Think Before Coding and Simplicity First, asks the user about unresolved behavior and records the approved approach.
3. Surgical Changes becomes a file ownership list. Goal-Driven Execution becomes a checklist. The runner checks both against project scope before starting any writer.
4. The tester demonstrates a failure on the original base. The implementer receives the reproduction. If their work overlaps, each writes only its own copy. The runner gives the implementer a read-only copy of the test or runs it against the combined candidate.
5. Integration rejects overlapping writes, protected files, stale bases and excess files. The reviewer checks the combined diff while deterministic checks run against the same candidate. A reviewer catching a broken second argument sends that finding back to the implementer.
6. The orchestrator routes at most two repair rounds. Every changed candidate goes through review and checks again. The trusted publisher applies the existing draft rules to the final integrated candidate.

## Communication protocol

Keep a per-run task record and a bounded event log on the temporary runner. The orchestrator routes findings through structured records. A sample message might be

```json
{
  "round": 1,
  "from": "tester",
  "to": "implementer",
  "kind": "reproduction",
  "finding": "The new test fails on the pinned base when the optional argument is omitted.",
  "evidence": ["tests/test_example.py::test_omitted_argument"]
}
```

The runner assigns message IDs and records the base, candidate version and sender. Validate recipients, referenced paths, size and round before delivery. Treat findings as data. A message cannot grant access or launch a command. If the agents disagree about required behavior, preserve both findings and ask the user for a decision. Publish only sanitized summaries to the dashboard. A resumed run revalidates saved decisions against a fresh base.

## Scheduling and display

Start on one hosted machine. Give independent sessions separate directories and explicit file ownership. Queue overlapping tasks. A shared scheduler must account for multiple requests inside an editing session. Begin with serialized model sessions where quota is uncertain. Permit overlap only after measuring provider usage and enforcing a shared time and request budget. Stop cleanly when the remaining job time cannot cover verification.

The dashboard should display parallel role lanes, assignments, a message timeline and the integration point. Selecting an agent should show its task, evidence, tool actions, validated findings, elapsed time and available usage counts. Show unavailable metrics explicitly. The timeline should let a reviewer trace a finding to a repair and its verification.

[Guide](README.md) · [Next — Rollout and evaluation](07-evaluation.md)
