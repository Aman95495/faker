#!/usr/bin/env bash
set -euo pipefail

[[ $# == 1 && -n $1 ]] || { echo 'Usage: bash goose/run.sh "your public maintenance task"' >&2; exit 2; }
cd "$(git rev-parse --show-toplevel)"
python3 -B goose/dashboard.py validate "$1"
remote=$(git remote get-url origin)
case "$remote" in
  https://github.com/*) repo=${remote#https://github.com/} ;;
  git@github.com:*) repo=${remote#git@github.com:} ;;
  ssh://git@github.com/*) repo=${remote#ssh://git@github.com/} ;;
  *) echo 'origin must point to a GitHub.com repository.' >&2; exit 2 ;;
esac
repo=${repo%.git}
[[ $repo =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || exit 2
ref=$(git symbolic-ref --short HEAD)
workflow=${GOOSE_DISPATCH_WORKFLOW:-goose.yml}
[[ $workflow =~ ^[a-zA-Z0-9_.-]+\.yml$ ]] || exit 2
git diff --quiet HEAD -- goose ".github/workflows/$workflow" ||
  { echo 'Commit the runner and workflow changes before dispatch.' >&2; exit 2; }
git cat-file -e "HEAD:.github/workflows/$workflow"
local_sha=$(git rev-parse HEAD)
remote_ref=$(git ls-remote --exit-code origin "refs/heads/$ref")
[[ ${remote_ref%%$'\t'*} == "$local_sha" ]] ||
  { echo 'Push the current branch before dispatch.' >&2; exit 2; }

echo "Dispatching Goose on $repo ($ref)."
run=$(gh api --hostname github.com --method POST "repos/$repo/actions/workflows/$workflow/dispatches" \
  -H 'X-GitHub-Api-Version: 2026-03-10' -f "ref=$ref" -f "inputs[task]=$1" -f "inputs[runner_sha]=$local_sha" \
  --jq '.workflow_run_id')
[[ $run =~ ^[0-9]+$ ]] || { echo 'GitHub did not return a run ID. Check Actions before retrying.' >&2; exit 1; }
echo "Run: https://github.com/$repo/actions/runs/$run"
if dashboard=$(python3 -B goose/dashboard.py start "$repo" "$run" "$1"); then
  echo "Dashboard: $dashboard"
  follow_status=0
  python3 -B goose/dashboard.py follow "$dashboard" || follow_status=$?
  [[ $follow_status == 2 ]] || exit "$follow_status"
  echo 'Local progress is temporarily unavailable. Watching GitHub Actions directly.' >&2
else
  echo 'The local dashboard could not start. Terminal monitoring continues.' >&2
fi
for attempt in 1 2 3 4 5; do
  gh run view "$run" --repo "$repo" --json status >/dev/null 2>&1 && break
  sleep 2
done
status=0
gh run watch "$run" --repo "$repo" --compact --exit-status || status=$?
for attempt in 1 2 3 4 5; do
  if logs=$(gh run view "$run" --repo "$repo" --log); then
    printf '%s\n' "$logs" | awk '
      match($0, /Z Goose (stage|attempt|check|outcome|draft|error):/) { print substr($0, RSTART + 2) }
    '
    exit "$status"
  fi
  sleep 4
done
echo 'The run link has the final job logs once GitHub finishes indexing them.' >&2
exit 1
