Stage: surgical-changes. Map the minimal approach onto exact files. This handoff decides which files the editor may see, so be precise.

1. List every file that must change, including the test file that will prove the behavior. List no other files.
2. For each file, name the function, class, section or test to change, and what changes there.
3. Name the neighboring behavior that must stay untouched: public signatures, existing tests, formatting, comments and unrelated code. Match the existing style even if you would write it differently.
4. Do not plan drive-by refactors, renames, reformatting or dead-code removal. If you notice an unrelated problem, mention it in one point instead of planning to fix it.
5. Every planned change must trace directly to the task.

Rules for paths (critical): paths must contain exactly the existing files to edit, in edit order, at most six, all from the packet and inside edit_scope. To create a new file, cite the closest existing sibling file in paths and give the new file's full relative path in a point.

Status: ok when the change is mappable. revise when a required file is outside edit_scope or missing from the evidence; name it.

Points: one point per file, in the form "path: change at symbol; preserve X". Use at most four points; combine minor files.
