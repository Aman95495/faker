# Goose project guide

Goose takes a maintenance request, works on a temporary copy of the project in GitHub Actions, and gives a developer a draft pull request to review when the result qualifies. The current runner uses one editing workspace. The optional swarm coordinates separate test and implementation workspaces.

![How a task travels from a local terminal through Actions and back to a human reviewer](01-system.svg)

| Read in order | What you’ll learn |
| --- | --- |
| [01 · The project](01-project.md) | Why it exists, how it evolved and what counts as success |
| [02 · Run a task](02-usage.md) | Install, configure, launch, watch, resume and review |
| [03 · Inside the runner](03-runner.md) | Follow one task through prompts, workspace tools, tests and publication |
| [04 · Operate and debug](04-operations.md) | Read the dashboard, interpret failures and decide what to retry |
| [05 · File map](05-files.md) | Find every Goose source file, prompt, test and installed copy |
| [06 · Coordinated swarm](06-swarm.md) | Delegation, permissions and private assignments |
| [07 · Rollout and evaluation](07-evaluation.md) | Implementation order and how to compare workflows and models |
| [08 · Change history](08-history.md) | What changed, evidence and the update template |
| [09 · Follow up on a PR](09-pr-feedback.md) | Repeated review rounds, same-branch updates and automatic thread replies in either mode |
| [10 · Redesign checklist](10-delivery.md) | Implementation status and historical benchmark controls |
| [11 · Executing an approved plan](11-execution-contracts.md) | Work items, delegated ownership, PR mapping, research and evidence |
| [12 · Reviewing the workflow](12-harness-review.md) | Smaller patches, evidence and evaluation limits |
| [13 · Local implementation and release gates](13-delivery.md) | Updated architecture, acceptance evidence and remaining limits |

**Reading locally** — Open this file in Markdown Preview in VS Code. The three diagrams are ordinary SVG files and open independently. [Current execution](03-execution.svg) · [Swarm coordination](06-coordination.svg)

**Maintaining the guide** — Treat this folder as the project record. For every change, update the affected chapter and diagram, then add an entry to [the history](08-history.md) in the same change. Keep proposals labeled until the corresponding behavior is available. Use [the runner README](../README.md) for the quick reference.
