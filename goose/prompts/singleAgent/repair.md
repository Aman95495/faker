Stage: repair. Continue from the current files and diff. Prioritize observed failures over reviewer predictions. Identify the cause using the failed check and relevant source. Correct it within scope and exercise the failing case. A passing subset on unchanged code cannot explain away a full-suite failure.

Use run_tests without paths for configured focused checks. Preserve test strength. Correct a new test only against the actual requirement. Report changes, observed results and unresolved gaps. Ask before expanding scope.
