# Goose reliability validation · 23 December 2026

**All three controllers ran with real Vertex Express Gemini 3.8 Flash.** The single-agent workflow delivered a draft, the autonomous manager implemented directly and the review workflow updated that same draft with a verified commit and reply. No merge or approval took place. The normal runs used the private branch routing described in the release record. The evidence supports a supervised trial. Live specialist delegation and positive hosted checkpoint restoration remain unproven.

The clearest example of why the distinction matters is [draft 12](https://github.com/Aman95495/goose-benchmarks/pull/12). Its initial delivery was real, but a hidden check failed. Goose initially declined a valid review. After the reviewer specified the missing boundary, Goose updated the same PR, replied and passed both independent suites. A formatting difference remains. Human assistance matters to this result.

## Evidence

1. [Release, historical controls and benchmark setup](01-release-and-controls.md)
2. [First-pass execution and engineering results](02-first-pass.md)
3. [Patch history and follow-up runs](03-corrections.md)
4. [Per-experiment ledger, exact run links, tested revisions and digests](04-ledger.md)
5. [Evidence locations, regression commands and recovery limits](05-evidence-and-recovery.md)

## Separate scorecards

Execution measures whether the controller performed the intended actions. Operations measures observable, correctly bounded execution and expected delivery. An isolated run cannot earn live delivery credit. Engineering measures the actual result, including independent grading. An intentional refusal can be operationally correct. A workflow failure cannot earn a code acceptance pass. The auth row tests only the provider. No averaging across columns.

| Experiment | Route | Execution | Operations | Engineering |
|---|---|---|---|---|
| auth | Isolated probe | Passed | Passed | Not tested |
| small-single | Normal | Passed | Passed | Failed |
| bug-single | Isolated | Partially passed | Partially passed | Blocked |
| feature-single | Isolated | Passed | Partially passed | Failed |
| small-swarm | Normal | Failed | Passed | Blocked |
| bug-swarm | Isolated | Partially passed | Partially passed | Failed |
| feature-swarm | Isolated | Passed | Partially passed | Failed |
| review-conflict | Isolated | Partially passed | Partially passed | Partially passed |
| review-edit | Isolated | Partially passed | Partially passed | Blocked |
| review-live | Normal | Failed | Partially passed | Blocked |
| review-live2 | Normal | Passed | Passed | Failed |
| review-live3 | Normal | Passed | Passed | Partially passed |
| small-swarm2 | Isolated | Passed | Partially passed | Failed |
| small-single2 | Isolated | Passed | Partially passed | Failed |

## Decision

**Operational verdict.** Dispatch, live progress, budget refusal, direct manager work, verification, draft publication, review refresh, verified commit and reply all have hosted evidence. The five normal terminal outcomes matched dashboard and receipts. A single-agent in-run repair passed verification on the feature. An isolated clarification correctly preserved the question. No live specialist assignment, successful hosted checkpoint restart or partial-write fault was observed. No live proof of those paths should be inferred from local tests.

**Quality verdict.** None of the six original autonomous task runs established full engineering acceptance. Both workflows missed stream separation and caller-visible typing. The flag ticket conflicts with an immutable test. The reviewed spacing change passed the behavioural controls after human intervention. A model change was not tested. These examples cannot isolate model capability, prompt effects or task complexity.

**Spending.** Across one probe and thirteen workflow runs, 73 sessions produced 807 reconciled observations and 17,516,951 tokens including repeated and cached context. Estimated usage was USD 5.777494425. After per-request upward rounding USD 4.222149 remained against USD 10. The sum of hosted run durations was 9028 seconds. The campaign ran from 03:52:17 to 06:40:38 UTC including gaps. No unresolved usage or threshold overshoot was observed. No additional paid trials were launched after the comparison.

**Next actions.** Decide how to handle the explicitly conflicting environment flag contract before further retries. Keep independent tests outside the workspace. Treat type inference and split outputs as distinct acceptance boundaries. Validate one genuine delegation and one eligible restore before relying on those operations. Require human review of proposed solutions and replies. Repeating a task with unchanged evidence or increasing the budget alone would not settle these gaps.

Both development and private validation branches were pushed without merging. The benchmark main history remained at 31cb370f. The implementation at 1b93220f is the runtime pinned by the last benchmark update. Development commit c738521700328ae95144998c3789c41d3e9caca5 only formats the changed Python lines. AST comparison passed for all three files, and the full 164-test suite passed again. The report commit adds documentation only.
