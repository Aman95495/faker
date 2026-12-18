# 01 · What we are building

A developer should be able to describe a maintenance task, close the editor and return to a reviewable change with evidence. GitHub Actions supplies a temporary machine. A model helps plan, edit and review. The runner controls which files can change, runs checks and publishes a draft. A person decides whether to merge.

![Local launcher, work job, publisher and progress channel](01-system.svg)

## How we got here

| Milestone | Question it answered | Evidence |
| --- | --- | --- |
| GitHub connection | Can we create and clean up a draft in our fork? | [First demo](https://github.com/Aman95495/faker/pull/1) |
| Cloud runner | Can a local command start a hosted checkout? | [Manual smoke test](https://github.com/Aman95495/faker/pull/2) |
| Read-only Goose | Can a task from VS Code reach Gemini and return a checkable answer about Faker tests? | [Prompted run](https://github.com/Aman95495/faker/actions/runs/48237984789) |
| Staged planning | Can separate calls carry a plan through review and baseline tests? | [Seven-stage run](https://github.com/Aman95495/faker/actions/runs/48244549601) |
| Controlled editing | Can reviewed changes become drafts after testing? | [Seeding draft](https://github.com/Aman95495/faker/pull/7) |
| Portable runner | Can one folder and one command describe a different project? | [Portable implementation](https://github.com/Aman95495/faker/pull/8) |
| Recovery and visibility | Can a developer see progress and recover from malformed answers? | [Validation changes](https://github.com/Aman95495/faker/pull/10) and [dashboard and runner changes](https://github.com/Aman95495/faker/pull/11) |

Early demos used fixed tasks and narrow excerpts. The merged design accepts text, files and clarifications. It uses a series of model calls and gives workspace tools to the editing and repair sessions. “Single agent” in this guide means one coordinated sequence with one editing workspace. Each stage gets its own conversation.

## What success looks like

Consider a request to document how Faker normalizes a hyphenated locale. The [historical run](https://github.com/Aman95495/faker/actions/runs/48727298747) tested a candidate and published [draft #12](https://github.com/Aman95495/faker/pull/12). The example showed the requested conversion, but it split an existing list of sample output. Tests passed because they did not check the example’s placement.

That run used an earlier editor design. It demonstrates publication and a review gap. For a documentation task, read the surrounding section and render it. For a behavior fix, reproduce the bug before the change and prove the fix with a regression test. Measure these separately from whether the job completed.

[Guide](README.md) · [Next — Run a task](02-usage.md)
