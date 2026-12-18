# 07 · Proposed rollout and evaluation

The question is whether coordination improves the change a maintainer receives. Keep the case, base commit, acceptance checks and resource limits fixed while comparing approaches.

## Implementation order

| Phase | Deliverable | Evidence required before moving on |
| --- | --- | --- |
| 1. Selection | Add mode parsing to the launcher and workflow, plus a proposed `goose/swarm.yml`. | Old commands, file input and old checkpoints still select single mode. Invalid combinations stop before dispatch. |
| 2. Roles | Add role instructions under `prompts/swarm/` and a coordinator in `runner/swarm/orchestrator.py`. | Each role returns a validated finding. Ambiguity stops editing. |
| 3. Memory and scheduling | Proposed `memory.py` and `scheduler.py` store scoped messages, dependencies, budgets and timing. | Reject stale messages and unauthorized assignments. Simulate provider waits, timeouts and budget exhaustion. |
| 4. Editing | Proposed `integration.py` combines isolated changes against one base. | Conflicting paths fail safely. Enforce the combined six-file budget. Validate deterministic integration order. |
| 5. Verification | Route independent review and test failures back to owners. Reuse the trusted publisher. | Cover passing, failing, unsafe, empty and moved-base cases. A publication retry creates no duplicate draft. |
| 6. Dashboard | Extend the viewer with role lanes and a sanitized activity feed. | Inspect a real run while active. Verify keyboard access, narrow screens, stopped states and reconnect behavior. |
| 7. Hosted trial | Run one reproducible benign issue in the personal fork. | Compare the failing base case with the corrected candidate, inspect the actual draft and record human feedback. |
| 8. Comparison | Repeat the same task set with both modes and eligible models. | Publish measured results in this folder, including incomplete runs and limitations. |

These paths are design suggestions. Keep the common workflow, test isolation and publisher shared. No proposed module is required to use the current runner.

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
