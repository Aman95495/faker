# 14 · P0 operational delivery report

**Scope** · Working tree on `goose/workflow-redesign` based on `168476444571cc2fd833ad07a87dc6af1b5a9823`, including the pre-existing uncommitted redesign. [Specification](operational-completeness/README.md). No changes committed or pushed. No remote writes, dispatches, model calls, account or permission changes. The implementation is local.

## Acceptance

| Milestone | Verdict for the requested offline scope | Evidence |
|---|---|---|
| P0.1 | Complete | All three controller paths produce versioned work evidence. A single Python resolver projects it for the job, observer, terminal, fallback and browser. Lost acknowledgement tests enforce a single POST. |
| P0.2 | Complete | Independent GitHub reads drive confirmations. Stateful fixtures exercised lost acknowledgements, existing objects, conflicting content, absent receipts and partial replies. A successful job or a discovered link cannot confer delivery. |
| P0.3 | Complete | Recovery requires validated evidence from the stopped attempt and no unresolved publication. Fixtures cover local advice, rechecking at dispatch, runner download, replaced proof, missing and expired evidence, replan, mixed failures and question persistence. |

These verdicts concern implemented P0 behavior under controlled conditions. They do not certify a live deployment. The acceptance evidence comes from controller integration, independent test containers, phase files, mocked GitHub and ZIP transport, and presentation checks. No single hosted execution exercised this complete chain.

## Control and evidence flow

```mermaid
flowchart TD
  L[Launcher preflight and correlation] -->|one POST| A[Actions run and attempt]
  A --> W[Single, swarm or review controller]
  W --> S[Work summary]
  W -->|eligible candidate| P[Separate trusted publisher]
  S --> P
  P --> G[Remote writes followed by reads]
  G --> D[Delivery receipt per effect]
  W -->|safe stop| C[Attempt-bound checkpoint]
  S & D & A --> R[Python outcome resolver]
  S & C --> E[Eligibility and restore policy]
  E --> R
  R --> V[Terminal, fallback and read-only dashboard]
  E -->|manual command and repeated validation| L
```

The work and publish records use schema version 1, with a 32,000-byte limit. Identity combines repository, workflow path, run ID, attempt and controller SHA. The work record adds actual project base, mode, optional PR, last stage and model role, reason, verification, artifact digest, checkpoint reference and expected effects. The delivery record binds the same identity, tested revision and digest to effect states and observed revision. The existing final candidate digest is still checked independently against the actual file map. Neither summaries nor model messages grant publication permissions.

`goose-work-ATTEMPT`, `goose-publish-ATTEMPT` and `goose-checkpoint-ATTEMPT` request seven days of retention. These small records travel separately from best-effort progress. The candidate retains its existing one-day lifetime. Job summaries describe the evidence available at each boundary. A work summary can say publication is pending. Only the observer sees the eventual Actions conclusion. Missing, mismatched or unreadable records never authorize success.

A verified draft with failing checks stays unsuccessful. A verified empty review is a successful no-op. Three example reply states after an interruption are confirmed, unknown and unattempted. The confirmed commit and reply remain visible and the operator must inspect GitHub before starting another round. Pending replies still require follow-up. The ordinary task launcher remains the only dispatch path added to the local experience. No automatic merge, thread resolution or resume was introduced.

## What changed

| ID | Disposition | Files and mechanism |
|---|---|---|
| L1 | Fixed within P0 | [outcome.py](../runner/outcome.py) validates phase evidence and resolves independent execution, verification, delivery, observation and recovery fields. [progress.py](../runner/progress.py), [pipeline.py](../runner/pipeline.py) and [review.py](../runner/review.py) supply controller facts. [server.py](../dashboard/server.py), [app.js](../dashboard/app.js) and [style.css](../dashboard/style.css) present the shared result. A new attempt resets observer state. |
| L2 | Fixed within P0 | [run.sh](../run.sh) generates a random 128-bit submission identifier. The [template](../install/goose.yml) and [installed workflow](../../.github/workflows/goose.yml) carry it in the run name. The observer searches up to three times over the latest 100 dispatches per read. It requires one exact match including workflow, event, repo, branch and SHA. Otherwise the operator sees an unconfirmed dispatch and Actions link. |
| O4 | Fixed | [tools.py](../runner/tools.py) turns failed calls into allowlisted tool names and fixed refusal categories before action history, persistence and events. |
| D1 | Fixed within P0 | [publish.py](../runner/publish.py) checks candidate bytes, identity, verdict and Git trees, then independently verifies the commit, named ref, matching draft and target revision. It retains links when subsequent checks fail. An unidentified unattached commit after a timeout remains unknown. |
| D2 | Fixed within P0 | [feedback.py](../runner/feedback.py) fingerprints complete PR metadata alongside the existing versioned items. [update.py](../runner/update.py) retains head guards and independently reads bot replies in their actual channel, checking parent where applicable, exact body including run and key, ID and link. The observer distinguishes earlier matching replies from newly confirmed ones. |
| R1 | Fixed | [pipeline.py](../runner/pipeline.py) derives diagnostic labels and capacity from check_names(settings). Invalid maps are discarded with a diagnostic. Old verification is never credited to new bytes. |
| R2 | Fixed | The manager route records the safe question and originating model role. An unsafe or missing required question withholds the checkpoint. |
| R3 | Fixed within P0 | [recovery.py](../runner/recovery.py) checks source and attempt, artifact metadata, download, hash, schema, questions, answer allowance, prior attempts and delivery. Launcher binds the next dispatch to attempt, artifact ID and digest. Runner rechecks before handing the verified file to the model job. Save errors are secondary. |

### Recovery semantics

Version 4 binds the checkpoint to the run. Older unattributed checkpoints do not qualify for automated advice. The low-level reader can still parse earlier formats. Guidance or changed control inputs invalidate decisions. A compatible single run revalidates the prefix against current evidence. Swarm investigates again. A new run gets a fresh checkout, discarded candidate files, fresh verification and a new allowance. Prior unknown usage remains unknown. The command uses the actual run ID. A needed answer is supplied via the existing answer-file syntax. PR work uses a fresh manually initiated round after inspection.

## Validation

Commands ran from the Faker repository root. The Python fixtures create disposable repositories. The real workspace HEAD stayed unchanged.

```bash
python3 -B -m unittest discover -s goose/tests -t .
GOOSE_LOCAL_DOCKER_TEST=1 python3 -B -m unittest goose.tests.test_delivery.Delivery.test_preserved_controls_catch_weakened_candidate_tests goose.tests.test_delivery.Delivery.test_all_controllers_with_independent_container_checks
node goose/tests/test_dashboard.mjs
node --check goose/runner/relay.mjs
python3 -B -m goose.runner.pipeline config
bash -n goose/run.sh
bash -n goose/setup.sh
cmp goose/install/goose.yml .github/workflows/goose.yml
cmp goose/install/goose-tests.yml .github/workflows/goose-tests.yml
git diff --check
ruby -ryaml -e 'w=YAML.load_file("goose/install/goose.yml"); abort unless w["jobs"].keys==%w[work publish]; w["jobs"].each_value{|j| j["steps"].each{|s| abort unless !s["run"] || system("bash","-n","-c",s["run"])}}; puts "workflow and shell blocks valid"'
```

- Python 3.15.2 discovery ran **142**, with **140 passed, 0 failed, 2 skipped**. Both opt-in cases passed separately on cached python:3.12-slim. **142 distinct Python tests passed across the two invocations.** The Node assertions, syntax, configuration, YAML parsing, embedded shell blocks, template equality and whitespace checks passed. Local socket and Docker permissions were necessary. The initial sandbox denied local test binds.
- [test_outcome.py](../tests/test_outcome.py) covers verdicts, malformed links between records, ZIP readback, terminal output, observation ordering, no-op versus missing evidence, checkpoint validation, entry points and rejection of tampered bytes before remote access. [test_dashboard.mjs](../tests/test_dashboard.mjs) checks terminal projection even with a late active event. [test_launcher.py](../tests/test_launcher.py) exercises lost acknowledgement and missing resume proof.
- [test_progress.py](../tests/test_progress.py) checks a lost draft response with and without a matching PR. [test_feedback.py](../tests/test_feedback.py) uses independently read bot comments and a partial review mutation fixture. The latter isolates reply sequencing by substituting commit validation. Separate tests exercise real tree comparison. [test_tools.py](../tests/test_tools.py) checks the denied-name canary in events and saved action state.
- [test_delivery.py](../tests/test_delivery.py) exercises the manager question and all three controllers with controlled model responses and real network-disabled Docker checks. A weakened candidate test passed while the preserved original failed. Both passed after correction. [test_resume.py](../tests/test_resume.py) declares the check used by its feedback fixture. The initial direct clarification fixture exposed a missing action field, now normalized to clarify. No remaining offline regression observed.

## Limits and rollout risks

- Dispatch correlation supports discovery. A manual second invocation still creates a separate submission. Remote indexing, actual artifact ZIP metadata, organization permissions and live bot identity were not tested. A failed-jobs-only rerun without matching current-attempt work evidence cannot claim the previous attempt's result.
- GitHub writes cannot be atomic. No operation retries an uncertain mutation blindly. The publisher limits API time to a 200-second window inside the five-minute job. Abrupt runner loss before summary upload can leave effects unknown. Independent reads are point-in-time evidence. Late edits, closures or deletions can change current state.
- Legacy checkpoints, more than ten source attempts or missing older attempt evidence fail closed. Guidance reflects the last successful observation. Dispatch and runner validation can reject a checkpoint that has since expired or been superseded. A blocked recovery never recreates candidate files.
- P1 event completeness, manager edit counters, richer retry telemetry and usage enforcement remain deferred. Event coverage can remain unconfirmed even when delivery is established. No cumulative spending guarantee. P2 live cloud verification, real-provider behavior and real GitHub delivery remain outside this change.
