# 10 · Workflow redesign and evaluation checklist

The objective is to measure whether orchestration improves a free Gemini model on substantial maintenance tasks. Freeze the baseline at `a75f715d42673a24b26e0ee12a3a820ba7955d4e`. Never use a newer runner in a baseline trial.

## Evaluation
- [x] Preserve the old runner by immutable commit.
- [ ] Select historical bugs with 100–300 changed source lines and similarly substantial features or extensions. Record production, test and other churn separately. Do not reward verbose patches.
- [ ] Pin pre-fix revisions and reproduce each failure. Verify hidden checks pass on the human solution. Exclude future history, solution discussions, human patches and held-out tests from the agent workspace.
- [ ] Run baseline and revised single and swarm workflows on identical inputs. Record results, failures, test quality, scope, interventions, duration, attempts, calls and available usage data. Preserve unseen cases.
- [ ] Compare a stronger model only after separate approval. Never enable billing.

## Implementation
- [ ] Stage-specific inputs and validated outputs, evidence, requirement tracking and checkpoint compatibility.
- [ ] Separate singleAgent, multiAgent and reviewAddressAgent prompts and contracts.
- [ ] Dedicated review workflow with grouped feedback, explanation, verification, bounded editing, clarification, disagreement, evidence-backed replies and outstanding work tracking.
- [ ] Manager-selected specialists with isolated assignments, read/write/test policy, private worker contexts, manager memory and bounded calls. Keep independent review and tests mandatory.
- [ ] Human-readable event timeline, comments, instructions, decisions, file and line changes, test results, dynamic specialist assignments and optional raw data.
- [ ] Verify permissions, failure handling, setup, package checks, documentation, browser interactions and CI. Commit tested phases locally before publishing.

## Running record
A green test suite does not prove issue resolution. Report blocked and failed runs, including missing telemetry, separately from successful trials.
