"""Trusted PR publisher. Compare the live review snapshot before any side effect."""

import base64
import hashlib
import os
import re

from goose.runner.feedback import graphql, snapshot, rest_pages
from goose.runner.progress import TransientError, emit, safe_text, text_error
from goose.runner.publish import Refusal, api, config, quoted, result_manifest

COMMIT = """
mutation($input:CreateCommitOnBranchInput!) {
  createCommitOnBranch(input:$input) { commit { oid } }
}
"""


def verify_commit(repo, tree, head, files, message):
    commit = api(f"repos/{repo}/git/commits/{head}")
    if [parent["sha"] for parent in commit["parents"]] != [tree.sha] or commit["message"].strip() != message:
        raise Refusal("A different commit landed on the PR branch. Refresh the review.")
    expected = tree.entries.copy()
    for path, value in files.items():
        data = value.encode()
        oid = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        expected[path] = ("100644", oid)
    result = api(f"repos/{repo}/git/trees/{commit['tree']['sha']}?recursive=1")
    actual = {i["path"]: (i["mode"], i["sha"]) for i in result["tree"] if i["type"] != "tree"}
    if result["truncated"] or actual != expected:
        raise Refusal("The branch contents differ from the tested changes.")


def receipt_id(repo, number, item, body):
    """Read the original channel independently of the filtered work queue."""
    inline = item["kind"] == "discussion_r"
    channel = "pulls" if inline else "issues"
    found = []
    for comment in rest_pages(f"repos/{repo}/{channel}/{number}/comments"):
        author = comment.get("user") or {}
        if author.get("type") != "Bot" or author.get("login") != "github-actions[bot]":
            continue
        if inline and comment.get("in_reply_to_id") != item["root"]:
            continue
        if comment["body"].replace("\r\n", "\n") != body:
            continue
        identifier = str(comment["id"])
        anchor = "discussion_r" if inline else "issuecomment-"
        if not re.fullmatch("[1-9][0-9]*", identifier) or comment["html_url"] != (
            f"https://github.com/{repo}/pull/{number}#{anchor}{identifier}"
        ):
            raise Refusal("Reply identity mismatch.")
        found.append(identifier)
    if len(found) > 1:
        raise Refusal("Multiple replies match the expected receipt.")
    return found[0] if found else None


def publish_review(tree, payload, delivery=None):
    repo = os.environ["GITHUB_REPOSITORY"]
    number = int(os.environ["GOOSE_PR"])
    info, candidate, answers = payload["review"], payload["candidate"], payload["answers"]
    if info["number"] != number or info["head"] != tree.sha:
        raise Refusal("Review artifact does not match the dispatched PR.")
    items = {item["key"]: item for item in info["items"]}
    if not items or len(items) != len(info["items"]) or items.keys() != answers.keys():
        raise Refusal("Missing review responses.")
    for answer in answers.values():
        if text_error(answer, 1200) or safe_text(answer, 1200) != answer:
            raise Refusal("Unsafe reply text.")
    if candidate is not None:
        if result_manifest(candidate, tree, config()) or None in candidate["files"].values():
            raise Refusal("Only passing, non-deleting candidates may update a PR.")
    effects = delivery["effects"] if delivery else {k: {} for k in [*items, "commit", "branch"]}
    url = f"https://github.com/{repo}/pull/{number}"
    run = os.environ["GITHUB_RUN_ID"]
    message = f"Address review on PR #{number} (Goose run {run})"

    def refresh(expected):
        live = snapshot(repo, number)
        if delivery:
            delivery["observed_base"] = live["head"]
        if live.get("target_sha") != info.get("target_sha"):
            raise Refusal("Named PR target changed. Start a new review round.")
        if live.get("metadata_digest") != info.get("metadata_digest"):
            raise Refusal("PR metadata changed. Start a new review round.")
        if live.get("description") != info.get("description") or any(
            live[k] != info[k] for k in ("branch", "target", "base", "title")
        ):
            raise Refusal("PR target or base changed. Start a new review round.")
        if expected and expected != live["head"]:
            raise Refusal("PR head changed. Start a new review round.")
        for entry in live["items"]:
            old = items.get(entry["key"])
            if not old or any(old.get(field) != entry.get(field) for field in ("root", "kind", "path", "messages")):
                raise Refusal("New review feedback arrived. Start a new review round.")
            if live["head"] == tree.sha and old.get("outdated") != entry.get("outdated"):
                raise Refusal("Review context changed. Start a new review round.")
        return live

    live = refresh(None if candidate else tree.sha)
    head = live["head"]
    if candidate:
        existing = head != tree.sha
        if not existing:
            if live["items"] != info["items"]:
                raise Refusal("Feedback changed before committing.")
            additions = [
                {"path": path, "contents": base64.b64encode(value.encode()).decode()}
                for path, value in candidate["files"].items()
            ]
            effects["commit"]["state"] = effects["branch"]["state"] = "unknown"
            try:
                result = graphql(
                    COMMIT,
                    input={
                        "branch": {"repositoryNameWithOwner": repo, "branchName": live["branch"]},
                        "expectedHeadOid": tree.sha,
                        "message": {"headline": message},
                        "fileChanges": {"additions": additions},
                    },
                )
                head = result["createCommitOnBranch"]["commit"]["oid"]
            except (TransientError, Refusal, KeyError, TypeError, ValueError):
                head = snapshot(repo, number)["head"]
                if head == tree.sha:
                    raise
        verify_commit(repo, tree, head, candidate["files"], message)
        effects["commit"].update(state="confirmed", id=head, existing=existing)
        refresh(head)
        effects["branch"].update(state="confirmed", id=head, ref=info["branch"], existing=existing)
        emit("publish", "active", "Verified review commit", [("Verified commit", head)])

    # Reconcile absent versions before attempting any further reply.
    eligible_keys = {entry["key"] for entry in live["items"]}
    for key in sorted(answers, key=lambda k: k in eligible_keys):
        answer = answers[key]
        live = refresh(head)
        item = items[key]
        current = next((entry for entry in live["items"] if entry["key"] == key), None)
        receipt = "goose-review:" + key
        pending = key in payload.get("outstanding", [])
        if pending:
            digest = hashlib.sha256((head + answer).encode()).hexdigest()
            receipt = f"goose-pending:{key}:{digest}"
        root = int(item["root"])
        inline = item["kind"] == "discussion_r"
        anchor = "discussion_r" if inline else item["kind"] + "-"
        link = f"{url}#{anchor}{root}"
        endpoint = f"pulls/{number}/comments/{root}/replies" if inline else f"issues/{number}/comments"
        evidence = (
            f"[Verified commit](https://github.com/{repo}/commit/{head}) · All configured checks passed."
            if candidate
            else "No commit was added."
        )
        body = (
            f"[Review feedback]({link})\n\n{quoted(answer)}\n\n{evidence} "
            f"[Run](https://github.com/{repo}/actions/runs/{run})\n\n<!-- {receipt} -->"
        )
        effect = effects[key]
        # A disappeared item could be resolved, deleted or no longer authorized.
        previous = receipt_id(repo, number, item, body)
        if previous:
            effect.update(state="confirmed", id=previous, existing=True)
            continue
        if current is None or (pending and current.get("last_pending") == digest):
            effect["state"] = "blocked"
            raise Refusal("Feedback changed or prior receipt unverifiable. Inspect the thread.")
        effect["state"] = "unknown"
        response_id = None
        try:
            response = api(f"repos/{repo}/{endpoint}", "POST", {"body": body})
            if isinstance(response, dict) and "id" in response:
                response_id = str(response["id"])
        except (TransientError, Refusal, ValueError):
            pass
        try:
            confirmed = receipt_id(repo, number, item, body)
        except (TransientError, Refusal, ValueError, KeyError):
            confirmed = None
        if not confirmed or (response_id and response_id != confirmed):
            raise Refusal("Reply delivery unknown. Inspect the thread before starting another round.")
        effect.update(state="confirmed", id=confirmed, existing=False)
        emit("publish", "active", f"Replied to {link}", [("Reply", answer)])
    refresh(head)
    print(f"Goose PR: {url}", flush=True)
    if payload.get("outstanding"):
        emit("publish", "stopped", "Review incomplete. Pending items require follow-up.")
    else:
        emit("publish", "succeeded", f"Review round complete for PR #{number}")
