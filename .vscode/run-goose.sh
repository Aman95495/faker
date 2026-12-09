#!/usr/bin/env bash
set -euo pipefail

task=${1:-}
mode=${2:-date-tests}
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
inputs=(--raw-field "ref=$ref" --raw-field "inputs[task]=$task")
case "$mode" in
    date-tests) ;;
    blueprint) inputs+=(--raw-field 'inputs[mode]=blueprint') ;;
    readme-draft)
        if [[ "$repo" != Aman95495/faker || "$(gh api --hostname github.com user --jq .login)" != Aman95495 ]]; then
            printf 'README draft dispatch is limited to the owner of Aman95495/faker.\n' >&2
            exit 1
        fi
        allowed=$(gh api --hostname github.com "repos/$repo/actions/permissions/workflow" \
            --jq '.can_approve_pull_request_reviews')
        if [[ "$allowed" != true ]]; then
            printf 'Actions cannot open draft PRs. Check the repository Actions permission first.\n' >&2
            exit 1
        fi
        inputs+=(--raw-field 'inputs[mode]=readme-draft')
        ;;
    *) printf 'Unknown Goose task mode.\n' >&2; exit 1 ;;
esac
printf 'Dispatching %s on %s at %s\nQuestion: %s\n' "$workflow" "$repo" "$ref" "$task"
run_id=$(gh api --hostname github.com --method POST -H 'X-GitHub-Api-Version: 2026-03-10' \
    "repos/$repo/actions/workflows/$workflow/dispatches" \
    "${inputs[@]}" --jq '.workflow_run_id')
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
if ! gh run watch "$run_id" --repo "$repo" --interval 8 --compact --exit-status; then
    gh run view "$run_id" --repo "$repo" --log-failed
    exit 1
fi
gh run view "$run_id" --repo "$repo" --log |
    awk -F '\t' -v mode="$mode" '
        $2 == "Verify and print Goose\047s answer" && $3 ~ /Z (Verified test:|Scope:) / { print $3; answer=1 }
        $2 == "Run seven read-only Goose stages" && $3 ~ /Z Blueprint / { print $3 }
        $2 == "Run seven read-only Goose stages" && $3 ~ /Z Blueprint outcome: / { answer=1 }
        $2 == "Confirm unchanged checkout" && $3 ~ /Z Checkout unchanged$/ { print $3; clean=1 }
        $2 == "Run full Faker baseline test suite" && $3 ~ /Z (Baseline suite:|=+ .* passed)/ { print $3 }
        $2 == "Run full Faker baseline test suite" && $3 ~ /Z Baseline suite: passed/ { baseline=1 }
        $2 == "Confirm unchanged baseline checkout" && $3 ~ /Z Baseline checkout unchanged$/ { print $3; baseline_clean=1 }
        $2 == "Draft and review the README example with Goose" && $3 ~ /Z Draft (workflow|review): / { print $3 }
        $2 == "Verify README scope and run the full Faker suite" && $3 ~ /Z (Draft (workflow|tests):|=+ .* passed)/ { print $3 }
        $2 == "Verify README scope and run the full Faker suite" && $3 ~ /Z Draft tests: full Faker suite passed/ { draft_tests=1 }
        $2 == "Publish the tested README as a draft PR" && $3 ~ /Z Draft PR: https:\/\/github\.com\/Aman95495\/faker\/pull\/[0-9]+$/ {
            print $3; draft=1
        }
        END {
            if (!answer || !clean || (mode == "blueprint" && (!baseline || !baseline_clean)) ||
                (mode == "readme-draft" && (!draft_tests || !draft))) exit 1
        }
    '
