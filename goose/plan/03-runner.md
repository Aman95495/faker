# 03 · Inside the current runner

See the [current diagram and execution options](13-delivery.md). The [earlier diagram](03-execution.svg) depicts the review-first configuration.

## Follow a task from input to draft

1. **Dispatch.** [run.sh](../run.sh) assembles task files, validates text and compares local HEAD with the pushed branch. It submits a manual Actions dispatch with the expected runner SHA and follows the returned run ID. The local viewer watches the same ID.
2. **Pin two revisions.** [The workflow](../install/goose.yml) checks out the trusted runner revision and the default branch separately, without persisted Git credentials. It records the latter SHA as the tested base. The work job has read access to contents and Actions, with a 60-minute limit.
3. **Collect evidence.** The runner ranks up to 16 navigation paths from configured context, focused tests and Git search. Only eligible project guidance starts with numbered excerpts. Each agent follows dependencies through its own tools. Review rounds include bounded thread and diff excerpts.
4. **Plan.** Each row below is a fresh harness invocation with stage instructions, task, excerpts, any clarifications and previously accepted handoffs. The runner validates the answer before advancing. Planning stages can independently read the authorized base. Change reviewers see an isolated candidate copy.
5. **Edit.** The runner creates a temporary workspace from the pinned base. The editor receives selected excerpts, approved handoffs and a summary of existing work. It can list, search, read, replace a unique piece of text, create files, remove its own new files and run configured tests through a local MCP tool server. MCP is the protocol connecting the harness to those functions. The agent has no general shell tool.
6. **Check the result.** Validate file scope and syntax, then run the configured gates. The single-agent default runs checks before independent review for complete candidates. Smaller patches require a review of omissions first. Integrated swarm and PR candidates use review first. No approval bypasses deterministic checks.
7. **Repair or publish.** A rejected change, invalid edit or failed check can lead to another editing session. Up to two repairs share the original workspace. A reviewed, publishable candidate includes its files, task, base, outcome, notes and attempt history. The runner hashes that artifact and passes the digest to the publisher.
8. **Publish.** A fresh job with a five-minute timeout and write permissions checks the digest, scope, check history and current default branch. It uses the GitHub API to write the tested files as data on `goose/run-<run_id>`. It checks any existing branch and draft before reuse. It never executes candidate code. The human reviewer owns the merge.

## What each planning call contributes

| Prompt in execution order | Decision or evidence |
| --- | --- |
| [context.md](../prompts/singleAgent/context.md) | Identify current behavior, locations, conventions and gaps. |
| [brainstorm.md](../prompts/singleAgent/brainstorm.md) | Recommend an approach and compare alternatives when useful. |
| [think-before-coding.md](../prompts/singleAgent/think-before-coding.md) | State assumptions and surface missing decisions. |
| [simplicity-first.md](../prompts/singleAgent/simplicity-first.md) | Choose the smallest complete approach and existing helpers. |
| [surgical-changes.md](../prompts/singleAgent/surgical-changes.md) | Name files, symbols and boundaries. |
| [goal-driven-execution.md](../prompts/singleAgent/goal-driven-execution.md) | Translate expectations into checkable criteria. |
| [plan-review.md](../prompts/singleAgent/plan-review.md) | Evaluate coverage, fit, safety and verification before editing. |

For tool-free Vertex calls, the adapter removes tools and requests JSON with the stage schema. Gemini 3.8 Flash uses low thinking and a combined 4,096-token output budget. Vertex Gemini 3.8 Flash workspace sessions retain tools and request up to 8,192 output tokens per response. Single-agent edit and repair calls on this model request low reasoning effort. Swarm and PR editor settings are unchanged. The larger response budget can increase cost. A truncated invalid session summary carries the final response's output limit into repair feedback. All modes still validate responses locally. The runner maps short citation IDs to packet paths, checks scope and rejects ambiguous duplicate JSON fields.

An illustrative handoff for the locale task follows. A planning handoff contains one to four printable observations of up to 280 characters each and up to six distinct evidence paths.

```json
{
  "status": "ok",
  "points": ["Add a separate example after the complete locale output block.", "Keep the surrounding output unchanged."],
  "paths": ["README.rst"]
}
```

Only `ok` advances planning. A request for clarification, revision or an unsafe verdict stops it. A revision during **change review** can instead lead to repair.

## Where to customize

[flow.yml](../flow.yml) orders the planning calls. Add a unique stage ID, label and matching Markdown prompt, then update the roles that refer to stages. The runner accepts 1–12 planning stages. `files_from` identifies the stage that returns the file-level work plan and initial editing evidence, `edit_handoffs` selects planning results for the editor and `pr_notes` selects points for the draft. Write permissions come from [project.yml](../project.yml) and protected-path checks.

[edit.md](../prompts/singleAgent/edit.md) guides implementation and test-first work. [change-review.md](../prompts/singleAgent/change-review.md) judges the diff. [repair.md](../prompts/singleAgent/repair.md) directs the editor to reproduce failures and work from the previous files. These steps follow the configurable plan. Keep each prompt within 6,000 characters and avoid recipe template delimiters.

## Trust boundaries

Setup can download dependencies against a clean read-only base. Checks use fresh, unprivileged containers with no network, a read-only candidate and writable temporary space. The model key is supplied to the work action for harness use. Checks receive neither that key nor a GitHub write token. The separate publisher is the only job that can write to the repository. Read human-authored workflow and configuration changes carefully before selecting a runner branch.

[Guide](README.md) · [Next — Operations and recovery](04-operations.md)

### Single-agent contracts

Failed checks include up to 2,200 redacted characters per command. For long logs the runner selects an early available error with nearby context and the final summary from the last 18,000 characters. The first original error may have already scrolled out of this window.

The runner holds a dictionary keyed by stage. Each planning call gets a snapshot of earlier accepted handoffs. The editor gets selected handoffs and [required work by file](11-execution-contracts.md). Read-only evidence stays separate. Missing edits normally go to repair. A [smaller bug or feature patch](12-harness-review.md) can qualify for independent review and comparative checks. The reviewer gets the diff and requirements. See [contracts.py](../runner/contracts.py) for the exact point order, counts and evidence rules. Goal points become R1 through R4. Plan and change approval require one ordered explanation per ID. This checks coverage structure. Correctness still requires independent tests and human review. Version 2 checkpoints reject older layouts and revalidate the planning prefix before fresh editing.

During an edit or repair, a provider failure can leave salvageable work. Only fresh files can proceed after an outage. A repair reproducing a previously rejected file set consumes an attempt without another review. Human reviewers still decide whether to merge.
