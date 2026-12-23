# 13 · Engineering delivery and release decision

[Guide](README.md) · [Earlier audit](2026-12-22-review/03-audit.md) · [Test implementation](../tests/test_delivery.py)

**22 December 2026 · Local implementation verified with controlled inputs. Hold organization rollout.** The three controllers can produce a verified candidate locally. The most important remaining unknown is what a real model chooses to do when it has tools, incomplete context and competing constraints. No live efficacy or production security claim follows from the local results.

## 1 · Architecture and decisions

The starting point was branch `goose/workflow-redesign`, HEAD `168476444571cc2fd833ad07a87dc6af1b5a9823`. The three unfinished local files already contained a reader prototype. Its path checks, read-only enforcement, navigation hints and tracking of newly opened files were retained. This delivery is an uncommitted working tree. The earlier reports and benchmark results remain historical.

```mermaid
flowchart TD
  CLI[Terminal ticket or PR] --> D[Default branch dispatch]
  D --> S[Configured single-agent stages]
  D --> M[Autonomous manager]
  D --> P[PR snapshot and feedback]
  S --> E[Scoped editor]
  M -->|Consult or repeat| I[Isolated specialist]
  I --> M
  M -->|Direct changes| C[Candidate identity]
  M -->|Assign owners| W[Integrate isolated writers]
  P -->|Accepted work| E
  P -->|Optional split work| W
  W --> C
  E --> C
  C --> V[Independent review and configured checks]
  V -->|Repair with evidence| R[Current owner]
  R --> C
  V -->|Eligible| G[Trusted publisher]
  P -->|Question or verification| A[Head evidence and response]
  A --> G
  G --> H[Human review]
```

The single-agent controller interprets the flow. The autonomous manager controls task strategy and may act directly. The review controller owns conversation identity, current evidence and response decisions. All three share the same candidate safety gates. Reviewers operate on separate read-only snapshots. Publishers receive data and never run the proposed code.

**Decision record**

- Separate tool availability, write permission and output parsing. A workspace does not imply an editor result. File access is an operation available during reasoning. This avoids paying for a mandatory extra discovery phase.
- Keep deterministic validation, tests and publication compulsory. The model decides how to solve a task. It cannot waive publication checks or elevate a grant. An autonomous manager can edit within repository policy without a separate per-file planning call. Choose single mode when a predetermined work order is required.
- Keep repository-local JSON configuration, MCP tools and Actions jobs. This avoids another service. The trade-off is limited durability, a single-runner resource ceiling and external dependence on administrator controls.
- Preserve the clean-checkout resume model. Keeping arbitrary edited source in seven-day checkpoints would widen disclosure and stale-work risks. Record paths, decisions, feedback and candidate identities instead. Recovery may repeat implementation.

## 2 · Changes and ownership

| Files | Behavior |
|---|---|
| [Launcher](../run.sh), [installer](../setup.sh), [workflow](../install/goose.yml) and its installed copy | Default branch preflight and execution guards, source branch check for resume, preflight conflicting install destinations, nonzero stopped deliveries |
| [Flow](../flow.yml), [project](../project.yml), [progress](../runner/progress.py), [contracts](../runner/contracts.py) | Typed configuration, selectable stage inputs and permissions, bounded retries, approved readers, preserved-test controls |
| [Pipeline](../runner/pipeline.py), [tools](../runner/tools.py), [agents](../runner/agents.py), [usage](../runner/usage.py) | Snapshot readers, scoped tool discovery and dispatch, session admission, adapter-specific output behavior, check records and checkpoints |
| [Swarm](../runner/swarm.py), [manager](../prompts/multiAgent/manager.md), [continued action](../prompts/multiAgent/act.md) | Direct submit, repeated consultation, independent file ownership and integration |
| [Review](../runner/review.py), [triage](../prompts/reviewAddressAgent/triage.md), [feedback](../runner/feedback.py), [updates](../runner/update.py) | Review context, optional confidence and decision metadata, candidate re-evaluation and ambiguous delivery handling |
| [Publisher](../runner/publish.py), [relay](../runner/relay.mjs), [watcher](../dashboard/server.py), [viewer](../dashboard/app.js) | Path semantics, final candidate binding, bounded progress batches, partial delivery warnings and more precise delivery labels |

The default branch requirement also applies to public repositories. Earlier feature-branch dispatch instructions are obsolete. Upgrading a repository with a different installed trigger requires explicit comparison and replacement. Both workflow copies in this checkout match. The installer refuses to overwrite an unrelated file.

## 3 · Configurable single-agent execution

```bash
bash goose/run.sh --single "Keep the documented default while extending the existing option"
```

From the repository root edit [flow.yml](../flow.yml). The file contains JSON. For example, insert this optional stage after the work stage and include its ID in the next stage's inputs if that stage uses an explicit selector.

```json
{
  "id": "compatibility-scan",
  "label": "Inspect callers",
  "prompt": "context",
  "when": "feature",
  "inputs": ["context", "surgical-changes"],
  "output": "observations",
  "tools": ["list_files", "search", "read_file"],
  "timeout": 300,
  "turns": 10,
  "retries": 1
}
```

For custom instructions add a Markdown file beneath `prompts/singleAgent/` and use its stem as prompt. Inputs select earlier handoffs. The task, guidance and evidence navigation remain available. Without a selector, applicable earlier handoffs are included. Empty tools disable workspace access. A disabled reader cannot follow missing references, so use it only for transformations of available material. Work output is reserved for `files_from`. Other stages emit bounded observations. Existing named stages retain their special semantic validators.

Conditions support bug, feature or maintenance after work selection. Optional stages cannot be required for editing, PR notes or the acceptance gate. Invalid references, permissions and budgets fail at configuration load. The execution block permits review then verify or verify then review. The default is verify first on complete single-agent edits. A smaller change still requires omission review before its extra checks. Editor, repair and change-review settings may restrict tools and override prompts, turns, timeout and retry counts. Arbitrary shell operations, arbitrary output schemas and user-defined loops are outside the supported language.

## 4 · Autonomous workflow

```bash
bash goose/run.sh --swarm "Investigate the inconsistent default and preserve existing callers"
```

The manager starts with repository-scoped tools and can immediately implement, test and submit. It can instead request a constrained investigation, keep an assignment itself, or propose a plan for isolated source and test owners. Direct submission requires actual validated files. A summary cannot create a patch. Once the manager has edited files, switching to a disjoint writer plan is refused to avoid dropping work.

Specialists have separate read sets and receive an objective without the other workers' conclusions. Reports return to the manager as untrusted observations. The same specialist may be called repeatedly within the delegation budget. Direct work can pause for a consultation and continue in the same workspace. The split-writer route retains a plan gate and owner checks. CPU work and model calls are serialized. There is no generic internet browsing tool.

In local simulations one manager submitted directly, another consulted the same specialist twice and repaired a failing candidate, and a third coordinated test and implementation owners. The test validated file ownership, evidence and candidate changes. Scripted decisions establish possible trajectories. A live model's ability to choose appropriate ones remains unmeasured.

## 5 · Feedback rounds

```bash
bash goose/run.sh --pr 12
bash goose/run.sh --swarm --pr 12 "Preserve the public API"
```

The collector pins the target, base and head, reads eligible inline conversations, general messages and submitted reviews, and includes bounded prior replies and PR description. Only authorized repository writers qualify. The controller passes related requests and fresh code access to triage. Intent describes the feedback. Action chooses answer, verify, implement, partial, decline or clarify. Low confidence stops automatic changes. Omitted confidence is unknown for compatibility. Suggestions require a trade-off explanation. A declined change can receive an explanation without an edit.

Verification-only requests use configured checks against the head. These establish only the behavior those checks exercise. The controller groups accepted edits by request IDs, validates the draft response against requested files and revisits all earlier direct answers after a candidate change. The publisher refreshes before writing and before each response. A conditional commit guards the expected head. A lost reply acknowledgment with uncertain delivery stops blind replay. A human must reconcile the thread. Changed or ineligible items cannot receive a stale reply. A reply never resolves a thread.

## 6 · Verification evidence

Local commands from the Faker root, with cached Docker image `python:3.12-slim` and temporary loopback servers enabled for the complete runs.

```bash
GOOSE_LOCAL_DOCKER_TEST=1 python3 -B -m unittest discover -s goose/tests -t .
GOOSE_LOCAL_DOCKER_TEST=1 python3.12 -B -m unittest discover -s goose/tests -t .
node goose/tests/test_dashboard.mjs
node --check goose/runner/relay.mjs
python3 -B -m goose.runner.pipeline config
bash -n goose/run.sh
bash -n goose/setup.sh
cmp goose/install/goose.yml .github/workflows/goose.yml
cmp goose/install/goose-tests.yml .github/workflows/goose-tests.yml
ruby -ryaml -e 'ARGV.each { |f| YAML.load_file(f) }' goose/install/*.yml goose/runner/action.yml
git diff --check
```

| Evidence | Result and interpretation |
|---|---|
| Baseline | Sandbox socket restrictions initially produced 19 errors. With loopback available, 8 of 114 tests errored on the incomplete reader fixture. Node passed. |
| Final suites | 127 tests passed on Python 3.15 and 127 on 3.12 with Docker enabled. These are the same cases on two runtimes. Node dashboard and relay syntax checks passed. |
| Cross-controller task | A temporary Git fixture requested a new label with a preserved default. Single, swarm and review each produced the expected change. Focused, full and preserved controls ran inside real isolated Docker containers for each mode. The review reply referenced the changed file. No publication occurred. |
| Negative control | Candidate set a wrong value and replaced a test with a vacuous assertion. Its edited test passed. The original control failed. Both passed after correcting the fixture. This is evidence for the check mechanism, not universal semantic coverage. |
| Failure paths | Tests cover hidden helper discovery, denied tools, timeouts, incomplete JSON, invalid checks, changed candidate identity, exhausted limits, lost commit acknowledgment, uncertain replies, changed PR descriptions, permissions, repeated requests and low confidence. A real timeout test uncovered a missing-process diagnostic crash in the Claude adapter. Fixed and retested. |
| Portability | Separate temporary repository, conflicting second trigger, two clean runs of `bash goose/setup.sh`, byte-equal copies. No partial installation on the tested conflict. |
| Build | Temporary copy of tracked Faker files plus new runner files, local cached build tooling, `PIP_NO_INDEX=1 python3 -B setup.py -q sdist bdist_wheel`. Inspected 1,569 archive entries and 762 wheel entries. Neither contained a Goose package. |
| Static checks | Configuration and YAML parsed, templates matched. Local Black with line length 120 and isort checked changed Python files. YAML parsing does not validate hosted Actions expressions. |

The loopback Vertex tests use a fake upstream. The model decisions and GitHub responses in these trials are controlled fixtures. The test suite did not run the entire Faker application matrix, a fresh Click holdout, live approval rules, a live dashboard stream or a real provider. The prior Click results remain development evidence only.

## 7 · Trust and security assessment

Read access uses repository policy and file filters. The supplied Faker profile authorizes documentation, source, tests and selected metadata. Legacy profiles without a read list retain broad filtered access. Set a narrow list before confidential use. A single star in access patterns now stays inside one directory. A double-star segment traverses directories. Candidate validation enforces the destination again. Git search can still rank files internally under search patterns, so align search with read. A read list controls file tools. It cannot ensure that a dependency, test diagnostic or approved excerpt contains no private data.

Work runs with GitHub read permissions. The trusted work action receives the selected model key. Tool access grants no GitHub writer, general shell or publishing mechanism. Setup retains network access. Candidate checks run unprivileged without network or provider keys. A fresh publisher validates the artifact digest, candidate identity, expected Git tree and remote state before reporting delivery.

**Deployment blocker.** The checked-out workflow cannot protect itself against someone authorized to replace the workflow. An administrator must independently restrict controller changes, secret access and write jobs. Inspect actual repository rulesets, environment protections and privileged identities. Verify that an unapproved controller fails before credentials are issued. Verify organization data-transfer approval, provider account, location, retention, logs, artifacts and setup egress. Use synthetic canaries first. No organization policies or repository settings were changed or live-tested here.

## 8 · Recovery, outcomes and operations

Checkpoint v3 stores task, answers, planning decisions, available review and check feedback, attempt evidence, outstanding work and controller identity. The policy fingerprint covers runner Python, configuration, prompts, workflow template and private model identity. Matching prefixes are revalidated. Changed inputs require fresh investigation. Five answers are retained. A sixth is rejected rather than evicting the oldest. Checkpoint content is withheld on unsafe refusals or disclosure/size violations. Candidate file contents are never restored. A forced runner kill can still preclude a checkpoint. Review rounds reread GitHub.

The run budget defaults to 60 harness invocations and 3,000 seconds of model admission. Optional integer `tokens` and `cost_microusd` limits stop subsequent sessions at exhaustion or unavailable measurement. One million micro-USD equals one dollar. One session can make many upstream requests. A session already in flight can exceed a threshold, and a resume starts a new budget. These limits do not replace provider-level controls. Pricing remains an estimate. Concurrent tasks share no central reservation ledger.

The publisher reports completed review work, completed_with_limitations for a reviewed draft, and needs_repair for failed drafts. Clarification requires human input. A refused or empty delivery is blocked. Execution failures and cancellations retain unsuccessful outcomes. Job interruption before an event still relies on Actions state. The terminal returns nonzero for stopped work and missing draft delivery. The viewer reports known telemetry gaps. Missing final uploads cannot always be detected. Check GitHub receipts before repeating a write.

## 9 · Limits and remaining validation

- Validate genuine Goose and Claude tool behavior under current versions, including provider format recovery, cost, token ceilings and varied decisions. Tool-enabled Vertex uses local semantic validation because the existing structured-only adapter removes tool declarations.
- Repeat fresh unseen bug and feature tasks with immutable baselines, independent controls, API and platform checks. Measure failure rates, false approvals, latency, cost and developer intervention. No conclusion about comparative model quality follows from these fixtures.
- Exercise conflicting and concurrent writes in a disposable authorized repository. GitHub provides no transaction combining a commit and several comments. An ambiguous response can still require manual reconciliation.
- Confirm dashboard behavior in a real browser during an active hosted task, cancellation, upload loss and reruns. Local tests cover state and parsing. No browser session was launched.
- The protected test copy relies on configured test path classification. A project without controls gets no independent preserved-suite guarantee. A fresh review is an independent session, potentially on the same model. It can still misunderstand a requirement. Semantic evidence outside configured checks needs human confirmation.
- Check the final pushed revision against project CI and supply-chain policy. Runtime images and downloaded project dependencies remain operator responsibilities. Historical audit documents and local benchmark outputs are separate from this delivery.

## 10 · Readiness

**Ready for controlled local testing.** The controller interfaces, deterministic checks, constrained tools and local integration paths have evidence. **Private organization rollout remains on hold** pending independent deployment controls and hosted behavioral trials. No push, merge, PR creation, reply, paid request or infrastructure mutation was authorized or performed. The recommended next gate is a protected synthetic canary with a predeclared provider allowance, independent expected behavior and a human monitoring publication.
