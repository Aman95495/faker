# 07 · Rollout and evaluation

The question is whether coordination improves the change a maintainer receives. Keep the case, base commit, acceptance checks and resource limits fixed while comparing approaches.

## Implementation and evaluation checklist

| Phase | Deliverable | Evidence required before moving on |
| --- | --- | --- |
| 1. Selection | Mode parsing in the launcher and workflow, plus `goose/swarm.yml`. | Old commands, file input and old checkpoints still select single mode. Invalid combinations stop before dispatch. |
| 2. Roles | Role instructions in `prompts/multiAgent/` and coordinator in `runner/swarm.py`. | Each role returns a validated finding. Ambiguity stops editing. |
| 3. Memory and scheduling | The Team class keeps scoped messages and schedules serial sessions with a deadline. | Reject stale messages and unauthorized assignments. Simulate provider waits, timeouts and budget exhaustion. |
| 4. Editing | Team.integrated() combines isolated changes against one base. | Conflicting paths fail safely. Enforce the combined six-file budget. Validate deterministic integration order. |
| 5. Verification | Route independent review and test failures back to owners. Reuse the trusted publisher. | Cover passing, failing, unsafe, empty and moved-base cases. A publication retry creates no duplicate draft. |
| 6. Dashboard | Shared stage timeline with team handoffs. Separate role lanes remain future work. | Inspect a real run while active. Verify keyboard access, narrow screens, stopped states and reconnect behavior. |
| 7. Hosted trial | Use public source and synthetic feedback in the private test repository. | Compare the failing base case with the corrected candidate, inspect the actual draft and record human feedback. |
| 8. Comparison | Repeat the same task set with both modes and eligible models. | Publish measured results in this folder, including incomplete runs and limitations. |

The two modes share the workflow, test isolation and publisher. These checks are evaluation goals. The hosted exercises used different tasks, so they do not measure whether a swarm beats one agent. Organization-specific policies and team permissions still require a trial in an approved organization repository.

## What the private trial exposed

The single-agent round updated documentation and answered three explicitly worded comments. The swarm combined documentation and a test into one draft. That first test proved repeatability but missed isolation, despite green tests. An unlabeled review identified the gap. Both full suites passed on the proposed repair, but a style check failed and the wrong owner received the repair. The publisher withheld the change. The next round changed the same branch, but its explanation overstated what the test proved. A reviewer then supplied a short example. Goose applied the three-instance comparison, ran the focused checks and both full suites, replied in-thread and left the thread unresolved. This verifies the manual feedback loop. It also shows why human review is necessary. See [history](08-history.md) for the routing, review and reporting fixes.

## A fair experiment

Choose an open or reproducible Faker behavior issue. Confirm it exists on the chosen commit, record a minimal example and agree on expected output before any model sees the task. Keep an independent check outside the model’s editing scope. Add a documentation task that checks placement and a multi-file task that exercises integration.

| Trial | Workflow | Model |
| --- | --- | --- |
| A | Single | Current Gemini configuration |
| B | Swarm | Same Gemini configuration |
| C | Single | A stronger model available under the approved budget |
| D | Swarm | Same stronger model as C |

Compare A with B and C with D for coordination. Compare A with C and B with D for model choice. Hold the harness constant when feasible. Record any harness change as a second variable. If a stronger model needs paid access, leave those trials pending until approved. Verify the actual tested SHA for every run. Repeat a case if the default branch changed between trials.

## Score each result

Record the task, runner revision, tested SHA, model, harness, workflow, run and draft links. Use the same human review criteria across trials. Keep failed runs in the results.

| Measure | How to verify |
| --- | --- |
| Correctness | Reproduce on the base and apply independent acceptance checks to the draft. |
| Regression coverage | Run the proposed test against both versions. Check neighboring behavior and inspect any weakened assertions. |
| Review quality | Record missing requirements, unrelated edits, placement errors and changes a maintainer would request. |
| Reliability | Count eligible drafts, no-draft outcomes, repairs, provider failures and timeouts separately. |
| Resources | Record elapsed time, tool calls, model requests, reported tokens and known cost. Mark missing measurements as unknown. |

A passing suite with an incorrect example fails the task-quality assessment. A provider outage is an operational failure with no evidence about the proposed solution’s correctness. Repeat across several tasks before making swarm the default.

[Guide](README.md) · [Next — Change history](08-history.md)
