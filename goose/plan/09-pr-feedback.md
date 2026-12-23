# 09 · Follow-up on an existing pull request

**Dedicated review path under evaluation.** The developer supplies the intent, task and constraints. Goose opens a draft with the change, execution summary and test evidence. The developer reviews the diff and submits comments. In each follow-up round, Goose works on the same PR branch and **replies in each relevant GitHub review thread**. The developer can ask for further changes as often as needed.

Goose leaves conversations open. A developer who can reply but cannot resolve threads can still participate in every round. An authorized human decides whether to resolve threads, approve, merge, close or continue the PR.

## Which steps run?

Goose assesses each conversation for questions, verification requests, changes, suggestions and disagreements. Questions can receive a direct answer. Verification runs configured checks on the pinned PR head. For edits a single grouping call reconciles requests and conflicts, then the editor, independent review and test gates run. Each change needs confirmation against the tested diff before publication. The seven-stage general plan is bypassed. A pending receipt keeps blocked work eligible next round and suppresses an identical pending reply on the same head. Humans resolve threads.

## Keeping feedback tied to code

Each change request gets a round-local ID. The [file plan](11-execution-contracts.md) must cover all those IDs. Each conversation retains its own excerpt even when several refer to one file. A final reply must cite every changed file linked to its request. Every earlier answer is reconsidered against the final candidate after any edit, including indirect dependencies. Intent and action are separate fields. Low confidence defers the decision. Suggestions require an assessment of trade-offs. A blocked round keeps candidate-dependent replies pending.

## Reading ordinary reviews

Trailing acknowledgements such as “Thanks!” do not cancel a pending request or cause a second reply to one that already received a response.

Reviewers can write naturally. Goose infers whether to explain behavior, evaluate an approach, propose an edit or ask for a decision. A polite question can be a request for change. Suggested code is evidence to assess, never a command to run. For verification questions the initial reviewer can inspect supplied evidence only. It must distinguish inspection from tests actually run. Changes go through the configured checks before publication.

## Commands

```bash
bash goose/run.sh --pr 12
bash goose/run.sh --swarm --pr 12
```

The first command starts a review round with the default single workflow. The second uses the [swarm](06-swarm.md). Both may take extra guidance. Start with explicit dispatch once per review round on open feature PRs in the same repository, including manually created PRs. Only feedback from users with push access directs work. Replies are automatic within that run. A bot reply never triggers another run. The PR number identifies the branch, diff and conversation. Checkpoint resume remains a separate operation.

```mermaid
flowchart TD
  A[Developer gives intent, task and constraints] --> B[Goose opens draft with execution evidence]
  B --> C[Developer reviews the same PR]
  C --> D{More feedback?}
  D -->|No| E[Human decides whether to merge or close]
  D -->|Yes| F[Submit comments and launch a review round]
  F --> G[Read new human feedback and pin the current PR head]
  G -->|No new feedback| H[Report no work]
  G -->|Question or clarification| I[Reply in the original thread]
  G -->|Change requested| J[Edit, review, test and repair within budget]
  J -->|Blocked| I
  J -->|Passed| K{Branch and feedback still current?}
  K -->|No| L[Stop and refresh before acting]
  K -->|Yes| M[Append one verified commit to the PR branch]
  M --> I
  I --> C
```

## What the reviewer sees

Imagine a reviewer asks to move a locale example below an existing output block. Goose reads the surrounding section, moves the example and checks the result. After verifying the commit on GitHub, it replies in that thread. These illustrative replies show how a second round works.

> **Reviewer** — The new example interrupts the output of the previous example. Please move it below the last name.
>
> **Goose** — Moved the locale example below the complete output block in README.rst. I checked the rendered section and the configured tests passed. [Commit link] · [Run link]
>
> **Reviewer** — Can you also explain why the locale contains an underscore?
>
> **Goose** — Added a sentence explaining how Faker normalizes the locale. The example output still matches. [New commit link] · [New run link]

The second request counts as new feedback even though the same thread is still open. The number of human review rounds is independent of the retry and repair limits within a run.

## Reply rules

| Outcome | Reply in the original thread |
| --- | --- |
| Change published | Explain the specific fix, link the verified commit and report relevant checks with a run link. |
| Already satisfied or question only | Point to the current code or answer with evidence. Avoid an empty commit. |
| Ambiguous or conflicting | Ask a precise question and wait for the next human response. |
| Blocked or failed checks | Explain what prevented publication and link the run. State that the requested change has not landed. |
| Resolved, superseded, or already answered with no new feedback | Skip the reply and record the reason in the dashboard. |

## Current limits

A round supports up to 12 outstanding conversations and 18,000 serialized feedback characters. Developer guidance remains subject to the task limit. Review context includes bounded excerpts from up to six eligible changed files. Each requested change needs an affirmative diff check. Clarifications and blocked outcomes can produce replies without commits. Provider or infrastructure failures before an answer may require another dispatch. A PR round uses `--pr` again for further feedback. Checkpoint resume applies to new tasks.

## Implementation boundaries

1. Load workflow code, prompts and configuration from a trusted revision. Treat PR files, descriptions and comments as untrusted data. Never run a reviewed branch’s workflow with publishing credentials. Refuse closed PRs, cross-repository heads, default or protected target heads and unexpected branch identities.
2. Read all pages of submitted inline threads, including replies, file locations, author and resolution state. Limit actionable instructions to approved reviewers. Skip resolved threads. Recheck outdated findings against current code. Include submitted review summaries and general PR comments. Reply to these with a linked PR comment. [GitHub pull request API](https://docs.github.com/en/graphql/reference/pulls)
3. Map each request to an acceptance check. Record the thread ID, relevant comment versions, target file, proposed action and evidence. Flag conflicting requests before editing. In swarm mode group related threads by file ownership.
4. Pin both PR revisions. Test the proposed delta on top of the existing head. Reuse scope checks, independent review, isolated tests and bounded repairs. An exhausted failure leaves the existing branch untouched. Show the result in the dashboard.
5. Use a dedicated update path in the trusted publisher. Recheck open state, base, head and feedback before writing. Require the expected head SHA when appending a commit. Never force push. Verify the resulting tree and parent. On a timeout check whether that exact update already landed before retrying. [GitHub commit API](https://docs.github.com/en/graphql/reference/commits)
6. Give the trusted publisher sole responsibility for replies. Both execution modes submit structured findings to it. Validate and sanitize text, links and evidence. Recheck the thread before posting and avoid replying against changed feedback. Never call a thread-resolution, approval or merge operation.
7. Track the PR, thread ID and latest human comment ID and version. Ignore Goose’s own replies when identifying new work. Keep a durable marker on each reply so a retry can reconcile GitHub state before posting. If the commit succeeds and some replies fail, recover only missing replies against the verified commit. Display each thread link and delivery state in the dashboard.

## Acceptance test

Use a disposable draft in the personal fork. Include an actionable comment, a resolved thread, an already addressed finding and a question. Verify one tested commit on the same branch, accurate replies in the relevant threads and no change to resolution state. Repeat with no new feedback and expect zero new commits or replies.

Add a second human comment to an open thread. Verify a fresh response to that comment only. Simulate a concurrent push, changed feedback, failing tests and a timeout after posting a reply. Verify there are no duplicate replies, unsupported claims of success, overwritten commits or automated approvals and merges.

[Guide](README.md) · [Swarm design](06-swarm.md)
