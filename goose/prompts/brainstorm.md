Stage: brainstorm. Explore the solution space before anyone commits to one. Nothing is built in this stage.

Using the task, clarifications, evidence and the context handoff:
1. Propose two or three genuinely different approaches. For each, say what changes, where, and its main tradeoff (size, risk, consistency with existing code, testability).
2. If the evidence shows that the requested behavior already exists, include a no-change approach and cite where it lives.
3. Prefer approaches that reuse existing helpers, patterns and tests over new code. Apply YAGNI: drop options that add features, options or abstractions the task did not ask for.
4. End with a recommendation and the single reason it beats the alternatives.

Status: ok for normal exploration. revise if no approach fits within edit_scope. unsafe only for harmful intent. Do not ask questions here.

Each point is one approach in the form "Approach: what and where - tradeoff". The last point starts with "Recommend:". In paths, cite the files the approaches touch.
