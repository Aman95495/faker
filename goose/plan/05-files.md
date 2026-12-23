# 05 · File map

Paths below are relative to [goose/](../). The numbered documents and illustrations in [plan/](README.md) form the project record. The runner does not load this guide as a prompt.

## New controller coverage

[Delivery tests](../tests/test_delivery.py) exercise role-specific tools, the manager's direct mode, repeated consultation, conditional inputs, timeout isolation, spending admission and Docker control checks. [Manager action prompt](../prompts/multiAgent/act.md) guides continued implementation and specialist requests. The [delivery report](13-delivery.md) records the current boundaries and local evidence.

## Entry points and configuration

Local reports in `result/` may include private screenshots and repository links. Exclude them when sharing the runner.

| File | Responsibility |
| --- | --- |
| [README.md](../README.md) | Quick reference for installation, tools, outcomes and operation. |
| [run.sh](../run.sh) | Assemble input, verify Git state, dispatch and watch one run. |
| [setup.sh](../setup.sh) | Validate configuration, copy missing templates and report conflicts. |
| [project.yml](../project.yml) | Select model, paths, container, installation and test commands. |
| [flow.yml](../flow.yml) | Order planning stages, set labels and connect their results to editing and draft notes. |
| [__init__.py](../__init__.py) | Mark Goose as a Python package so modules can run from the repository root. |

## prompts/ · Instructions the model receives

| File | What to edit here |
| --- | --- |
| [context.md](../prompts/singleAgent/context.md) | Evidence reading and gap reporting |
| [brainstorm.md](../prompts/singleAgent/brainstorm.md) | Alternatives and trade-offs |
| [think-before-coding.md](../prompts/singleAgent/think-before-coding.md) | Assumptions and clarification rules |
| [simplicity-first.md](../prompts/singleAgent/simplicity-first.md) | Reuse and minimal scope |
| [surgical-changes.md](../prompts/singleAgent/surgical-changes.md) | Planned files and exclusions |
| [goal-driven-execution.md](../prompts/singleAgent/goal-driven-execution.md) | Acceptance criteria and proof |
| [plan-review.md](../prompts/singleAgent/plan-review.md) | Approval or revision of the plan |
| [edit.md](../prompts/singleAgent/edit.md) | Editor behavior, regression tests and cleanup |
| [change-review.md](../prompts/singleAgent/change-review.md) | Review severity, consequences and verdicts |
| [review/triage.md](../prompts/reviewAddressAgent/triage.md) | Classify a request or answer a question before editing. |
| [review/answer.md](../prompts/reviewAddressAgent/answer.md) | Verify each requested fix against the combined diff. |
| [repair.md](../prompts/singleAgent/repair.md) | Reproduction, diagnosis and correction |

## runner/ · Code running in Actions

| File | Responsibility |
| --- | --- |
| [__init__.py](../runner/__init__.py) | Runner package marker. |
| [review.py](../runner/review.py) | Triage individual requests, test one combined update and prepare replies. |
| [update.py](../runner/update.py) | Append tested changes with an expected head SHA and publish versioned replies. |
| [feedback.py](../runner/feedback.py) | Read review threads, summaries and PR conversation with versioned reply receipts. |
| [pipeline.py](../runner/pipeline.py) | Evidence selection, handoff validation, Docker checks, workspace lifecycle, attempts, checkpoints and candidate output. Start at `main()` then `pipeline()`. |
| [contracts.py](../runner/contracts.py) | Define stage-specific examples, JSON response schemas and acceptance rules. |
| [agents.py](../runner/agents.py) | Build requests, invoke Goose or Claude Code, attach editor tools, pace calls and classify responses. |
| [usage.py](../runner/usage.py) | Validate usage counters, apply reviewed model prices and aggregate task, stage and role totals. |
| [vertex.py](../runner/vertex.py) | Route a private Gemini stream to Vertex Express using a separate secret. |
| [tools.py](../runner/tools.py) | Serve constrained editor and test operations over MCP standard input/output. |
| [progress.py](../runner/progress.py) | Load the flow, validate task text, sanitize events and enforce retry budgets. |
| [publish.py](../runner/publish.py) | Validate configuration, base tree, paths, candidate and history. Use GitHub APIs to create or verify a matching branch and draft. |
| [action.yml](../runner/action.yml) | Declare the phase input and the candidate digest, publication and failed-test outputs. |
| [relay.mjs](../runner/relay.mjs) | Start the appropriate Python module, strip artifact credentials from its environment and upload live event batches. |
| [package.json](../runner/package.json) | Declare progress uploader dependencies. |
| [package-lock.json](../runner/package-lock.json) | Pin the dependency tree for reproducible installation with npm ci. |

## dashboard/ · Local viewer

| File | Responsibility |
| --- | --- |
| [__init__.py](../dashboard/__init__.py) | Viewer package marker. |
| [server.py](../dashboard/server.py) | Poll Actions, read event batches, serve one run on loopback and print terminal updates. |
| [index.html](../dashboard/index.html) | Provide the dashboard shell and accessible controls. |
| [app.js](../dashboard/app.js) | Render run stages, specialist handoffs, animated reactions and review conversations. |
| [style.css](../dashboard/style.css) | Responsive layout, focus, state indicators and reduced-motion rules. |
| [mascots.js](../dashboard/mascots.js) | Local WebGL 2 geometry, joint animation, pointer tracking and shared renderer. |
| [agents.png](../dashboard/agents.png) | Nine fallback poses for reduced motion, unsupported graphics and small icons. |

## install/ · Templates and their installed copies

| Edit this template | Installed location and purpose |
| --- | --- |
| [goose.yml](../install/goose.yml) | [.github/workflows/goose.yml](../../.github/workflows/goose.yml) handles dispatch, checkout, dependencies, artifacts and publishing. |
| [goose-tests.yml](../install/goose-tests.yml) | [.github/workflows/goose-tests.yml](../../.github/workflows/goose-tests.yml) checks Goose changes on pushes and pull requests. |
| [vscode-tasks.json](../install/vscode-tasks.json) | [.vscode/tasks.json](../../.vscode/tasks.json) exposes the four optional launcher shortcuts. |

Keep both workflow copies identical to their templates. Existing VS Code tasks can be merged manually. In Faker, [setup.py](../../setup.py) excludes Goose from distributions, [tox.ini](../../tox.ini) excludes development files from package manifest checks and [setup.cfg](../../setup.cfg) limits default pytest discovery to Faker’s tests. [Faker CI](../../.github/workflows/ci.yml) runs separately from Goose’s own tests.

## tests/ · Where to add regression coverage

| File | Coverage |
| --- | --- |
| [__init__.py](../tests/__init__.py) | Test package discovery. |
| [test_contracts.py](../tests/test_contracts.py) | Check stage agreements, reviewer criteria and routing templates. |
| [test_execution.py](../tests/test_execution.py) | Bug and feature scenarios for individual, team and PR workflows using controlled temporary repositories. |
| [test_review.py](../tests/test_review.py) | Mixed questions and changes, blocked checks and empty rounds. |
| [test_feedback.py](../tests/test_feedback.py) | Pagination, reviewer filtering, edited feedback and duplicate prevention. |
| [test_handoffs.py](../tests/test_handoffs.py) | Invalid responses, format correction and immediate safety stops. |
| [test_harness.py](../tests/test_harness.py) | CLI adapters, prompt escaping, error handling and custom flows. |
| [test_usage.py](../tests/test_usage.py) | Check streamed usage, cached input, reasoning, unknown rates, CLI metadata and partial totals. |
| [test_vertex.py](../tests/test_vertex.py) | Check key isolation, request routing, streaming and model rejection with a mock upstream. |
| [test_progress.py](../tests/test_progress.py) | Backoff, live batches, early job failure and publication retry. |
| [test_resume.py](../tests/test_resume.py) | Restored handoffs, clarifications, checkpoint validation and prompt limits. |
| [test_tools.py](../tests/test_tools.py) | Workspace access, test budgets, MCP and editing session outcomes. |
| [test_dashboard.mjs](../tests/test_dashboard.mjs) | Tool events, stage states, counts, ownership and feedback receipts. |
| [test_viewer.py](../tests/test_viewer.py) | Batch draining, redaction, bot history and verified diff selection. |

Run these checks from the repository root. They use local fixtures and do not publish a PR.

```bash
python3 -B -m unittest discover -s goose/tests -t .
node goose/tests/test_dashboard.mjs
python3 -B -m goose.runner.pipeline config
bash -n goose/run.sh
bash -n goose/setup.sh
cmp goose/install/goose.yml .github/workflows/goose.yml
cmp goose/install/goose-tests.yml .github/workflows/goose-tests.yml
```

[Guide](README.md) · [Next — Coordinated swarm](06-swarm.md)

### Swarm phase 1 · File ownership

[swarm.yml](../swarm.yml) limits specialist selection and consultation count and defines test ownership. [swarm.py](../runner/swarm.py) coordinates isolated workspaces. [test_swarm.py](../tests/test_swarm.py) verifies integration and tool boundaries.

### Swarm phase 2 · Coordination

[coordinate.md](../prompts/multiAgent/coordinate.md) assigns owners. [tester.md](../prompts/multiAgent/tester.md) guides regression work. [implementer.md](../prompts/multiAgent/implementer.md) guides production edits.

### Swarm phase 3 · Dispatch

[test_launcher.py](../tests/test_launcher.py) exercises the real launcher using temporary Git and GitHub stand-ins.

Review prompts in `reviewAddressAgent/` include group (reconcile feedback), edit and repair (target the review), change-review (independent diff gate) and verify (answer from actual checks). The shared implementation loop runs only after triage.

The multiAgent manager prompt picks a researcher, architect or test investigator (investigate). The gate prompt checks the proposal. The reviewer prompt checks the integrated diff. [contracts.py](../runner/contracts.py) selects prompt folders and validates the single-agent planning structure.
