#!/usr/bin/env bash
set -euo pipefail

task=${1:-}
if [[ -z "${task//[[:space:]]/}" || "$task" == *[[:cntrl:]]* || ${#task} -gt 500 ]]; then
    printf 'Enter a public, single-line question of up to 500 characters.\n' >&2
    exit 1
fi

origin=$(git remote get-url origin)
if [[ "$origin" =~ ^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)$ ]]; then
    repo=${BASH_REMATCH[2]%.git}
else
    printf 'Set origin to your public GitHub Faker fork.\n' >&2
    exit 1
fi
if [[ "$(gh api --hostname github.com "repos/$repo" --jq '.fork and (.private | not)')" != true ]]; then
    printf 'This task requires a public GitHub fork as origin.\n' >&2
    exit 1
fi

ref=$(git branch --show-current)
commit=$(git rev-parse HEAD)
if [[ -z "$ref" || "$(git ls-remote --heads origin "refs/heads/$ref")" != "$(printf '%s\trefs/heads/%s' "$commit" "$ref")" ]]; then
    printf 'Check out a branch with the Goose workflow and push it to your fork first.\n' >&2
    exit 1
fi

workflow=goose-cloud-runner-smoke-test.yml
printf 'Dispatching %s on %s at %s\nQuestion: %s\n' "$workflow" "$repo" "$ref" "$task"
run_id=$(gh api --hostname github.com --method POST -H 'X-GitHub-Api-Version: 2026-03-10' \
    "repos/$repo/actions/workflows/$workflow/dispatches" \
    --raw-field "ref=$ref" --raw-field "inputs[task]=$task" --jq '.workflow_run_id')
if [[ ! "$run_id" =~ ^[0-9]+$ ]]; then
    printf 'GitHub did not return a run ID. Check Actions before dispatching again.\n' >&2
    exit 1
fi
printf 'Watching https://github.com/%s/actions/runs/%s\n' "$repo" "$run_id"
for attempt in 1 2 3 4 5; do
    if details=$(gh run view "$run_id" --repo "$repo" --json event,headBranch,headSha \
        --jq '[.event,.headBranch,.headSha] | @tsv'); then
        break
    fi
    [[ "$attempt" != 5 ]] || exit 1
    sleep 3
done
if [[ "$details" != "$(printf 'workflow_dispatch\t%s\t%s' "$ref" "$commit")" ]]; then
    printf 'The returned run did not match the selected branch and commit.\n' >&2
    exit 1
fi
if ! gh run watch "$run_id" --repo "$repo" --interval 8 --exit-status; then
    gh run view "$run_id" --repo "$repo" --log-failed
    exit 1
fi
gh run view "$run_id" --repo "$repo" --log |
    awk -F '\t' '
        $2 == "Verify and print Goose\047s answer" && $3 ~ / (Verified test:|Scope:) / { print $3; answer=1 }
        $2 == "Confirm unchanged checkout" && $3 ~ /Z Checkout unchanged$/ { print $3; clean=1 }
        END { if (!answer || !clean) exit 1 }
    '
