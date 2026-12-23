# Release and controls · 23 December 2026

## Reproduction boundary

Development started on `goose/workflow-redesign` at 168476444571cc2fd833ad07a87dc6af1b5a9823. The existing local commits and reviewed P0/P1 changes were preserved. Historical reports, private traces, screenshots and scratch assets stayed outside the public release. The development push included these commits.

| Revision | Purpose |
|---|---|
| 9ce14df56d60ec69773fa6ed3e6d229eaa90f33d | P0/P1 runtime, installed and source workflows, tests |
| cd9196fa2d5c25ae5ebe78d8e312353374e0fef5 | Delivery and planning documentation |
| faf9bf85fb372ae81c9300b27d29c13b52d58180 | Per-request Vertex forecast and admission regression |

The existing private benchmark main revision 31cb370f1ea3baf68d3c5d368926902af25a9e8b remains the historical reference. The private integration branch is `goose/p2-validation`.

* 0881d89a69edb134b8a78d1be7d877b36d883a34 updated the isolated controller, release manifest and preparation script. The job checks repository, private visibility, ref, exact revision and first attempt. The temporary project is a Git snapshot. Its actual HEAD, including the synthetic review commit when applicable, supplies GOOSE_TESTED_BASE. Inline fixtures use discussion_r. A read-only job collects measurements without a publisher.
* 3eab3b73832c717028e70a29f297dbfd0be3e56f installed the normal path with the prompt project at the root. The launcher, installed workflow, template and publisher are deliberately restricted to the private integration branch for this exercise. This measures the CLI, relay, work and delivery paths with different branch routing from the default installation. The synthetic job and the normal job are different experiments.

Only the approved private identity goose/vertex-express/gemini-3.8-flash/GOOGLE_API_KEY is used. The private secret stays in the hosted model step. Pacing is 40 seconds at the session boundary. The authentication probe returned HTTP 200 and the expected model version with two input and one output token. A forecast treats serialized input bytes as uncached tokens and reserves the output limit at configured rates. This is a conservative estimate, not a provider guarantee. Accounting uses observations and rounds up to microdollars per request for subsequent admission. A missing price or unreconciled observation stops additional paid work. No invoice data was available.

## Grading before evaluating candidates

The historical Click checkout was restored from upstream Git objects. Only the private benchmark runs agents. The first parents below supplied the original snapshots. Later tests, reference implementations and external probes stay outside the editable project. The normal repository also holds public baseline snapshots under evaluation. Model file tools allow the configured project paths. Independent controls run outside the hosted runner.

| Ticket under evaluation/ | Original Click | Human change | Original / human own suites passed | Original fails later suite | Human fails original | Probes original → human |
|---|---|---|---:|---:|---:|---|
| small-ticket.md | 5f86603a84e12bdec1584c15c9f982740e613c45 | 8533c966b84783718e74286aa7b098f3ff1e9221 | 1302 / 1302 | 1 | 0 | 2 → 8 of 8 |
| bug-ticket.md | 5c1239b0116b66492cdd0848144ab3c78a04495a | 565f36d5bc4a15d304337b749e113fb4477b1843 | 739 / 871 | 64 | 5 | 5 → 9 of 9 |
| feature-ticket.md | 8a47580a00f3404e7071b9ecfec3692a1e18309f | 4ece17a107d7b2e8bc3bd14356c2b53038fe41cf | 626 / 629 | 6 | 3 | 4 → 8 of 8 |

Each own suite had 21 skips and one expected failure. Tests supplied by a candidate cannot replace either independent suite. For environment flags the human implementation conflicts with historical activation and default expectations. For Choice the historical metavar, error and metadata expectations differ. Keep those failures visible and assess ticket requirements separately. No failing control is converted to a pass. For spacing, streams.py checks the last character sent to the input function separately from stderr. The original scores 2/8 and reference 8/8. This simulates interactive input and does not establish every physical terminal's behaviour.

Offline grading used the prior controls.py, small_matrix.py, review_base.py, grade.py, small.py, streams.py and Run10 probes with local paths relocated. The cached quality10 Docker image ID is sha256:357bc43276823c5873f6939a50e8709c351f869121cbba1f0153a2fc62c9a628. Grading uses a read-only mount, no network, a non-root user and independent copies with candidate source only. Baseline mypy and Ruff lint passed. Ruff formatting found existing differences in feature src/click/core.py, tests/test_arguments.py and tests/test_utils.py. Earlier snapshots passed formatting.

## Negative and historical controls

* gates.py demonstrated why independent grading matters. A vacuous replacement test and a broken dependent caller were caught by preserved checks. A signed-input defect passed configured gates and failed the external check. The corrected fixture passed both. An incorrect digest was rejected.
* channels.py showed denied paths and synthetic sensitive contents absent from event logs for readers and editors. A permitted filename containing synthetic sensitive data remained discoverable by name while its contents were refused. Path permission and content filtering are distinct.
* replay.py reproduced the previous draft 11 result with 6/6 checks, zero differences on 420 plain-text cases and 1598 original / 1600 candidate passes. This is a historical check only.
* Ten offline preparations checked the Git trees, profile selection, tested revision and synthetic review metadata. The benchmark test suite initially had five failures and nine errors from assumptions about the sample remote, Faker path grants and unmetered synthetic sessions. The fixture corrections use an allowed test path, the pinned test remote for the integration copy and explicit call/time limits for parser fixtures without billing metadata. Paid runtime controls remain enabled.
