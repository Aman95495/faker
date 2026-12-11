#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
cd "$root"
python3 -B -m goose.runner.pipeline config
python3 - <<'PY'
from pathlib import Path

source = Path("goose/workflow.yml")
target = Path(".github/workflows/goose.yml")
for path in (source.parent, source, target.parent.parent, target.parent, target):
    if path.is_symlink():
        raise SystemExit(f"Refusing symlink: {path}")
contents = source.read_bytes()
target.parent.mkdir(parents=True, exist_ok=True)
try:
    with target.open("xb") as stream:
        stream.write(contents)
except FileExistsError:
    if not target.is_file() or target.read_bytes() != contents:
        raise SystemExit(f"{target} differs. Review the diff and replace it explicitly if it belongs to Goose.")
    print(f"{target} is already installed.")
else:
    print(f"Installed {target}. Commit it with goose/ and review it before merging.")
PY
