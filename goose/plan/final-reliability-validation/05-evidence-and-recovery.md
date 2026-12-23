# Evidence, accounting and recovery

## Evidence locations

The private campaign folder is `p2-evidence/` alongside the development checkout on the evaluation machine. Keep it private. Each case name in [the ledger](04-ledger.md) maps to its local directory. Downloaded raw artifacts and original event streams were preserved before hosted retention elapsed. No credentials or dashboard access links are required to read this report. The temporary launcher logs contain private loopback URLs and must stay out of Git.

* `ledger.json` is the cumulative admission ledger. `requests.csv` and each case's `requests.json` retain request-level accounting. `reconcile.py` checks provider, model, identity, metering, pricing, duplicate IDs, work totals and candidate digest. `package.py` generates the report tables. The auth probe uses its direct response instead of a controller work receipt.
* `run.json`, `artifacts.json`, `events.ndjson`, `trace.json`, and the available goose-work, goose-candidate, goose-publish and goose-checkpoint JSON files preserve execution evidence. `collect.py` validates normal progress ranges and final markers. `timeline.py` groups role operations, timestamps, retries and stage transitions. Local controller fixture output is separate from these hosted traces.
* `<case>-snapshots.jsonl` stores sanitized polling samples for normal runs. The canonical markers count raw work and publication records. The visible list can be shorter because accounting observations are aggregated. Successful publication is confirmed separately through GitHub reads.
* `<case>-grade.json`, `<case>/own.json`, `<case>/candidate.diff`, stream and typing probe results cover available final code payloads. The hosted contract discards candidate files on some stops. A checkpoint digest, path list or tool log alone cannot reconstruct those candidates. For intermediate attempts only the emitted evidence was recoverable.
* The three exact input files are [spacing](https://github.com/Aman95495/goose-benchmarks/blob/3eab3b73832c717028e70a29f297dbfd0be3e56f/evaluation/small-ticket.md), [flags](https://github.com/Aman95495/goose-benchmarks/blob/3eab3b73832c717028e70a29f297dbfd0be3e56f/evaluation/bug-ticket.md) and [Choice](https://github.com/Aman95495/goose-benchmarks/blob/3eab3b73832c717028e70a29f297dbfd0be3e56f/evaluation/feature-ticket.md). Synthetic comments and fixture changes are in evaluation/prepare.py on the same revision. Private GitHub links require access.

## Operational interpretation

The normal route used goose/run.sh with the ticket file or --pr 12. Isolated runs used behaviour.yml with scenario, exact revision and remaining campaign microdollars. The ledger was reconciled between paid runs. Each job received its task limit or less than the remaining allowance. Normal launcher jobs had a fixed 600000 microUSD ceiling. This was below the original 800000 live review allocation. An admitted request may still overshoot. The ledger is supervised across jobs, with no cross-run lock for unrelated dispatches. Prices are local estimates at 0.75 / 0.075 / 3.75 USD per million uncached input / cached input / output tokens, including reported reasoning in output. Some observations omit cache or thinking breakdowns. There is no independent invoice comparison. GitHub minutes are separate.

The flag runs produced hash-matched isolated checkpoints. Calling recovery.advice with their actual measurement listings withheld resume instructions. The normal workflow requires its own attributed work and checkpoint artifacts. Passing new guidance to resume_input in a local replay discarded stale decisions and retained task, mode, base and clarifications. This did not create a new hosted execution. A PR review always refreshes the PR. It does not restore candidate files. The manager budget stop correctly withheld resume. The typed feature's successful repair was inside a run. Neither it nor a fresh review is checkpoint restoration.

## Local regression commands

Run from the appropriate repository root with cached Docker dependencies and a working local loopback interface.

```bash
GOOSE_LOCAL_DOCKER_TEST=1 python3 -B -m unittest discover -s goose/tests -t .
node goose/tests/test_dashboard.mjs
node --check goose/runner/relay.mjs
node --check goose/runner/batches.mjs
bash -n goose/run.sh
bash -n goose/setup.sh
python3 -B -m goose.runner.pipeline config
cmp goose/install/goose.yml .github/workflows/goose.yml
git diff --check
```

The development checks also compared the installed Goose tests workflow and parsed the workflow YAML and shell blocks. The integration preparation command was `python3 -B ../p2-evidence/verify.py` from the private checkout. Docker grading commands from p2-evidence used `python3 -B grade.py . CASE` and `python3 -B candidate_checks.py CASE`. The baseline was 161 tests, then 162 with admission, 163 with triage corrections and 164 with target validation. The last development and benchmark runs each passed 164 with zero skipped. JavaScript assertions and ten disposable fixture preparations passed. Negative fixtures intentionally print refused or unconfirmed outcomes.

Lost acknowledgement, partial reply writes, retry suppression, invalid checkpoint binding, and specialist failures rely on local deterministic checks where no live failure occurred. No destructive write fault was injected. No successful hosted resume, provider invoice, physical terminal session, or comprehensive organization-policy check was established.

### Actual read-only preflight against GitHub

From the private checkout on 2d9ed122, the recovery module was invoked directly with the normal workflow identity, controller and branch. Each command exited 1 and returned no binding. This module does not dispatch.

```bash
export GOOSE_EXPECTED_WORKFLOW=.github/workflows/goose.yml
export GOOSE_EXPECTED_SHA=$(git rev-parse HEAD)
export GOOSE_EXPECTED_REF=goose/p2-validation
python3 -B -m goose.runner.recovery Aman95495/goose-benchmarks RUN_ID </dev/null
```

| Source | Observed decision |
|---|---|
| 51241917778 | Check previously requested publication instead |
| 51249519889 | Budget stop unsupported for resume |
| 51244345149 | Generic source identity or integrity refusal. This run used behaviour.yml. |
| 51262959064 | Inspect remote replies and start a fresh round |

The dashboard final observations for all five normal runs matched the terminal outcomes, work accounting and event-batch ends. A completed state was sampled for each, including the ineligible stops. Work / publish watermarks were 204 / 1, 117 / absent, 37 / absent, 22 / 2 and 118 / 3 in launch order. This establishes live JSON transport and terminal reconciliation for those five cases, not pixel-level rendering or correctness under every outage.
