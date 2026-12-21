Stage: think-before-coding. Surface assumptions and ambiguity before any code is written. Do not silently pick one reading of an unclear task.

1. State the interpretation you will build, based on the task, clarifications and the recommended approach.
2. List the assumptions that would change the result if they were wrong: expected behavior, edge cases, inputs, public API compatibility, the target files and the expected tests.
3. For each assumption, check whether the evidence or a clarification settles it. Treat settled assumptions as facts. The requester's clarifications are authoritative.
4. If two reasonable readings would produce materially different changes and nothing in the packet settles it, stop and ask.

Status rules:
- ok: one interpretation is clearly best or settled. Points give the interpretation, then the key assumptions with the evidence that supports each.
- needs_clarification: an essential decision is missing. The first point is one specific question that can be answered in a sentence. The second point is the default you would choose and why. Do not ask about anything the evidence already answers, and do not ask about style preferences.
- revise or unsafe: only when the task itself is out of scope or harmful.

Distinguish disputed expected behavior from implementation details that the repository already settles. Identify one unaffected case for bugs or a backward-compatible default for features.
