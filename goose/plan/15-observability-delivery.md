# 15 · P1 observability and accounting

Local implementation on `goose/workflow-redesign` at `168476444571cc2fd833ad07a87dc6af1b5a9823` plus the existing working tree. The [P0 report](14-operational-delivery.md) describes the underlying execution and delivery receipts. The [operator guide](04-operations.md) explains the counters.

**P1.1 and P1.2 meet the offline acceptance criteria.** Controlled P2 validation is the next step. This is not a production certification. Nothing was dispatched, published, committed or pushed. The tests use local Git fixtures, fake upstream providers, pure Node logic and isolated checks. They do not establish real artifact availability, model behavior or billing.

## Evidence flow

```mermaid
flowchart TD
  C[Single, team or PR controller] --> A[Shared Agent per work run]
  A --> B[Session admission after pacing]
  B --> H[CLI harness]
  H --> V[Vertex bridge admission per visible request]
  H --> T[Scoped workspace operations]
  H -->|other adapters| U[CLI session measurement]
  V --> M[Normalized usage]
  U --> M
  M --> A
  M --> W[Attempt totals in work record]
  T --> E[Redacted events]
  C --> E
  M --> E
  E --> R[Numbered phase batches]
  R --> O[Watcher deduplication and history coverage]
  W --> O
  W --> P[P0 resolver]
  D[Delivery receipts and Actions state] --> P
  P --> F[Terminal and local dashboard]
  O --> F
```

The watcher compares totals, never adds the summary to observations. Activity coverage describes what reached the observer. The P0 resolver still decides delivery, verification and recovery from independent evidence.

## P1.1

| Finding | Offline disposition | Root cause and correction |
|---|---|---|
| O1 | Fixed | The presentation classified stages before counting writes. [tools.py](../runner/tools.py) records operation ID, actor, class and result at the MCP boundary. [pipeline.py](../runner/pipeline.py) reports the collected file count relative to base. [app.js](../dashboard/app.js) counts completed writes in every stage. Three successful replacements can leave zero net changes. A successful save does not prove a syntax or test pass. |
| O2 | Fixed | Status and receipt labels obscured the chosen action. [review.py](../runner/review.py) identifies eligible feedback before triage. The card joins a version key with its P0 effect, keeping decision, pending status and reply confirmation independent. Legacy items use the available thread identifier. |
| O5 | Fixed | Upload attempts previously doubled as sequence numbers with no tail evidence. [batches.mjs](../runner/batches.mjs) and [relay.mjs](../runner/relay.mjs) keep the byte cursor and confirmed count until acknowledgement. Each ZIP begins with first position, count and final flag. Retransmission can use a different immutable artifact name. [server.py](../dashboard/server.py) checks continuity per phase and attempt, rejects conflicts, counts before trimming and labels ambiguous history. |
| W1 | Fixed | Successful files could mask an interrupted owner. [swarm.py](../runner/swarm.py) retains assignments and owner results. A missing or interrupted writer blocks successful integration. Direct manager work, read-only consultations, collection errors and subsequent checks are separate. This conservative stop can leave otherwise useful work unpublished. |
| W2 | Fixed for evidence | Confidence could obscure the rationale and unresolved items. Triage preserves paths, points, assessment and actual disposition, with unresolved requests still pending. No automatic conflict adjudication, merge or thread resolution. A confident but incorrect model decision remains possible. |

The viewer retains 400 ordinary events plus bounded review, team, error and activity summaries. History can be current, stale, incomplete, unavailable or complete. A quiet interval of 90 seconds marks old progress. A running snapshot more than 18 seconds past its successful poll signals observer delay. Unavailable downloads get bounded attempts. Arrival of a terminal status without a complete phase range cannot establish complete coverage. Older progress lacks a final marker. The historical three-edit trace is readable with the legacy parser but cannot prove operation identity. Hard termination before upload can lose details permanently.

## P1.2

| Finding | Offline disposition | Root cause and correction |
|---|---|---|
| U1 | Fixed for available measurements | Provider shapes differed and a missing sample could disappear on exception. [usage.py](../runner/usage.py) normalizes allowlisted numeric fields, identity, time, level, quality and pricing basis. [agents.py](../runner/agents.py) records observations before output and supplies an unavailable record when no sample arrives. Reprocessing the same ID does not charge twice. [outcome.py](../runner/outcome.py) validates optional attempt totals and parent references without making them publication authority. |
| U2 | Fixed for admission | The old check ran only at the session boundary and combined missing and exhausted amounts. Admission checks time, calls and required measurements before waits and after pacing. [vertex.py](../runner/vertex.py) serializes visible requests with their final measurements and checks before forwarding more. A required unknown blocks work with a distinct reason. An overshoot stays visible. Resume has a fresh allowance, with prior usage excluded. |
| O3 | Fixed for model retries | A scheduled wait was counted as an actual retry. [progress.py](../runner/progress.py) records considered, scheduled, admitted, started, completed, suppressed and failed events. Model starts are counted at the harness launch boundary. A suppressed retry preserves the earlier trigger. Existing retry counts, format correction and repair limits remain unchanged. |

**Accounting limits.** A counted start proves a harness launch attempt, not acceptance by a provider. Vertex observations are per visible stream. Other CLIs can perform multiple internal requests per session. Session fallback observations do not prove that a provider received work. Missing optional token dimensions remain absent. A valid total can be known without a complete breakdown. The checked-in Vertex rate formula produces an estimate. Claude can report a CLI cost. No supported adapter establishes a settled invoice. Internal sums use integer nanodollars, and admission rounds costs up per observation to microdollars. A zero subtotal with no measured records is unavailable. An interrupted operation may have consumed more than was reported. Prior unknown spending cannot be reconstructed. No cross-run hard limit or permission change was introduced.

## Validation on the final tree

Run from the Faker root. Discovery ran **161 tests in 16.100 seconds**, 159 passed, 0 failed and two Docker opt-ins skipped. Both opt-ins passed separately in 3.975 seconds, giving **161 distinct Python tests passed**. The sandbox initially denied loopback binds. The approved offline rerun used a local HTTP fixture. Docker used the cached Python image and disabled container networking.

```bash
python3 -B -m unittest discover -s goose/tests -t .
GOOSE_LOCAL_DOCKER_TEST=1 python3 -B -m unittest goose.tests.test_delivery.Delivery.test_preserved_controls_catch_weakened_candidate_tests goose.tests.test_delivery.Delivery.test_all_controllers_with_independent_container_checks
git diff --check
node goose/tests/test_dashboard.mjs
node --check goose/runner/relay.mjs
node --check goose/runner/batches.mjs
python3 -B -m goose.runner.pipeline config
bash -n goose/run.sh
bash -n goose/setup.sh
cmp goose/install/goose.yml .github/workflows/goose.yml
cmp goose/install/goose-tests.yml .github/workflows/goose-tests.yml
ruby -ryaml -e 'w=YAML.load_file("goose/install/goose.yml"); abort unless w["jobs"].keys==%w[work publish]; w["jobs"].each_value{|j| j["steps"].each{|s| abort unless !s["run"] || system("bash","-n","-c",s["run"])}}; puts "workflow and shell blocks valid"'
```

Node assertions, syntax checks, configuration validation, both installed-template comparisons, YAML job checks, embedded shell syntax and whitespace all passed. The Node upload warning is deliberately induced. The first Docker control failure is the expected rejection of a weakened test. The corrected candidate passes both checks.

- [test_observation.py](../tests/test_observation.py) covers 420 events in 21 batches, missing tails, stale events, repeated ZIPs, expired and inaccessible artifacts, interrupted ownership and receipt independence. A malformed optional draft-preview response initially interrupted the observer. The final fixture verifies that this no longer happens.
- [test_dashboard.mjs](../tests/test_dashboard.mjs), [test_tools.py](../tests/test_tools.py) and [test_review.py](../tests/test_review.py) cover manager replacements and reversal, tool refusals, owner identity, decision evidence, receipt independence and lost upload acknowledgement. A separate local replay of archived run 51008671620 returned **3 edits**, formerly zero. The temporary archive is not a repository dependency.
- [test_accounting.py](../tests/test_accounting.py) exercises malformed, missing, partial and duplicate measurements, reported zero cost, unpriced usage, interrupted finalization, per-attempt isolation, retry failure and suppression. The loopback fixture consumed 6 then 7 tokens against 12, disclosed the overrun and blocked request three. A recipe failure produced no retry start.
- Discovery includes the P0 outcome, delivery, launcher, feedback, resume and publication fixtures. The Docker integration exercised all three controllers and original-test preservation. No browser, paid model, real GitHub or hosted transport test ran.

## P2 decision

Proceed only to controlled validation under separate authorization. Compare a real work receipt with provider measurements and downloaded phase ranges. Verify dashboard and terminal outcomes against actual GitHub receipts. Stop on an unexplained accounting difference, a forwarded request after admission refusal, a missing actor attributed as success, or a delivery claim without corresponding evidence. Keep model judgment and task correctness as separate evaluation questions.
