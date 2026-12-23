"""Read submitted review conversations as untrusted data. Only the publisher writes to GitHub."""

import hashlib
import json
import re

from goose.runner.progress import safe_text, text_error
from goose.runner.publish import Refusal, api, check_visibility, config

ACK = re.compile(
    r"\s*(?:lgtm|looks good(?: to me)?|thanks|thank you|approved|nice|great|ok|okay|done|👍|✅)[.! 👍✅]*", re.I
)

COMMENT = """
  id databaseId body lastEditedAt state author { login __typename }
"""
PAGE = "pageInfo { hasNextPage endCursor }"
THREADS = """
query($owner:String!, $repo:String!, $number:Int!, $cursor:String) {
  repository(owner:$owner,name:$repo) {
    pullRequest(number:$number) {
      reviewThreads(first:30,after:$cursor) {
        nodes { id path line isResolved isOutdated
          comments(first:30) { nodes { COMMENT } PAGE }
        } PAGE
      }
    }
  }
}
"""
COMMENTS = """
query($thread:ID!, $cursor:String) {
  node(id:$thread) { ... on PullRequestReviewThread {
    comments(first:30,after:$cursor) { nodes { COMMENT } PAGE }
  } }
}
"""


def graphql(query, **variables):
    query = query.replace("COMMENT", COMMENT).replace("PAGE", PAGE)
    result = api("graphql", "POST", {"query": query, "variables": variables})
    if result.get("errors") or not result.get("data"):
        raise Refusal("Could not read complete GitHub review data.")
    return result["data"]


def pages(fetch):
    cursor = None
    while True:
        page = fetch(cursor)
        yield from page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return
        after = page["pageInfo"]["endCursor"]
        if not after or cursor == after:
            raise Refusal("Incomplete GitHub pagination.")
        cursor = after


def threads(repository, number):
    owner, repo = repository.split("/")

    def fetch(cursor):
        data = graphql(THREADS, owner=owner, repo=repo, number=number, cursor=cursor)
        return data["repository"]["pullRequest"]["reviewThreads"]

    for thread in pages(fetch):
        if thread["isResolved"]:
            continue

        def comments(cursor):
            if cursor is None:
                return thread["comments"]
            return graphql(COMMENTS, thread=thread["id"], cursor=cursor)["node"]["comments"]

        yield dict(thread, comments=list(pages(comments)))


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def pending(thread, authorized, delivered=()):
    """One response per version of a conversation, even if the reviewer leaves it open."""
    if thread["isResolved"]:
        return None
    history = []
    prior = []
    pending_replies = {}
    delivered = set(delivered)
    for comment in thread["comments"]:
        author = comment.get("author") or {}
        if comment["state"] != "SUBMITTED":
            continue
        if author.get("__typename") == "Bot" and author.get("login") in ("github-actions", "github-actions[bot]"):
            marker = re.search(r"<!-- goose-review:([a-f0-9]{64}) -->$", comment["body"])
            if marker:
                delivered.add(marker[1])
                prior.append(safe_text(comment["body"].split("<!--")[0], 800))
            waiting = re.search(r"<!-- goose-pending:([a-f0-9]{64}):([a-f0-9]{64}) -->$", comment["body"])
            if waiting:
                pending_replies[waiting[1]] = waiting[2]
        elif author.get("__typename") == "User" and authorized(author["login"]):
            history.append(comment)
    while history and ACK.fullmatch(history[-1]["body"]):
        history.pop()
    if not history:
        return None
    key = fingerprint([thread["id"], history])
    if key in delivered:
        return None
    messages = []
    for item in history:
        body = item["body"].replace("\r\n", "\n")
        if text_error(body) or safe_text(body, len(body)) != body:
            raise Refusal("Review feedback contains sensitive or unsupported text. Edit it before retrying.")
        messages.append({"author": item["author"]["login"], "body": body})
    return {
        "key": key,
        "last_pending": pending_replies.get(key),
        "root": thread["comments"][0]["databaseId"],
        "path": thread["path"],
        "line": thread["line"],
        "outdated": thread["isOutdated"],
        "prior_replies": prior[-2:],
        "messages": messages,
    }


def rest_pages(path):
    number = 1
    while True:
        items = api(f"{path}?per_page=100&page={number}")
        yield from items
        if len(items) < 100:
            return
        number += 1


def discussions(repository, number, authorized):
    """General comments and review summaries receive linked top-level replies."""
    root = f"repos/{repository}"
    comments = list(rest_pages(f"{root}/issues/{number}/comments"))
    pending_replies = {}
    prior = []
    delivered = set()
    for comment in comments:
        author = comment.get("user") or {}
        if author.get("type") == "Bot" and author.get("login") == "github-actions[bot]":
            marker = re.search(r"<!-- goose-review:([a-f0-9]{64}) -->$", comment["body"])
            if marker:
                delivered.add(marker[1])
                prior.append(safe_text(comment["body"].split("<!--")[0], 800))
            waiting = re.search(r"<!-- goose-pending:([a-f0-9]{64}):([a-f0-9]{64}) -->$", comment["body"])
            if waiting:
                pending_replies[waiting[1]] = waiting[2]
    for kind, items in (
        ("issuecomment", comments),
        ("pullrequestreview", rest_pages(f"{root}/pulls/{number}/reviews")),
    ):
        for item in items:
            author = item.get("user") or {}
            body = item.get("body") or ""
            if ACK.fullmatch(body):
                continue
            if not body.strip() or author.get("type") != "User" or not authorized(author["login"]):
                continue
            if kind == "pullrequestreview" and item["state"] not in ("APPROVED", "CHANGES_REQUESTED", "COMMENTED"):
                continue
            key = fingerprint([kind, item["id"], item.get("updated_at"), body])
            if key in delivered:
                continue
            body = body.replace("\r\n", "\n")
            if text_error(body) or safe_text(body, len(body)) != body:
                raise Refusal("Review feedback contains sensitive or unsupported text. Edit it before retrying.")
            yield {
                "kind": kind,
                "root": item["id"],
                "key": key,
                "last_pending": pending_replies.get(key),
                "prior_replies": [r for r in prior if f"#{kind}-{item['id']}]" in r][-2:],
                "messages": [{"author": author["login"], "body": body}],
            }


def feedback(repository, number, authorized):
    for thread in threads(repository, number):
        item = pending(thread, authorized)
        if item:
            yield dict(item, kind="discussion_r")
    yield from discussions(repository, number, authorized)


def snapshot(repository, number):
    """Pin the target independently of any model-produced output."""
    from functools import lru_cache
    from urllib.parse import quote

    if not re.fullmatch(r"[1-9][0-9]{0,9}", str(number)):
        raise Refusal("Expected a positive pull request number.")
    root = f"repos/{repository}"
    repo = api(root)
    if repo["private"]:
        check_visibility(True, config()["agent"])
    pr = api(f"{root}/pulls/{number}")
    head, base = pr["head"], pr["base"]
    if (
        pr["state"] != "open"
        or pr["number"] != int(number)
        or any((side.get("repo") or {}).get("full_name") != repository for side in (head, base))
        or head["ref"] in (repo["default_branch"], base["ref"])
        or not all(re.fullmatch("[0-9a-f]{40}", side["sha"]) for side in (head, base))
    ):
        raise Refusal("Expected an open PR with a feature branch in this repository.")
    branch = api(f"{root}/branches/{quote(head['ref'], safe='')}")
    if branch["protected"] or branch["commit"]["sha"] != head["sha"] or branch["name"] != head["ref"]:
        raise Refusal("PR head is protected or changed during inspection.")

    # PR metadata can lag behind the named target even in GraphQL.
    target = api(f"{root}/branches/{quote(base['ref'], safe='')}")
    target_sha = target["commit"]["sha"]
    if target["name"] != base["ref"] or not re.fullmatch("[0-9a-f]{40}", target_sha):
        raise Refusal("Could not verify the PR target branch.")

    @lru_cache(maxsize=128)
    def writer(login):
        rights = api(f"{root}/collaborators/{quote(login, safe='')}/permission")
        return rights.get("permission") in ("admin", "write", "maintain") or bool(
            (rights.get("user") or {}).get("permissions", {}).get("push")
        )

    items = list(feedback(repository, int(number), writer))
    return {
        "number": int(number),
        "branch": head["ref"],
        "head": head["sha"],
        "base": base["sha"],
        "target": base["ref"],
        "target_sha": target_sha,
        "items": items,
        "title": safe_text(pr["title"], 200),
        "description": safe_text(pr.get("body") or "", 1500),
        "metadata_digest": fingerprint([pr["title"], pr.get("body") or ""]),
    }


def prepare():
    import os

    from pathlib import Path

    info = snapshot(os.environ["GITHUB_REPOSITORY"], os.environ["GOOSE_PR"])
    if info["items"]:
        from goose.runner.publish import allowed_path, matches

        settings = config()
        files = rest_pages(f"repos/{os.environ['GITHUB_REPOSITORY']}/pulls/{info['number']}/files")
        changed = {}
        for file in files:
            name = file["filename"]
            if (
                allowed_path(name)
                and matches(name, settings["edit"])
                and file.get("patch")
                and (not settings.get("read") or matches(name, settings["read"]))
            ):
                changed[name] = safe_text(file["patch"], 1500)
            if len(changed) == 6:
                break
        info["diff"] = changed
    path = Path(os.environ["RUNNER_TEMP"]) / "goose-review.json"
    path.write_text(json.dumps(info), encoding="utf-8")
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        print("head=" + info["head"], file=stream)
    print(f"Goose stage: PR #{info['number']} has {len(info['items'])} pending conversations.")


if __name__ == "__main__":
    prepare()
