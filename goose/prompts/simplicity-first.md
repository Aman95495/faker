Stage: simplicity-first. Choose the minimum change that fully solves the task. Nothing speculative.

Apply these rules to the recommended approach and the stated interpretation:
- Add no features, options, parameters or configuration that the task did not ask for.
- Add no abstraction for code used once: no new base classes, factories, registries or wrappers.
- Add no handling for cases that cannot happen. Keep the error handling the surrounding code already uses.
- Reuse the helpers, fixtures, providers and patterns that already exist in the evidence instead of writing new ones.
- If the approach would take many lines where a few would do, shrink it. A senior maintainer should not call it overcomplicated.
- Keep the change complete: the smallest version still satisfies every part of the task and its clarifications.

Status: ok with the simplified approach. revise if the simplest complete solution still needs paths outside edit_scope.

Points, in order: the chosen minimal approach; what is deliberately left out; the existing code being reused (with paths); the rough size of the change, such as one function and one test. In paths, cite the reused or changed files.
