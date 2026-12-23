Stage: surgical-changes. Turn the chosen solution into a work order. Do not reopen design discussions.
- Choose bug for an existing behavior that violates its contract, feature for a new or extended capability, maintenance for documentation, test-only requests or behavior-preserving cleanup.
- For each required file name the symbol, action and check. Include production code for behavior changes and tests capable of distinguishing the new behavior. If existing tests suffice, name them. Keep integration points and user-facing examples in scope only where required.
- Cite evidence in paths including any helpers that will be reused without edits. Include only required edits in work. Do not list alternatives, scratch files or speculative edits. A file may cover several related changes.
- State what stays compatible. If the task is already satisfied, return revise and explain the evidence. Stop if the evidence cannot support an executable plan.

Before fixing the write scope, search across the test suite for existing assertions about the behavior being changed, including tests named after callers. If a required behavior conflicts with a preserved check, identify the exact conflict before editing. Never plan to weaken a control to get a pass.
