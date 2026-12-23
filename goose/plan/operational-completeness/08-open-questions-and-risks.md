# 08 · Decisions before implementation

[Index](README.md) · [Prior evaluation limitations](../2026-12-22-behaviour/09-readiness.md)

## Product choices

| Decision | Recommended default and reason | Alternative and consequence |
|---|---|---|
| What does successful completion mean? | A verified matching draft or completed review effects, including a proven empty round. Keep human acceptance explicit. An intentionally failing draft remains unsuccessful. | Suppressing all failing drafts simplifies delivery but removes existing reviewable evidence. Changing this policy needs agreement. |
| What happens after an uncertain write? | Stop new writes and show confirmed, pending and unknown objects. Reconcile by bounded reads. A person reviews anything still ambiguous. | Automatic resubmission can duplicate comments or create a fresh branch. No atomic remote guarantee is established. |
| Which old checkpoints qualify? | Preserve compatible evidence when source and attempt are provable. Otherwise explain the uncertainty and withhold the command. Require fresh investigation after changes to guidance or relevant policy. | Accepting a run ID alone helps older sessions but can select a checkpoint from an earlier attempt. |
| Who authorizes additional spend? | Keep current session admission semantics clearly labelled. Disclose a new run allowance and prior unknown amounts. Require explicit budget authority for additional spend. | A cumulative task cap across resumes requires trusted lineage records and enforceable request bounds. A hard guarantee may exclude adapters that expose session totals only. |
| How should mixed PR feedback behave? | Preserve conservative grouped editing. Send only supported replies, mark pending items as pending and show the exact blocking decision. Keep human-triggered rounds. | Acting on independent edits despite an unresolved decision changes current batch semantics and requires a separate product decision. |
| How long should the observer wait? | Use bounded final reconciliation shared by both clients. Start with the existing watcher drain window as a test parameter. Show unconfirmed effects and the run URL at expiry. | Longer waits may recover late artifacts but cost API calls and delay terminal exit. Choose the final value from hosted measurements. |

## Unresolved operational risks

- **Remote identity and timing.** Confirm run-name correlation, indexing delay, failed-job rerun behavior and artifact accessibility under actual GitHub permissions. A correlation token supports discovery only. Two deliberate submissions remain distinct.
- **Evidence after interruption.** A process killed before upload cannot guarantee a final record. Missing receipt data must reduce confidence. GitHub may expose some effects without enough evidence to attribute them safely.
- **Privacy.** Retain existing data access boundaries. A summary should contain identifiers, bounded safe reasons and counts. Avoid bodies, model transcripts and provider credentials. Confirm artifact readers and expiry under the actual organization policy.
- **Permission reality.** Local checks cannot establish effective organization token grants, bot identity across installation types, branch protection, API quotas or the result of a live concurrent update. Use a disposable authorized target for those claims.
- **Cost.** Provider invoice treatment of interrupted calls, exact live rate schedule and total private runner costs are unknown. The checked-in formula is evidence of a calculation only. An expired prior summary makes cumulative spend incomplete.
- **Judgment.** The earlier real trials did not demonstrate successful specialist coordination or normal live publication. A model can still decline an ambiguous suggestion or approve work missing an untested invariant. Keep those observations separate from operational correctness.

## Approval boundary

The next decision is whether to accept the outcome table, conservative replay policy and spending semantics before implementing P0.1. Planning does not authorize code changes, remote operations or paid trials. No browser tooling, application hosting, additional engineering stages, new agents, concurrent specialists or new modes belong in this milestone.
