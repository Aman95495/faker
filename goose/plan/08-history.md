# 08 · Project change history

Use this record when the workflow, prompts, configuration, tests or dashboard change. The [project timeline](01-project.md) covers the original proof of concept.

## December 22, 2026 · Controller and verification changes

[Delivery record](13-delivery.md) covers local implementation, operator grants, the preserved-test experiment and rollout restrictions. No remote deployment.

## December 22, 2026 · Review and repair evidence

A bug patch passed configured tests but failed an independent case. A separate feature patch failed the full suite. Both repairs left it unchanged. The [follow-up](12-harness-review.md) distinguishes reviewer predictions from observed checks and preserves more useful error context inside the existing payload limit.

## December 22, 2026 · Single-agent reasoning effort

The [workflow review](12-harness-review.md) records a controlled trial of low reasoning effort in Vertex Gemini 3.8 Flash single-agent editing and repair. Workspace tests check that only the requested stages change and tool access stays intact.

## December 21, 2026 · Editing response budget

A separate feature trial reached the output token limit in all three editing sessions. The [local correction](12-harness-review.md) passed 109 tests and dashboard checks. Its effect on model behavior remains unmeasured.

## December 21, 2026 · Brainstorming validation

A hosted trial stopped on brainstorming format twice. The local [validation change](12-harness-review.md) passed 108 tests on both supported trial interpreters and a portable checkout.

## December 21, 2026 · Evidence for smaller patches

The [workflow review](12-harness-review.md) records a startup regression after an unnecessary edit. Shorter prompts allow one sound recommendation and flexible investigation. New behavior tasks can leave an unnecessary implementation file unchanged under additional review and testing. PR request coverage stays strict. Local checks passed. The revised behavior has no hosted comparison yet.

## December 2026 · Documentation baseline

- **Available** — [PR #11](https://github.com/Aman95495/faker/pull/11) merged at `6da9cec9`. It includes the reorganized runner, session tools, file input, checkpoint resume, provider adapters and metro dashboard. Both Goose checks passed. The Ubuntu Python 3.14 setup hit HTTP 403 from a package server and five sibling jobs were canceled.
- **Local follow-up** — `0d66007f` aligned descriptions, prompt guidance, retry counts and resume wording with the implementation. All 39 local Python tests and the dashboard checks passed.
- **Guide added** — Numbered chapters, standalone diagrams and a file map document the current design. The earlier locale draft predates the current editor. A fresh hosted trial is needed to assess the reorganized version.
- **Proposed** — [Coordinated swarm](06-swarm.md) and [comparison trials](07-evaluation.md). No swarm result has been measured.

- **Proposed** — [Review follow-up](09-pr-feedback.md) would update the same PR branch and automatically reply in each relevant review thread. Review rounds repeat at the developer’s direction. Humans retain control of resolution, approval and merge.

## Review phase 1 · Feedback collection

Read all three sources, skip answered versions and detect new human replies. Local fixtures cover pagination, filtering, edited feedback and receipts.

## Review phase 2 · Protected publication

The publisher rechecks branch, target and feedback before appending a commit, then reconciles replies. Local tests simulate a lost commit response, unexpected tree, changed head, duplicate reply and disallowed PRs. The read-only GitHub thread query succeeded on PR #12.

## Review phase 3 · Candidate handling

A local work module triages questions, uses the existing pipeline for actionable feedback, and checks the diff against individual requests. Simulated tests cover mixed feedback, empty rounds and failed tests. Publication remains separate.

## Swarm phase 1 · File ownership

Independent temporary checkouts share validated peer changes. The editor tools and integrator both enforce ownership. Local tests cover conflicting assignments, the combined six-file limit and removal of peer scratch files.

## Swarm phase 2 · Coordination

The configured planning roles exchange bounded messages. The coordinator selects tester, implementer or both. A local simulated run exercised both writers, then routed a failing check to one owner and verified the combined candidate. Model sessions run sequentially under shared pacing.

## Swarm phase 3 · Dispatch

Added explicit modes with single as the default and checkpoint inheritance. Fixture tests exercised Bash dispatch with files, spaces, shell metacharacters and contradictory flags.

## Swarm phase 4 · Dashboard

The metro map now includes an expandable six-role roster and message timeline when swarm events arrive. JavaScript tests cover message parsing and incomplete payloads. Browser and hosted verification are pending.

## Review phase 4 · Dispatch

Both modes accept --pr with optional guidance. The work job pins the PR head, uses trusted setup code and passes a hashed result to the separate publisher. Dashboard links identify existing PRs. Local tests covered CLI options, conflicting resume inputs and acknowledgment filtering.

## Private repository controls

Both modes require a private opt-in, an exact agent identity, dispatch from the default branch and a separate private model secret. Local tests reject unapproved agents and feature-branch dispatch in private repositories. No private content was submitted.

## Integration review

Local validation covered 56 Python tests, dashboard logic, both installed workflow copies, configuration, shell syntax and documentation links. The private demo target uses synthetic feedback and public Faker code only. Organization policy and access inheritance require a separate deployment check.

## Updating the guide

1. Update the chapter describing the behavior. Keep runnable examples in [usage](02-usage.md) and unimplemented commands in the proposal.
2. Update [the file map](05-files.md) for every new, renamed or removed Goose file. Edit the relevant SVG when the flow changes. Keep illustrations next to their chapters so relative links survive copying the folder.
3. Record the change below. Distinguish checks performed locally from hosted evidence. Include a failed or skipped check if it affects confidence. Keep secrets, private task text and local dashboard access URLs outside the record.
4. Preview the Markdown and verify links, then include these updates with the implementation. Keep the quick reference aligned when a command changes.

### Entry template

```markdown
## YYYY-MM-DD · Short change title

- Status and revision — proposed, implemented locally, under review or merged. Link the commit or PR.
- User impact — what changed and how to use it.
- Internals — decisions, affected files and diagrams.
- Verification — checks, observed results and links to any hosted run or draft.
- Open work — known gaps and the next decision, if any.
```

[Back to the guide](README.md)

## Packaging follow-up

A hosted manifest check listed the five nested Markdown prompts as missing from Faker’s source distribution. Two targeted exclusions in tox.ini cover only the review and swarm prompt folders. Local check-manifest 0.51 passed.

## Restrict planning citations

A hosted documentation task stopped when the verification stage cited an absent test path. Name checks in points and cite only supplied files. Empty citations are allowed. The original validation remains enforced.

## Interpret indirect review feedback

Distinguish explanation, indirect changes, suggested approaches, verification and ambiguous requests. Test the hosted review path with unlabeled comments and no extra launcher guidance.

## Verify the same-branch review path

In the private Faker exercise, the single-agent reviewer updated an existing draft after project checks and posted one inline reply and two linked replies. Those comments included explicit instructions. The publication label now covers updates and replies as well as new drafts.

## Validate specialist assignments independently

A hosted coordinator twice missed the exact first-point format. The coordinator now supplies a separate target field for tester, implementer or both. Invalid assignments cannot start an editing session.

## Scope specialist completion to owned files

The hosted tester passed its targeted check but kept trying to edit documentation. Ownership enforcement rejected those writes. Each session now receives its own assignment ahead of the shared goal and an explicit stop instruction on peer-owned paths.

## Link replies to their source

Inline replies use discussion_r followed by the comment number. General comments and review summaries use issuecomment- and pullrequestreview- anchors, matching the URLs returned by GitHub.

## Review the behavior a test proves

A private swarm draft passed the suite yet tested repeatability instead of independence. The tester and reviewer now check the assertions against a plausible broken implementation. Passing checks alone cannot establish that the intended behavior is covered.

## Route repairs by changed file ownership

When a failed check names an edited file with line and column, include its owner. A single changed test with a lint error goes directly to the tester even when the coordinator chose implementation. Diagnostics never expand the editable scope.

## Check style before the tester hands off

Targeted pytest runs missed whitespace errors. The tester should run the configured focused checks without file arguments after its final edit. The independent verification step still enforces all checks.

## Report failed review checks after replies

A review round that exhausts checks sends its failure replies without updating the branch. It now surfaces the tests_failing job output so the existing final workflow step reports failure even when reply delivery succeeds.

## Verify multiple private review rounds

The same swarm draft received a follow-up commit and a later code suggestion. The final change advanced one instance and compared an independent second instance with an untouched reference. All three focused checks passed, the main suite passed 2,511 tests with 10 skips, and the override suite passed 8. The review thread stayed unresolved. Rechecking feedback returned no pending items. The deployment was personal and private with public Faker code and synthetic reviews.

## Separate execution, swarm and PR review views

Replaced the metro map with a chronological stage view, six-role swarm canvas and review inspector. Added locally served mascot artwork, hover and click reactions, keyboard controls and reduced motion. The viewer waits for progress batches before reporting completion and reads verified review patches locally. Setup checks role assignments and required prompts. Browser checks used recorded run events and simulated states, including missing data and early failure.

## Give the mascots independent 3D movement

The local WebGL renderer builds the Goose characters from parametric surfaces. Head, beak, eyes, wings and props move separately, with a smile on selection. No external 3D library, hosted assets or credentials are required. The viewer retains the lightweight image fallback and motion controls.

## December 2026 · Workflow redesign

- Preserved the pre-change baseline and separated the three prompt families. Added ordered planning contracts, acceptance IDs and checkpoint version 2.
- Replaced general planning for PR comments with intent triage, grouped edits, evidence-based answers and pending receipts.
- Replaced fixed swarm planning with manager-selected investigations. Removed peer workspace synchronization and interactive specialist test execution. Independent integration checks remain mandatory.
- Added structured activity, readable prior handoffs and locally fetched publication previews. Checked recorded review events and synthetic single and swarm runs in Chrome at 1440 and 390 pixels.
- Track the controlled trials in [the delivery checklist](10-delivery.md).

### Response templates

The short-ID bug run passed six planning stages but failed the final coverage contract. The manager trial also stopped on a missing or invalid target. Each built-in planning stage now supplies a concrete response template. Review templates enumerate exactly the required IDs. Manager choices always come from the allowed roles for that turn. The validator still checks each returned decision.

### Exhausted attempts

A hosted run returned a successful process status after the reviewer rejected all three candidates. The runner now exits unsuccessfully on exhaustion. Older events with that outcome show “No accepted change” in the updated dashboard. Explicit unsafe session responses stop before review.

### Context after real-task evaluation

A worker duplicated an existing helper while its manager lacked the relevant sibling module. The runner now ranks focused counterparts and their referenced siblings within existing approved search hits. No role gets broader permissions. See [trial measurements](10-delivery.md) for the evidence and environment correction.

### Readable tool refusals

The feature trial exposed indistinguishable replacement and permission errors. Added fixed safe reason labels for future activity events. Existing event history cannot recover missing reasons.

### Repair consistency

A repeated review of an unsuccessful feature candidate produced a different verdict. The runner now remembers rejected file sets for this run and compares actual content before spending a second review on one. Provider failure without fresh files propagates as a provider error. Tests cover both outcomes.

## 21 December 2026 · Vertex Express

Added an optional private [Vertex provider](02-usage.md#vertex-ai-express-mode). Tested the pinned Goose 1.62 CLI with a simulated stream. Live model access requires verification with the approved key. The private benchmark selects from two configured profiles through one Actions variable.

## 21 December 2026 · Structured handoffs and workflow audit

- Reproduced the context failure using the original Click evidence. Vertex stopped at the old output cap after 957 thinking tokens and 39 answer tokens. The corrected call returned 151 answer tokens and passed validation.
- Added a read-only Vertex response schema, bounded finish metadata and JSON error positions. Editing retains workspace tools. Duplicate keys and malformed stop verdicts fail closed.
- Resume checks the originating workflow and replans on a changed or unknown base. An acknowledgement no longer hides an earlier pending request. The viewer verifies the draft before linking it.
- The launcher excludes local `goose/result/` reports from the clean-runner check. Keep private reports out of shared commits.
- Excluded four automation packages in Faker’s `setup.py`. Rebuilt both distributions and verified every Faker package file against the pre-change builds. The manifest check alone passed even when Goose was present.
- Declared the relay outputs, made workspace test permissions independent of the host and added checks for prompt and action contracts.
- The hosted retry completed planning but changed only tests. Both repairs repeated the rejected files. The runner correctly prevented publication. Local follow-up shows the remaining test budget, directs repairs to apply a correction, and records safe Vertex finish codes for workspace sessions. Live effectiveness remains unverified.

## 21 December 2026 · Executable plans across workflows

- [Execution contracts and research](11-execution-contracts.md) explain the three routes. All 26 stage prompts were reviewed and updated. Citation numbers are converted to repository paths before handoffs.
- Separated required changes from evidence. Missing files return to repair. The manager must cover pending work with scoped assignments. The dashboard presents file actions and checks. Editing or diff-review clarification triggers fresh planning on resume.
- PR rounds retain separate excerpts, map every actionable conversation to work and recheck answers affected by another change. Candidate-dependent replies are held together until confirmed.
- Local verification passed 100 tests on Python 3.12 and 3.15 and again in a separate installation. The dashboard suite, structural file checks and workflow lint passed. Eight scripted bug and feature scenarios used real Git snapshots and workspace writes. Live Gemini, container checks and publication were not rerun for this change.

## 21 December 2026 · Usage across task views

- Added a prominent [usage bar](04-operations.md#read-the-usage-bar) for elapsed time, tokens, estimated cost, requests or sessions, retries, repairs and edits. The detail panel separates stage totals from individual agent steps.
- Vertex accounting uses the last available usage record from each stream. Other harnesses use reported session totals when available. The viewer labels unknown or partial costs. No model requests are made to measure usage.
- Verified all three layouts in headless Chrome, verified real Vertex usage while a private single-agent trial was running, and tested rate boundaries, partial reports, duplicate uploads and attempt resets. All 105 tests passed on Python 3.12 and 3.15 and in an independent installation. Swarm and PR usage displays used fixtures.

## 22 December 2026 · Single-agent evaluation

- [Round 7](12-harness-review.md#single-agent-evaluation-round-7) simplifies six prompts and directs the editor to use repository checks. The benchmark adds type and lint checks independently of the portable runner.

- [Round 8](12-harness-review.md#single-agent-evaluation-round-8) removes the earlier plan verdict from single-agent change review. Approval IDs, write limits and omission checks remain enforced.
- [Round 9](12-harness-review.md#single-agent-evaluation-round-9) tests compatibility and reproduction guidance in the single-agent prompts.
