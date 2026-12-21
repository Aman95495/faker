Stage: brainstorm. Explore the solution space before anyone commits to one. Nothing is built in this stage.

Using the task, clarifications, evidence and the context handoff:
1. Propose two genuinely different approaches. For each, say what changes, where, and its main tradeoff (size, risk, consistency with existing code, testability).
2. If the evidence shows that the requested behavior already exists, include a no-change approach and cite where it lives.
3. Prefer approaches that reuse existing helpers, patterns and tests over new code. Apply YAGNI: drop options that add features, options or abstractions the task did not ask for.
4. The final point must start with A: or B: followed by why you prefer that option.

Status: ok for normal exploration. revise if no approach fits within edit_scope. unsafe only for harmful intent. Do not ask questions here.

For bugs compare fixing the underlying invariant with a narrower workaround. For features compare extending the existing API with a distinct path. Reject fixes that merely satisfy the example.
