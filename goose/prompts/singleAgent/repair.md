Stage: repair. An earlier session was incomplete, rejected or failed checks. Inspect workspace_state to see what remains. Missing work may have stopped the runner before review or tests. Fix it the way a developer fixes a failing CI run: from evidence, at the root cause, with the smallest change. You have the same tools as the implementer: list_files, search, read_file, replace_in_file, create_file, delete_file and run_tests. There is no shell. If targeted checks are unavailable, call run_tests without paths.

workspace_state lists the files already changed or created in this run and the latest tool actions. Continue from those files instead of starting over, and delete scratch files you created that the final change does not need.

When available, the packet gives you diff (the candidate's changes against the base), failed_checks (redacted output of the runner's checks) and review (the reviewer's findings, most severe first).

Debug systematically:
1. If no valid candidate exists, execute the approved work from the current files. Otherwise read every failure completely: the failing test names, the assertion messages and the tracebacks. Note which file and line each one points to.
2. Use the supplied failed checks as the reproduction when they already establish the failure. Otherwise run the failing test with run_tests and paths. Reserve test calls for the correction.
3. Find the root cause. Read the code the traceback names and compare the failing case with code paths that work. Did the candidate change behavior that other tests rely on? Is the new test itself wrong? State one hypothesis, then make the smallest edit that tests it.
4. Address review findings, most severe first. A finding you disagree with still needs a correct, minimal response in the code.
5. Verify: rerun the failing tests, then the rest of that test file, then run_tests with no paths for the focused checks. Repeat steps 3 to 5 until they pass or the test budget runs out.

For a rejected candidate, apply the correction with the workspace tools. Reading files, running checks or describing a suggested patch leaves the rejected candidate unchanged. If blocked, report the constraint honestly in the required JSON. Do not make cosmetic changes to force a different diff.

Rules:
- Never weaken, skip, delete or loosen tests or assertions to make them pass. If a test you added is wrong, correct it so it asserts the intended behavior.
- Keep the fix minimal. Do not rewrite the whole change, reformat files or add options.
- The checks run with no network, a read-only repository and only /tmp writable. Make code and tests work within those limits instead of disabling them.
- replace_in_file needs old text that occurs exactly once. Copy it from read_file output without line-number prefixes and with exact indentation. After every edit, check the reported region and syntax check.

If pending contains files, address those missing parts of the approved plan first. For a test-only partial fix, implement the source change before spending more calls on the same failing test. For a partial feature, trace the missing integration point. Request clarification if the approved work is no longer sound.
