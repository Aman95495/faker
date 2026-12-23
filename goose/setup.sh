#!/usr/bin/env bash
set -euo pipefail

# Validate goose/ configuration and install the files that must live outside goose/.
root=$(git rev-parse --show-toplevel)
cd "$root"
python3 -B -m goose.runner.pipeline config
python3 - <<'PY'
from pathlib import Path

# (template, destination, required): a differing required file is an error, an optional one only a notice.
INSTALL = (
    ("goose/install/goose.yml", ".github/workflows/goose.yml", True),
    ("goose/install/goose-tests.yml", ".github/workflows/goose-tests.yml", True),
    ("goose/install/vscode-tasks.json", ".vscode/tasks.json", False),
)
for source, target, required in INSTALL:
    source, target = Path(source), Path(target)
    if any(path.is_symlink() for path in (source, target, *source.parents, *target.parents)):
        raise SystemExit(f"Refusing symlink near {target}")
    contents = source.read_bytes()
    if required and target.exists() and (not target.is_file() or target.read_bytes() != contents):
        raise SystemExit(f"{target} differs from {source}. Review and replace explicitly before installing.")
failed = False
for source, target, required in INSTALL:
    source, target = Path(source), Path(target)
    if any(path.is_symlink() for path in (source, target, *target.parents)):
        raise SystemExit(f"Refusing symlink near {target}")
    contents = source.read_bytes()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as stream:
            stream.write(contents)
    except FileExistsError:
        if target.is_file() and target.read_bytes() == contents:
            print(f"{target} is already installed.")
        elif required:
            print(f"{target} differs from {source}. Review the diff and replace it explicitly if it belongs to Goose.")
            failed = True
        else:
            print(f"{target} exists and was left alone. Merge the tasks from {source} if you want them.")
    else:
        print(f"Installed {target}. Commit it with goose/ and review it before merging.")
raise SystemExit(failed)
PY
