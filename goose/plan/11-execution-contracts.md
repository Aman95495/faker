# 11 · How a decision becomes a tested change

The same command still starts a task. Choose one of these examples in a configured repository.

```bash
bash goose/run.sh --single "Fix empty labels returning None. Preserve the treatment of missing values."
bash goose/run.sh --swarm "Let callers supply a label prefix. Existing calls must retain their behavior."
bash goose/run.sh --pr 12
bash goose/run.sh --swarm --pr 12
```

## The failure that motivated this design

A planning call could refer to a file as `@5`. A later editor might receive only four files. The runner converted the structured paths, but left the old number inside instructions. That made the plan ambiguous. We cannot attribute a particular model decision to this defect alone.

The runner now turns call-local numeric references into repository paths before accepting a handoff, including prose, assignments and work items. Old checkpoints with unresolved numeric citations lose that part of the plan. Newly created files are available to the diff reviewer by citation.

## One shared execution rule

```mermaid
flowchart TD
  S[Single agent] --> A[Reviewed work plan]
  M[Manager and specialists] --> A
  R[Authorized PR comments] --> T{Intent per conversation}
  T -->|Question| Q[Explain from evidence]
  T -->|Verify| V[Run configured checks]
  T -->|Change| G[Group requests by file and intent]
  G --> W
  A --> W[Grant only required writes]
  W --> D{Actual changed paths}
  D -->|Outside plan| X[Stop]
  D -->|Eligible smaller patch| I
  D -->|Incomplete| B{Repair budget left?}
  B -->|Yes| W
  B -->|No| X
  D -->|Complete| I[Review behavior and diff]
  I -->|Clarification or unsafe| X
  I -->|Smaller patch| C{Reviewer justification and comparative tests?}
  C -->|Yes| F
  C -->|No| B
  I -->|All files| F[Focused and full checks]
  F -->|Rejected or failed| B
  F -->|Accepted and passing| P{Task type}
  P -->|New task| N[Draft for a human]
  P -->|PR round| H[Confirm replies and update existing branch]
  Q --> H
  V --> H
```

See [smaller patch criteria](12-harness-review.md) for the extra verification route. Only changes covering the full work list qualify for a failing draft. For new tasks only, an independently approved candidate with failing tests on the final attempt can still produce the existing **Tests failing** draft. A rejected or incomplete candidate never qualifies. An existing PR requires passing checks before an update. A question alone causes no branch write.

## What the runner records

The planning field `paths` means supporting evidence. The `work` list names planned edits and bounds write access. A helper that can be reused without editing belongs in evidence. A file goes in work only when it must change. An illustrative fragment follows.

```json
{
  "kind": "bug",
  "work": [
    {"path":"src/labels.py","action":"Handle empty labels separately from missing values","check":"label('') returns an empty string"},
    {"path":"tests/test_labels.py","action":"Cover empty and missing values","check":"Empty input fails before the fix and missing input remains unchanged"}
  ]
}
```

Each work item has one unique path, one action and a check. Review edits also list the related comment IDs. Plans allow one to six files. The runner rejects protected paths, writes outside configuration and existing files absent from the evidence. Bug and feature plans cannot consist entirely of configured test paths. Keep `test_paths` in [swarm.yml](../swarm.yml) accurate even in single-agent mode. Test-only work, documentation and behavior-preserving cleanup use `maintenance`.

| Decision | Who owns it | What confirms it |
|---|---|---|
| What to build | Planner or manager | Original task, constraints and independent review for new work |
| What to edit | Approved work list or grouped PR plan | Workspace grants and the final diff |
| What is missing | Runner | Required paths minus actual changes |
| Whether behavior is correct | Reviewer and configured test suites | Diff review covers every changed path, followed by deterministic checks |
| Whether to merge | Human reviewer | Inspect the PR and evidence |

A touched file can still contain a wrong fix. Mechanical coverage does not establish semantic correctness. Check text is guidance, never an executable command. Test selection stays in project configuration.

## Three distinct operating patterns

**Single agent.** Context identifies current behavior. Brainstorm recommends an approach and compares real alternatives when useful. Assumption checking resolves ambiguity. Simplification selects the smallest solution. File planning defines work. Acceptance checks define measurable outcomes. Plan review approves or stops. The editor follows that decision. For a bug, reproduce the specific failure, restore the invariant and keep a control case. For a feature, connect public usage to implementation and test boundaries and old defaults. Stop before expanding scope. When a clarification arises during editing or change review, resume rebuilds planning with the user's answer.

**Swarm.** The manager chooses investigations and integrates reports. Only the manager receives team memory. It assigns the pending files to their owners and gives each a specific objective. Writers see their own work, evidence and allowed files. The runner enforces ownership and merges file data for independent review and checks. On repair the manager can route just the affected work. Calls are sequential. Splitting tightly coupled work can cost more than one editor.

**PR review.** A round evaluates questions, verification requests and changes separately on the PR head. The grouping step covers every actionable ID and reconciles overlapping requests. The editor can be a single worker or a team. The final reply must cite the files mapped to that request. Earlier answers referring to changed files are reconsidered. If any final response is unsupported, withhold the candidate and candidate-dependent replies. The publisher checks the head and feedback again. Humans resolve conversations.

## Research and design decisions

| Source | How it influenced this implementation |
|---|---|
| [Stripe Minions](https://stripe.dev/blog/minions-stripes-one-shot-end-to-end-coding-agents-part-2) and [OpenAI harness engineering](https://openai.com/index/harness-engineering/) | Keep file permissions, missing-work detection, tests and publishing under deterministic control. |
| [Amazon Kiro feature specs](https://kiro.dev/docs/specs/feature-specs/) and [bugfix specs](https://kiro.dev/docs/specs/bugfix-specs/) | Separate new functionality and compatibility from correcting a failure and preserving unaffected cases. |
| [Anthropic on long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) and [multi-agent systems](https://www.anthropic.com/research/multi-agent-research-system) | Make progress explicit, bound delegation and isolate worker context. The research-agent results do not predict coding performance. |
| [Google Research on review feedback](https://research.google/blog/resolving-code-review-comments-with-ml/) | Interpret review text alongside its specific code context. Reconcile the suggested edit against current code. |
| [Agentless](https://arxiv.org/abs/2407.01489) and [Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657) | Separate localization, generation and validation. Test for overlooked work, conflicting assignments and incomplete verification. |
| [SWE-bench](https://arxiv.org/abs/2310.06770) | Evaluate actual repository behavior on a fixed pre-fix snapshot. Keep historical fixes and hidden evaluation tests out of agent context. |

## Evidence and remaining limits

[Execution tests](../tests/test_execution.py) exercise a bug and a feature in four modes on temporary Git repositories. They use scripted answers, real workspace file operations, known Python fixture assertions and manifest validation. No generated code runs on the host. They do not exercise live model quality, container isolation or GitHub publication. A meaningful comparison still needs the same historical tasks, identical budgets and independent hidden tests. Record missing work, attempted repairs, checks, cost and elapsed time alongside final success.

[Back to the guide](README.md)
