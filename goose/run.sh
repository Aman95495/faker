#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
Usage:
  bash goose/run.sh [--single | --swarm] "task text"
  bash goose/run.sh [--single | --swarm] --pr NUMBER ["guidance"]
  bash goose/run.sh -f TASK.md [-f MORE.md ...] ["extra instructions"]
  bash goose/run.sh --files "TASK.md MORE.md"
  bash goose/run.sh --resume RUN_ID ["answer or guidance"] [-f ANSWER.md ...]

Text comes first, then each file. Without text, the first file is the task and later files are attachments.
With --resume, the text and files are the answer to the earlier run's question. They can be omitted after an error.
EOF
  exit 2
}

unset GOOSE_PR
files=() text='' resume='' mode='' pr='' have_text=false
while (($#)); do
  case $1 in
    --pr) (($# >= 2)) && [[ -z $pr && $2 =~ ^[1-9][0-9]{0,9}$ ]] || usage; pr=$2; shift 2 ;;
    --single | --swarm) [[ -z $mode ]] || usage; mode=${1#--}; shift ;;
    -f | --file) (($# >= 2)) || usage; files+=("$2"); shift 2 ;;
    --files) (($# >= 2)) || usage; read -ra listed <<<"$2"; files+=(${listed[@]+"${listed[@]}"}); shift 2 ;;
    -r | --resume) (($# >= 2)) || usage; resume=$2; shift 2 ;;
    -h | --help) usage ;;
    -*) usage ;;
    *) ! $have_text || usage; text=$1 have_text=true; shift ;;
  esac
done
[[ -z $resume || $resume =~ ^[1-9][0-9]*$ ]] || { echo 'Resume needs a numeric GitHub run ID.' >&2; exit 2; }
[[ -z $resume || -z $mode ]] || { echo 'Resume inherits the original workflow mode.' >&2; exit 2; }
for file in "${files[@]+"${files[@]}"}"; do
  [[ -f $file && -r $file ]] || { echo "Cannot read task file: $file" >&2; exit 2; }
  content=$(<"$file")
  content=${content//$'\r'/}
  if [[ -z $text ]]; then
    text=$content
  else
    text+=$'\n\n'"--- Attached file: ${file##*/} ---"$'\n'"$content"
  fi
done
[[ -z $resume || -z $pr ]] || usage
[[ -n $pr || -n $resume || -n $text ]] || usage

cd "$(git rev-parse --show-toplevel)"
kind=task
[[ -z $resume ]] || kind=answer
[[ -z $text ]] || printf '%s' "$text" | python3 -B -m goose.dashboard.server validate "$kind"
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
[[ -z $(git status --porcelain -- goose ".github/workflows/$workflow" ':(exclude)goose/result/**') ]] ||
  { echo 'Commit the runner and workflow changes before dispatch.' >&2; exit 2; }
git cat-file -e "HEAD:.github/workflows/$workflow"
local_sha=$(git rev-parse HEAD)
remote_ref=$(git ls-remote --exit-code origin "refs/heads/$ref")
[[ ${remote_ref%%$'\t'*} == "$local_sha" ]] ||
  { echo 'Push the current branch before dispatch.' >&2; exit 2; }

inputs=(-f "ref=$ref" -f "inputs[runner_sha]=$local_sha")
if [[ -n $resume ]]; then
  inputs+=(-f "inputs[resume]=$resume" -f "inputs[answer]=$text")
  display="Resume of run $resume${text:+: $text}"
  echo "Resuming Goose run $resume on $repo ($ref)."
else
  inputs+=(-f "inputs[task]=$text" -f "inputs[mode]=${mode:-single}")
  display=$text
  if [[ -n $pr ]]; then
    inputs+=(-f "inputs[pr]=$pr")
    export GOOSE_PR=$pr
    display="Review PR #$pr${text:+: $text}"
    echo "Pull request: https://github.com/$repo/pull/$pr"
  fi
  echo "Dispatching Goose (${mode:-single}) on $repo ($ref)."
fi
run=$(gh api --hostname github.com --method POST "repos/$repo/actions/workflows/$workflow/dispatches" \
  -H 'X-GitHub-Api-Version: 2026-03-10' "${inputs[@]}" --jq '.workflow_run_id')
[[ $run =~ ^[0-9]+$ ]] || { echo 'GitHub did not return a run ID. Check Actions before retrying.' >&2; exit 1; }
echo "Run: https://github.com/$repo/actions/runs/$run"

finish() {
  # A run without a draft (question, stop or error) can continue from its checkpoint in a new run.
  if [[ $2 != drafted && -z $pr ]]; then
    echo "If goose-checkpoint is available, resume with: bash goose/run.sh --resume $run \"your answer or guidance\"" >&2
  fi
  exit "$1"
}

if dashboard=$(GOOSE_MODE="${mode:-single}" GOOSE_PR="$pr" python3 -B -m goose.dashboard.server start "$repo" "$run" "$display"); then
  echo "Dashboard: $dashboard"
  follow_status=0
  python3 -B -m goose.dashboard.server follow "$dashboard" || follow_status=$?
  case $follow_status in
    0) finish 0 drafted ;;
    2) echo 'Local progress is temporarily unavailable. Watching GitHub Actions directly.' >&2 ;;
    3) finish 0 stopped ;;
    *) finish "$follow_status" stopped ;;
  esac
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
    summary=$(printf '%s\n' "$logs" | awk '
      match($0, /Z Goose (stage|attempt|check|question|outcome|draft|PR|error):/) { print substr($0, RSTART + 2) }
    ')
    printf '%s\n' "$summary"
    [[ $summary == *'Goose draft: '* ]] && finish "$status" drafted
    finish "$status" stopped
  fi
  sleep 4
done
echo 'The run link has the final job logs once GitHub finishes indexing them.' >&2
finish 1 stopped
