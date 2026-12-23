# 10 · Workflow redesign and evaluation checklist

The objective is to measure whether orchestration improves a free Gemini model on substantial maintenance tasks. Freeze the baseline at `a75f715d42673a24b26e0ee12a3a820ba7955d4e`. Never use a newer runner in a baseline trial.

## Evaluation
- [x] Preserve the old runner by immutable commit.
- [x] Select historical bugs with 100–300 changed source lines and similarly substantial features or extensions. Record production, test and other churn separately. Do not reward verbose patches.
- [x] Pin pre-fix revisions and reproduce each failure. Verify hidden checks pass on the human solution. Exclude future history, solution discussions, human patches and held-out tests from the agent workspace.
- [x] Run baseline and revised single and swarm workflows on identical inputs. Record results, failures, test quality, scope, interventions, duration, attempts, calls and available usage data. Preserve unseen cases.
- [x] Obtain separate permission to compare Vertex Gemini 3.8 Flash on the single-agent wrapping task. No billing settings changed.
- [ ] Establish repeatability across multiple issues before drawing a model ranking.

## Implementation
- [x] Stage-specific inputs and validated outputs, evidence, requirement tracking and checkpoint compatibility.
- [x] Separate singleAgent, multiAgent and reviewAddressAgent prompts and contracts.
- [x] Dedicated review workflow with grouped feedback, explanation, verification, bounded editing, clarification, disagreement, evidence-backed replies and outstanding work tracking.
- [x] Manager-selected specialists with isolated assignments, read/write/test policy, private worker contexts, manager memory and bounded calls. Keep independent review and tests mandatory.
- [x] Human-readable event timeline, comments, instructions, decisions, file and line changes, test results, dynamic specialist assignments and optional raw data.
- [x] Verify permissions, failure handling, setup, package checks, documentation, browser interactions and CI. Commit tested phases locally before publishing.

## Running record
A green test suite does not prove issue resolution. Report blocked and failed runs, including missing telemetry, separately from successful trials.

### Click controls

Local Python 3.15, pytest 9.0.2. Use the first parent for each input and the human revision's test module only in the separate evaluator. Count source additions and deletions under src/click. The Windows-only case skips on macOS.

| Task | Parent | Human revision | Source | Before → after |
|---|---|---|---|---|
| ANSI wrap bug | d959898 | [7c99ebe](https://github.com/pallets/click/pull/3420) | +145 −2 | 4 failed, 23 passed → 27 passed |
| CLI capture feature | ba745ac | [d959898](https://github.com/pallets/click/pull/3391) | +103 −36 | 12 failed, 29 passed → 41 passed, one skip on both |

Exclude evaluation notes from runner snapshots. Separate regression checks from held-out checks. Historical public examples may be in a provider's training data.

### First observations

All four baseline trials stopped before editing. Both feature runs failed during context, and both bug runs during interpretation. The first revised bug trials stopped at brainstorming and manager assignment. The old citation error conflates invalid paths, duplicates, count and type. Do not infer the exact cause from that message. Revised packets enumerate file IDs and expand them only against the current evidence before applying the existing path and scope checks. The frozen runner remains available for comparisons.

### Intermediate evaluation

| Runner | Case | Single | Swarm |
|---|---|---|---|
| Frozen baseline | Wrap | Interpretation citation stop | Interpretation citation stop |
| Frozen baseline | Capture | Context citation stop | Context citation stop |
| Initial redesign | Wrap | Brainstorm citation stop | Manager citation stop |
| File IDs | Wrap | Stopped at requirement coverage | Manager target rejected |

The response-template follow-up resumed the single-agent run at plan review. It passed that gate, wrote source and tests, and entered repair. Score this separately from a fresh end-to-end pass. Track provider retries separately from edit attempts. Hosted controls must establish the project suite is green in the actual test container before attributing all failures to a candidate.

The local full-suite controls passed 1,586, 1,597 and 1,601 tests at ba745ac, d959898 and 7c99ebe respectively, with one expected failure each. Click excludes stress tests by default.

The resumed wrapping attempt reached three candidates. The first failed five existing formatting tests. Later candidates passed the focused module, but the independent reviewer found the new length helper was disconnected from wrapping behavior. All three reviews asked for revisions, so no draft was created. Rejected candidates were not available for held-out evaluation. Six provider backoffs were observed. The full-suite environment also failed on both clean snapshots with the first failure in the less pager case. Treat that test result as confounded.

### Measured runs

The same task text was used in both modes. The feature's human diff changed 139 production lines, 234 test lines and 116 other lines. The bug changed 147 production lines, 66 test lines and three other lines. All counts are additions plus deletions. No paid provider or stronger model was selected. The benchmark checkout used public source snapshots and the original license. It did not include the upstream repository's workflow directory. Only the test runner had access to the human regression module during independent grading.

| Case | Runner | Mode | Elapsed | Result |
|---|---|---|---|---|
| Wrap | a75f715d | Single / swarm | 123 / 112 s | Both blocked before editing |
| Capture | a75f715d | Single / swarm | 30 / 39 s | Both blocked before editing |
| Wrap | 82a028d3 | Single / swarm | 118 / 77 s | Citation errors |
| Wrap | 3a8dd52d | Single / swarm | 411 / 84 s | Review template / routing errors |
| Wrap | 234ccc82 | Resumed single | 1,906 s | Three rejected candidates, 13 recorded harness invocations, 200 tool requests |
| Wrap | 4bae2b24 | Swarm | 542 s | Nine invocations, 30 tool requests. New regression test failed. Repair cited an unknown file. |
| Capture | 4bae2b24 | Swarm | 1,993 s | Three candidates. 17 recorded invocations, 58 tool requests. Draft marked tests failing. |
| Capture | 4bae2b24 | Single | 1,566 s | 21 invocations and 54 tool requests. Final review blocked by provider limits. No draft. |

After installing the missing pager in benchmark setup, the unchanged hosted snapshots passed 1,598 and 1,587 tests respectively. The earlier single-agent wrap run predates this correction. Timing includes scheduling and provider backoffs. A timed-out call may lack metrics. Tool requests and harness invocations are not provider token counts. No reliable token total is available.

**Feature grading.** The swarm changed 76 source lines and 94 test lines. The final reviewer accepted the change, but the original three-value isolation interface was broken. Its capture argument went on methods instead of the constructor expected by upstream. On the same held-out module, the original failed 12 tests, the candidate failed 14 and the human solution failed none. The task named the class and option but did not spell out constructor syntax. A subsequent explicit API example would be a separate assisted trial.

**Retrieval improvement after the trial.** The wrap manager lacked a sibling file containing a reusable helper. Re-rank within the configured search hits using a focused test's corresponding module and its sibling references. Reproduction against the initial snapshot now includes the helper definition within the original 16-file budget. This is a local retrieval check, not proof of a successful hosted fix.

### Outcome and limits

No verified solution on either issue. Both revised feature runs used the identical snapshot and environment. The single-agent feature candidate failed 1,097 tests in both completed checks. Provider diagnostics repeatedly showed HTTP 429. One also reported 503. The precise quota window is unknown. The existing candidate survived provider failures and a later reviewer unexpectedly approved it. The new local guard rejects repeated previously rejected files and propagates provider failure when no fresh work exists. This safeguard and the retrieval improvement were tested locally after the hosted trials. No additional provider calls were made to test those changes.

The private feature draft remains for inspection. No change was merged. This small comparison does not isolate the effect of model quality, and the bug trials had different environments. Keep further historical issues unseen. Repeat with a fixed runner and clean controls before generalizing. At the end of this baseline the stronger model was unmeasured. Organization policy and live review replies on the redesigned workflow still need independent verification.

### Frozen task inputs

**Wrap**

Fix ANSI-styled Click help wrapping. At the same terminal width, styled text should wrap like its unstyled equivalent, including indentation, long words, hyphens, and colored usage prefixes. Preserve styling and existing plain text behavior. Add focused regression tests.

**Capture**

Extend click.testing.CliRunner with capture='sys' (default) or 'fd'. Default stream capture should not expose system output file descriptors. In fd mode on POSIX, capture both Python output and direct writes including stale output streams and logging handlers, preserving separate stdout and stderr and normal Result.output behavior. Support nested invocations, restore streams and descriptors after invocation even on failure, and work alongside pytest capture. Raise ValueError for invalid modes or fd on Windows. Keep stdin behavior and update affected tests, adding regression coverage.
