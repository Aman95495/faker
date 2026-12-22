# 12 · When the workflow gets in the way

A Click wrapping trial produced a useful two-file change. The runner skipped review because a third planned file was untouched. The next edit moved an import and broke an unrelated startup test. Restoring only that file locally preserved all four upstream regression cases and took the configured suite from one failure to zero. This isolates the regression. We cannot infer the model's intention.

## What stays under human and runner control

The user sets the goal, constraints and explicit deliverables. The runner limits permissions, file ownership, attempts, secrets and publication. The agent chooses how to investigate, implement and verify. A single reasoned approach is enough when there is no credible alternative. An editor can disagree with a finding using concrete evidence.

## When a smaller change can pass

For a single or swarm bug or feature task, a plan still bounds writes. If a planned non-test file is unchanged, the runner can consider a smaller patch under these conditions.

1. The change includes both test and non-test work. Every planned test file is covered. The project has a trusted targeted test command.
2. The independent reviewer explains each omission in plan order and checks all user requirements. An explicitly requested edit cannot be waived by policy. This judgment depends on the reviewer.
3. The runner applies identical changed tests to isolated snapshots of the original implementation and candidate. The configured command must exit 1 on the former and 0 on the latter. Other exits give no credit. Configure this only with a command whose exit 1 means a failed test.
4. All focused and full checks pass. A smaller patch cannot become a failing-tests draft. PR feedback rounds and maintenance keep exact file coverage.

The comparison is evidence, with limits. A flaky test or an unrelated failure can also produce exit 1. A passing suite can miss requirements. Inspect the failure and use independent behavior tests for evaluation. The test path patterns must reflect the repository.

## What influenced the change

- [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/) suggests measuring where orchestration suppresses useful judgment. The Click comparison is local evidence. Claude results alone cannot predict Gemini performance.
- [Matt Pocock’s debugging](https://github.com/mattpocock/skills/blob/main/docs/engineering/diagnosing-bugs.md) and [TDD notes](https://github.com/mattpocock/skills/blob/main/docs/engineering/tdd.md) favor quick feedback on observable behavior. Reuse a reliable failure instead of prescribing every tool call.
- [Lauren Tan’s verification example](https://github.com/poteto/verification-skill-example) illustrates checking what the user sees. Here that meant testing visible wrapping and style retention separately from import behavior.
- [OpenAI skill evaluation](https://developers.openai.com/blog/eval-skills) and [Evaluating AGENTS.md](https://arxiv.org/abs/2602.11988) motivate negative controls and measuring the cost of extra instructions. No third-party skill was installed.

## How to tell whether this helps

Compare matched trials using the same issue text, pre-fix source, model, budget and hidden tests. Record issue resolution, compatibility, unnecessary edits, full-suite failures, cost, elapsed time and repairs. Separate prompt changes from runner changes in follow-up comparisons. Include a feature and an incomplete patch that should be rejected. Measure swarm and review separately. The current scripted tests establish routing and safeguards. A hosted comparison of model quality remains outstanding.

## Brainstorming follow-up

The first repeat stopped before editing. The model calls completed, but the validator required either one point or a rigid three-point comparison with a letter prefix. A recommendation split into a proposal and a reason failed in a local reproduction. We cannot determine the precise rejected form from the redacted logs.

Brainstorming now uses the shared one-to-four point limit and citation checks. No downstream code branches on a leading letter. The planning reviewer still evaluates whether the recommendation fits the task. The stricter work, permission and acceptance checks remain in place.

## Editing follow-up

On the same runner revision, the feature trial passed planning. All three attempts then ended with Vertex MAX_TOKENS. In each last response about 3,930 tokens went to reasoning and 160–164 to the candidate. No write tool was called. The logs do not reveal what would have been generated with more room.

The local adapter requests up to 8,192 output tokens for Gemini 3.8 Flash workspace calls only, within the [published model limit](https://docs.cloud.google.com/gemini/platform/models/gemini/3-8-flash). It keeps planning at 4,096. A malformed summary after a confirmed cutoff gives the next repair a safe reason. A later stop or absent finish code clears the earlier reason. No attempt or permission was added. Test this against both tasks before deciding whether the potential extra cost is justified.

## Single-agent experiment

With the 8,192-token budget, the feature trial still hit two output limits. The last attempt wrote source but missed tests and documentation. The bug trial produced a draft with a missed compatibility regression. Raising the cap alone did not establish reliability.

Test LOW reasoning effort in the single-agent Vertex Gemini 3.8 Flash editor and repair sessions. Hold planning, prompts, allowed tools, task text, project snapshots, output limits and repair count constant. Compare first write, repeated reads, tests after writes, acceptance results, regressions, time and metered cost. Treat missing data as unknown. A lower bill without correct behavior does not count as success.

## Evidence from the lower-effort trial

Both tasks reached a first write earlier and used less measured model spend than the previous trial. The bug draft regressed on a withheld behavior and incorrectly called a missing method. The feature reached integration checks, failed four cases and remained unchanged through both repairs. Neither result supports moving to swarm or PR automation yet. The measurements are one pair, so the setting's independent effect remains uncertain.

The editor did not receive the earliest traceback details. The runner now keeps an excerpt near the first available error and the final summary. The original 18,000-character redacted window and the 2,200-character handoff cap remain. Single-agent repair prompts distinguish a passing subset from a failed suite. Review prompts ask for a concrete counterexample and distinguish predictions from results.

The test project's existing type checker caught the missing method during offline replay. Include repository-native static checks in the trusted project configuration when they pass on the baseline. Keep the independent evaluation cases outside the model's checkout. Avoid hardcoding a specific repository's toolchain into the portable runner.

## Single-agent evaluation round 7

The [Claude skill guidance](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices) recommends concise context and matching the level of instruction to the task. The [skill creator](https://github.com/anthropics/skills/blob/main/skills/skill-creator/SKILL.md) suggests comparison against a baseline. Here the baseline is the previous workflow, so the comparison cannot establish superiority over an unassisted model. [Research on repository instructions](https://arxiv.org/abs/2602.11988) motivates testing whether repeated instructions actually help.

- Keep output structure in the runner. Remove duplicate formatting examples and blanket bans on abstractions. Leave implementation choices open inside approved files.
- Ground helper assumptions in source. Ask for a distinguishing test and an unaffected case. Explicitly explain how the editor can run configured checks. [Stripe's engineering write-up](https://stripe.dev/blog/minions-stripes-one-shot-end-to-end-coding-agents-part-2) illustrates combining deterministic validation with model work.
- Use the same two tasks and baseline snapshots. Include baseline-clean static checks in the benchmark project. This compares the combined workflow, without attributing outcomes to individual changes.
- Judge drafts on held-out behavior, compatibility and code inspection independently of project CI. A missing draft is a workflow failure with unknown held-out scores. Repeat only to investigate a specific failure or validate a successful result.

## Single-agent evaluation round 8

Round 7's feature met the independent Linux behavior probes after repair. Its bug candidate passed project checks but lost an inherited option and mishandled a boundary. Review endorsed the planner's compatibility assumption. This is evidence of a missed defect, not proof that prior context caused it.

Test a narrower single-agent review packet. The reviewer sees the task, clarifications, repository evidence, changed files, diff and acceptance criteria. It sees work instructions only for omissions to judge smaller patches. The original plan still governs writes, validation and repairs. The reviewer should attempt to falsify the change with an input outside the examples. A generic suite pass is insufficient evidence for a behavioral claim.

[Anthropic's harness experiments](https://www.anthropic.com/research/harness-design-long-running-apps) motivate separating evaluation from generation. [SWE-bench correctness research](https://arxiv.org/abs/2503.15223) motivates independent checks even when CI passes. The same model still performs both roles. This tests one design choice in this project, without claiming independent models or guaranteed bias removal.

## Single-agent evaluation round 9

The previous trial fixed the primary bug cases but changed an existing option. The reviewer also asserted that a library method was missing despite lacking the library source. The feature passed independent Linux probes but the plan did not explicitly cover every requested output source.

Following [Google's testing guidance](https://testing.googleblog.com/2013/08/testing-on-toilet-test-behavior-not.html?hl=no) and [Anthropic's guidance on degrees of freedom](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), leave the technique open. Suggest delegation for unaffected cases or a before-and-after check when reimplementing behavior. Require observable coverage of named behaviors. Treat external dependencies absent from the evidence as unknown. For disputed review feedback, seek reproduction. Keep command, budgets, model and grading fixed.
