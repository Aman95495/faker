# 01 · Current execution paths

[Index](README.md) · [Prior architecture](../current-system-audit/01-architecture.md) · [Audit walkthroughs](../current-system-audit/14-end-to-end-walkthroughs.md)

## Who controls each boundary

```mermaid
flowchart TD
  CLI[run.sh validates locally] -->|one POST| GH[GitHub Actions]
  GH --> W[Work job and pinned controller]
  W --> B[Project base SHA or PR head]
  B --> R[relay.mjs]
  R --> S[pipeline.main]
  R --> P[review.main]
  S --> A[Single plan or Team.plan]
  A --> I[implement and checks]
  P -->|grouped edits| I
  P -->|answers or pending| C[Candidate envelope]
  P -->|nothing eligible| N[Exit without publication]
  I -->|eligible| C
  S -->|some stops| K[Checkpoint]
  C --> J[Separate publish job]
  J --> D[Draft or PR update and replies]
  R & J --> E[Progress batches]
  GH & E & D --> V[Local watcher and follower]
```

1. [run.sh](../../run.sh#L49) assembles text/files or PR guidance. It checks origin, symbolic default branch, clean Goose and selected workflow paths except results, tracked workflow and remote tip. The inspected dirty checkout cannot pass the normal launch guard. The POST requests a numeric run ID. A successful acknowledgement starts a separate viewer. A nonzero `gh` can exit under shell error handling before the missing-ID diagnostic. No durable submission record precedes that call.
2. [install/goose.yml](../../install/goose.yml#L37) guards the dispatch ref, expected controller and private policy. GitHub queues and provisions an Ubuntu work job with read permissions and 60-minute timeout. Checkouts disable persisted credentials. The normal project branch is resolved at checkout and may have advanced since dispatch. Feedback uses the reviewed head. The actual project SHA is exported separately. Resume downloads an earlier artifact. Harness and relay setup can fail before controller events. The temporary host is discarded. See [cloud audit](../current-system-audit/05-cloud-computer.md).
3. [relay.mjs](../../runner/relay.mjs) starts the corresponding Python module and uploads progress separately. Trusted setup prepares the check environment lazily. [pipeline.run_check](../../runner/pipeline.py#L313) runs configured commands on read-only mounts in network-disabled containers. Workspaces are scoped temporary copies. Model keys stay outside check containers. Publisher code receives data on a separate host. The controller and test configuration remain trusted inputs.
4. A candidate JSON upload is conditional on the publish output. The work job exports its digest and tested revision. The separate five-minute job has contents and PR write permission and checks out the tested project revision. It runs [publish.main](../../runner/publish.py#L476) against the downloaded bytes. GitHub concurrency groups the publisher by PR or run. It cannot serialize human edits. A reviewed failing draft explicitly fails a later workflow step.
5. The local [Watcher.poll](../../dashboard/server.py#L95) reads run, attempt jobs and zipped progress via `gh`. The browser polls the loopback server and CLI `follow` reads the same snapshot. Each interprets it separately. Shell fallback watches Actions and parses selected logs. No component holds a durable joined task verdict.

## Three paths through the work job

### Single

[pipeline.main → pipeline](../../runner/pipeline.py#L759) builds a BaseTree, Checks and one configured Agent. On-demand context ranks documentation and relevant paths. The seven [configured calls](../../flow.yml) cover context, brainstorm, assumptions, simplicity, file work, acceptance and plan review. A stage can read scoped files, consume selected validated handoffs, skip on a configured condition or reuse a valid prefix. `model_stage` supplies role instructions and validates the result. A stop or question can exit before editing.

[implement](../../runner/pipeline.py#L908) collects actual writes against planned targets. A non-team editor can leave a usable candidate after an invalid summary or interruption. The bytes still face scope, completeness, applicable contrast and independent check gates. Complete default single candidates normally run verification before change review. Smaller eligible candidates have extra conditions. `validate_checks` requires the configured label set and corresponding failure map. Configured controls use original test paths with proposed production changes. Failed attempts feed diagnostics into up to two repairs in the same workspace. Final approval covers configured checks only. Reviewed ordinary failures after three attempts can produce a failing draft.

### Swarm

[pipeline](../../runner/pipeline.py#L823) clears restored plan handoffs and calls [Team.plan](../../runner/swarm.py#L116). The manager can inspect and write during the displayed context step, submit direct work, continue via `act` or route through planning and assignment. Consultations are bounded by [swarm.yml](../../swarm.yml). `Team.execute` validates routing and grants, runs assigned writers sequentially in separate spaces, collects observations and combines files via `integrated`. A clarification returns immediately. Unhandled invalid/transient team exceptions propagate past the single-editor salvage path. A returned error annotation has a different fate from a thrown exception. Combined bytes still face review and checks. The publisher is identical to single.

### PR feedback

[feedback.prepare → snapshot](../../runner/feedback.py#L195) checks open same-repository feature head, protection, branch and writer rights. It collects eligible unresolved inline conversations, summaries and general comments, using version keys and bot markers. [review.main → review_round](../../runner/review.py#L26) verifies the pinned head, caps the batch at 12 items and 18,000 serialized characters, adds bounded diff context and triages each item with a reader. Intent, confidence, proposed action and status are separate. Low confidence or explicit clarification can block grouped edits. `blocked` may still prepare pending replies. Pure answers can skip checks, verification requests can run on the unchanged head, and grouped changes use `implement` with dedicated review before checks and subsequent evidence checks for answers. With `--swarm --pr`, review_round constructs Team for grouped implementation after the feedback plan. Review still owns triage, answer validation and existing-PR delivery. No eligible items returns normally without an artifact. [update.publish_review](../../runner/update.py#L33) handles conditional commit and individual replies. No automatic thread resolution or merge.

## What survives

| Evidence | Current retention and limitations |
|---|---|
| Run ID, attempt, jobs and logs | GitHub retention applies. A rerun increments attempt. A resume creates another run. |
| Progress and candidate | One-day requested retention. Candidate holds bytes and history. Progress is bounded and may be absent. |
| Checkpoint | Seven days requested, fixed name, overwrite enabled. Selected non-review stops only. No edited files. |
| Watcher | Memory, last 400 ordinary events plus aggregates. Usually readable for 30 minutes after completion, with a two-hour lifetime bound. Refresh cannot revive a lost server. |
| Remote objects | Branch, commit, PR and comments can outlive every artifact. They can also change after delivery. |

The [prior audit](../current-system-audit/07-task-lifecycle.md) remains consistent with the inspected source. Its state diagram is descriptive. The code contains several independent status vocabularies.
