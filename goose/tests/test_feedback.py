import unittest
from unittest.mock import patch

from goose.runner.feedback import pending, threads
from goose.runner.publish import Refusal


def human(body="Please move the example."):
    return dict(id="comment", databaseId=42, state="SUBMITTED", lastEditedAt=None,
                author={"login": "sam", "__typename": "User"}, body=body)


def conversation(*comments):
    return dict(id="thread", path="README.rst", line=5, isResolved=False, isOutdated=False,
                comments=list(comments or [human()]))


def page(nodes, after=None):
    return {"nodes": nodes, "pageInfo": {"endCursor": after, "hasNextPage": bool(after)}}


class Threads(unittest.TestCase):
    def test_replies_are_idempotent_but_new_feedback_reopens_work(self):
        thread = conversation()
        key = pending(thread, bool)["key"]
        bot = dict(human(f"Reply\n<!-- goose-review:{key} -->"),
                   author={"__typename": "Bot", "login": "github-actions"})
        thread["comments"].append(bot)
        self.assertIsNone(pending(thread, bool))
        thread["comments"].append(dict(human("Move it further down"), id="next"))
        self.assertNotEqual(pending(thread, bool)["key"], key)
        thread["isResolved"] = True
        self.assertIsNone(pending(thread, bool))

    def test_reviewer_and_content_checks(self):
        self.assertIsNone(pending(conversation(), lambda login: False))
        self.assertIsNone(pending(conversation(dict(human(), state="PENDING")), bool))
        with self.assertRaises(Refusal):
            pending(conversation(human("api_key=private")), bool)
        edited = dict(human(), lastEditedAt="new")
        self.assertNotEqual(pending(conversation(edited), bool)["key"], pending(conversation(), bool)["key"])

    @patch("goose.runner.feedback.graphql")
    def test_both_pagination_levels(self, query):
        thread = dict(conversation(), comments=page([human()], "more"))
        query.side_effect = [
            {"repository": {"pullRequest": {"reviewThreads": page([thread], "next")}}},
            {"node": {"comments": page([human("Follow-up")])}},
            {"repository": {"pullRequest": {"reviewThreads": page([])}}},
        ]
        result, = threads("sample/repo", 4)
        self.assertEqual(len(result["comments"]), 2)
        self.assertEqual(query.call_count, 3)

    @patch("goose.runner.feedback.rest_pages")
    def test_summaries_and_general_comments_have_independent_receipts(self, fetch):
        from goose.runner.feedback import discussions

        item = {"id": 1, "user": {"type": "User", "login": "sam"}, "body": "One more change"}
        review = dict(item, state="CHANGES_REQUESTED")
        fetch.side_effect = [[item], [review, dict(review, state="DISMISSED")]]
        first, second = discussions("org/repo", 2, bool)
        self.assertNotEqual(first["key"], second["key"])
        receipt = {"user": {"type": "Bot", "login": "github-actions[bot]"},
                   "body": f"Thanks\n<!-- goose-review:{first['key']} -->"}
        fetch.side_effect = [[item, receipt], [review]]
        self.assertEqual(list(discussions("org/repo", 2, bool)), [second])
