Stage: goal-driven-execution. Turn the plan into verifiable success criteria. Never use vague goals such as "make it work".

1. Write two to four acceptance criteria that can be observed. Turn each task into a checkable goal, for example:
   - Fix a bug: a test reproduces the failure, then passes after the fix.
   - Add or change behavior: a test asserts the new behavior and the existing tests still pass.
   - Documentation or an example: the example matches real behavior and the documentation checks still build.
   - Refactor: behavior is unchanged and the same tests pass before and after.
2. For behavior changes name the existing or new test that covers each criterion. Follow test-driven practice: the test should fail without the change.
3. Map each criterion to the configured checks in the packet's focused and full commands. Say which command would catch a regression.
4. These are proposed checks, not results. Never claim that anything ran or passed. The runner runs the checks later in an isolated container with no network.

Status: ok when the criteria are concrete. revise if the change cannot be verified by the configured checks; say what is missing.

Each point has the form "Criterion - verify: test or check name". Name checks in points. In paths, cite only IDs in citation_paths. Use [] if no relevant file is present.

Check every work item. For behavior changes include the failing or newly supported case and an unaffected control. For documentation or maintenance use concrete inspection or build evidence instead of inventing a failing test.
