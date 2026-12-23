"""Read and bind stopped work to its exact attempt before suggesting or starting a resume."""

import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile

from datetime import datetime, timezone
from pathlib import Path

from goose.runner import outcome as o
from goose.runner.progress import FLOW, MAX_ANSWER, safe_text, text_error

SIZE = 1_000_000
INVALID = (ValueError, KeyError, TypeError, AttributeError, UnicodeError, RecursionError, zipfile.BadZipFile)


def unavailable(reason, state="unavailable"):
    return dict(state=state, reason=reason)


def allowance():
    limits = {"calls": 60, "seconds": 3000, **FLOW.get("budget", {})}
    return (
        "Fresh checkout and new allowance "
        + ", ".join(f"{k}={v}" for k, v in limits.items())
        + ". Prior unknown usage stays unknown. Additional charges possible. "
        "Keep task and guidance. Discard candidate files and previous verification."
    )


def eligible(work, meta, artifact, raw, controller, base, policy, branch, now, answer=None):
    """Pure decision for advice, dispatch and runner preflight. None means preview."""
    source = work["identity"]
    o.validate_work(work, source)
    if work["pr"]:
        return unavailable("Inspect remote replies and start a fresh PR round.")
    if work["expected"] or work["digest"]:
        return unavailable("Publication was requested. Reconcile remote effects instead.")
    if work["checkpoint"] in ("save_failed", "withheld"):
        return unavailable("Checkpoint " + work["checkpoint"] + ". Inspect the original failure.")
    if work["reason"] not in ("clarification", "interrupted", "failed", "incomplete", "cancelled"):
        return unavailable("This stop does not support resume.")
    if not work["checkpoint"]:
        return unavailable("No safe checkpoint was saved.")
    if not artifact:
        return unavailable("No checkpoint for this attempt.")
    if artifact.get("expired") or datetime.fromisoformat(artifact["expires_at"].replace("Z", "+00:00")) <= now:
        return unavailable("Checkpoint expired.")
    if raw is None:
        return unavailable("Cannot read checkpoint.", "unknown")
    o.require(meta["status"] == "completed" and meta["head_branch"] == branch and branch)
    o.require(meta["event"] == "workflow_dispatch" and meta["path"] == source["workflow"])
    o.require(meta["repository"]["full_name"].lower() == source["repo"].lower())
    o.require(str(meta["id"]) == source["run"] and meta["run_attempt"] == source["attempt"])
    o.require(meta["head_sha"] == source["controller"] and meta["conclusion"] in ("failure", "cancelled", "timed_out"))
    o.require(artifact["name"] == f"goose-checkpoint-{source['attempt']}" and 0 < len(raw) <= SIZE)
    o.require(str(artifact["workflow_run"]["id"]) == source["run"])
    o.require(hashlib.sha256(raw).hexdigest() == work["checkpoint"])
    c = json.loads(raw)
    from goose.runner.pipeline import CHECKPOINT_VERSION, terminal

    o.require(c["terminal"] == terminal(c["outcome"]) and c["outcome"] not in ("passed", "tests_failing"))
    o.require(c["version"] == CHECKPOINT_VERSION and c["source"] == source and c["mode"] == work["mode"])
    o.require(c["base"] == work["base"] and c["controller"] == source["controller"])
    o.require(re.fullmatch(o.DIGEST, c["policy"]) and re.fullmatch(o.SHA, controller) and re.fullmatch(o.SHA, base))
    o.require(not text_error(c["task"]) and safe_text(raw.decode(), SIZE) == raw.decode())
    o.require(isinstance(c["handoffs"], dict) and isinstance(c["failures"], dict))
    for field in ("feedback", "attempts", "remaining", "messages", "changed_paths", "clarifications"):
        o.require(isinstance(c[field], list))
    o.require(all(isinstance(i, dict) for i in c["attempts"] + c["messages"]))
    o.require(all(isinstance(i, str) for i in c["remaining"] + c["changed_paths"] + c["feedback"]))
    o.require(
        c.keys()
        == {
            "version",
            "source",
            "origin",
            "policy",
            "attempts",
            "changed_paths",
            "question",
            "remaining",
            "messages",
            "terminal",
            "controller",
            "base",
            "mode",
            "task",
            "clarifications",
            "handoffs",
            "feedback",
            "failures",
            "outcome",
        }
    )
    o.require(all(isinstance(v, dict) for v in c["handoffs"].values()))
    o.require(all(isinstance(v, str) for v in c["failures"].values()))
    o.require(isinstance(c["outcome"], str) and isinstance(c["question"], str))
    answers = c["clarifications"]
    o.require(len(answers) <= 5 and all(not text_error(a, MAX_ANSWER) for a in answers))
    needs = work["reason"] == "clarification"
    o.require(needs == ("clarification" in c["outcome"]))
    if needs:
        o.require(not text_error(c["question"], MAX_ANSWER) and re.fullmatch("[a-z0-9/-]{1,64}", c["origin"]))
        if answer == "":
            return unavailable("An answer to the saved question is required.")
    if len(answers) == 5 and (needs or answer):
        return unavailable("Five answers already saved. Consolidate guidance in a fresh task.")
    if answer and text_error(answer, MAX_ANSWER):
        return unavailable("Invalid answer.")
    replan = (
        needs
        or answer
        or c["controller"] != controller
        or c["base"] != base
        or c["policy"] != policy
        or c["mode"] == "swarm"
        or not c["handoffs"]
    )
    strategy = "replan" if replan else "restore_prefix"
    detail = "Reinvestigate from scratch." if replan else "Revalidate the saved planning prefix."
    command = f"bash goose/run.sh --resume {source['run']}" + (" -f answer.md" if needs else "")
    return dict(
        state="available",
        strategy=strategy,
        command=command,
        question=c["question"] if needs else "",
        origin=c["origin"] if needs else "",
        reason=detail + " " + allowance(),
    )


def inspect(fetch, meta, artifacts, work, answer=None, target=None):
    from goose.runner.pipeline import policy_id

    source = work["identity"]
    repo = source["repo"]
    artifact = o.artifact_for(artifacts, source, "checkpoint")
    if work["expected"] or work["pr"] or not artifact or artifact.get("expired"):
        return eligible(work, meta, artifact, None, "", "", "", "", datetime.now(timezone.utc), answer)
    if o.artifact_for(artifacts, source, "publish"):
        return unavailable("Conflicting publication evidence. Inspect remote state.")
    # An older attempt on the same run can own the same run branch.
    if source["attempt"] > 10:
        return unavailable("Too many prior attempts to reconcile safely.", "unknown")
    for attempt in range(1, source["attempt"]):
        prior = dict(source, attempt=attempt)
        previous = o.phase_record(fetch, artifacts, prior, "work")
        if not previous or previous["expected"] or o.artifact_for(artifacts, prior, "publish"):
            return unavailable("Prior attempt delivery requires inspection.", "unknown")
    raw = o.read_artifact(fetch, repo, artifact, "goose-checkpoint.json", SIZE)
    branch = os.environ.get("GOOSE_EXPECTED_REF") or os.environ.get("GOOSE_DEFAULT_BRANCH")
    controller = os.environ.get("GOOSE_TESTED_CONTROLLER") or os.environ["GOOSE_EXPECTED_SHA"]
    base = os.environ.get("GOOSE_TESTED_BASE") or controller
    result = eligible(
        work, meta, artifact, raw, controller, base, policy_id(), branch, datetime.now(timezone.utc), answer
    )
    if result["state"] == "available":
        # Reject a superseded source even if the listing was fetched before a rerun.
        latest = json.loads(fetch(f"repos/{repo}/actions/runs/{source['run']}"))
        o.require(o.run_identity(repo, source["run"], latest) == source and latest["status"] == "completed")
        binding = f"{source['attempt']}-{artifact['id']}-{work['checkpoint']}"
        if target:
            o.require(os.environ["GOOSE_BINDING"] == binding)
            target.mkdir(exist_ok=True)
            (target / "goose-checkpoint.json").write_bytes(raw)
        result["binding"] = binding
    return result


def advice(fetch, meta, artifacts, work):
    try:
        result = inspect(fetch, meta, artifacts, work)
        result.pop("binding", None)
        return result
    except INVALID:
        return unavailable("Invalid or incompatible recovery evidence.")
    except (OSError, subprocess.SubprocessError):
        return unavailable("Checkpoint access unavailable.", "unknown")


def main():
    from goose.dashboard.server import gh

    repo, run = sys.argv[1:]
    target = None
    if os.getenv("GOOSE_RUNNER_RESTORE") == "true":
        target = Path(os.environ["RUNNER_TEMP"]) / "goose-resume"
        answer = os.environ["GOOSE_ANSWER"]
    else:
        answer = sys.stdin.read()
    root = f"repos/{repo}/actions/runs/{run}"
    meta = json.loads(gh(root))
    source = o.run_identity(repo, run, meta)
    pages = json.loads(gh(root + "/artifacts?per_page=100", "--paginate", "--slurp"))
    artifacts = [a for page in pages for a in page["artifacts"]]
    work = o.phase_record(gh, artifacts, source, "work")
    if not work:
        raise SystemExit("Missing source work evidence. Resume withheld.")
    result = inspect(gh, meta, artifacts, work, answer, target)
    print(result["reason"], file=sys.stderr)
    if result["state"] != "available":
        raise SystemExit("Resume withheld. Inspect the original run.")
    if not target:
        print(result["binding"])


if __name__ == "__main__":
    try:
        main()
    except INVALID + (OSError, subprocess.SubprocessError):
        raise SystemExit("Resume withheld. Check access, source identity, expiry and checkpoint integrity.") from None
