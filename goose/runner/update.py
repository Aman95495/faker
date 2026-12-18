"""Trusted PR publisher. Compare the live review snapshot before any side effect."""

import base64
import hashlib
import os

from goose.runner.feedback import graphql, snapshot
from goose.runner.progress import emit, safe_text, text_error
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


def publish_review(tree, payload):
    repo = os.environ["GITHUB_REPOSITORY"]
    number = int(os.environ["GOOSE_PR"])
    info, candidate, answers = payload["review"], payload["candidate"], payload["answers"]
    if info["number"] != number or info["head"] != tree.sha:
        raise Refusal("Review artifact does not match the dispatched PR.")
    items = {item["key"]: item for item in info["items"]}
    if not items or items.keys() != answers.keys():
        raise Refusal("Missing review responses.")
    for answer in answers.values():
        if text_error(answer, 1200) or safe_text(answer, 1200) != answer:
            raise Refusal("Unsafe reply text.")
    if candidate is not None:
        if result_manifest(candidate, tree, config()) or None in candidate["files"].values():
            raise Refusal("Only passing, non-deleting candidates may update a PR.")
    url = f"https://github.com/{repo}/pull/{number}"
    run = os.environ["GITHUB_RUN_ID"]
    message = f"Address review on PR #{number} (Goose run {run})"

    def refresh(expected):
        live = snapshot(repo, number)
        if any(live[k] != info[k] for k in ("branch", "target", "base", "title")):
            raise Refusal("PR target or base changed. Start a new review round.")
        if expected and expected != live["head"]:
            raise Refusal("PR head changed. Start a new review round.")
        for entry in live["items"]:
            old = items.get(entry["key"])
            if not old or old["root"] != entry["root"] or old["kind"] != entry["kind"]:
                raise Refusal("New review feedback arrived. Start a new review round.")
        return live

    live = refresh(None if candidate else tree.sha)
    head = live["head"]
    if candidate:
        if head == tree.sha:
            if live["items"] != info["items"]:
                raise Refusal("Feedback changed before committing.")
            additions = [
                {"path": path, "contents": base64.b64encode(value.encode()).decode()}
                for path, value in candidate["files"].items()
            ]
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
        verify_commit(repo, tree, head, candidate["files"], message)
        emit("publish", "active", "Verified review commit", [("Verified commit", head)])

    for key, answer in answers.items():
        live = refresh(head)
        item = next((entry for entry in live["items"] if entry["key"] == key), None)
        if not item:
            continue
        receipt = "goose-review:" + key
        if key in payload.get("outstanding", []):
            digest = hashlib.sha256((head + answer).encode()).hexdigest()
            if item.get("last_pending") == digest:
                continue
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
        api(f"repos/{repo}/{endpoint}", "POST", {"body": body})
        emit("publish", "active", f"Replied to {link}", [("Reply", answer)])
    print(f"Goose PR: {url}", flush=True)
    emit("publish", "succeeded", f"Review round complete for PR #{number}")
