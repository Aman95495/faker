"""Read submitted review conversations as untrusted data. Only the publisher writes to GitHub."""

import hashlib
import json
import re

from goose.runner.progress import safe_text, text_error
from goose.runner.publish import Refusal, api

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
    delivered = set(delivered)
    for comment in thread["comments"]:
        author = comment.get("author") or {}
        if comment["state"] != "SUBMITTED":
            continue
        if author.get("__typename") == "Bot" and author.get("login") in ("github-actions", "github-actions[bot]"):
            marker = re.search(r"<!-- goose-review:([a-f0-9]{64}) -->$", comment["body"])
            if marker:
                delivered.add(marker[1])
        elif author.get("__typename") == "User" and authorized(author["login"]):
            history.append(comment)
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
        "root": thread["comments"][0]["databaseId"],
        "path": thread["path"],
        "line": thread["line"],
        "outdated": thread["isOutdated"],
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
    delivered = set()
    for comment in comments:
        author = comment.get("user") or {}
        if author.get("type") == "Bot" and author.get("login") == "github-actions[bot]":
            marker = re.search(r"<!-- goose-review:([a-f0-9]{64}) -->$", comment["body"])
            if marker:
                delivered.add(marker[1])
    for kind, items in (("issuecomment", comments), ("pullrequestreview", rest_pages(f"{root}/pulls/{number}/reviews"))):
        for item in items:
            author = item.get("user") or {}
            body = item.get("body") or ""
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
            yield {"kind": kind, "root": item["id"], "key": key,
                   "messages": [{"author": author["login"], "body": body}]}


def feedback(repository, number, authorized):
    for thread in threads(repository, number):
        item = pending(thread, authorized)
        if item:
            yield dict(item, kind="discussion_r")
    yield from discussions(repository, number, authorized)
