import unittest

from unittest.mock import patch

from goose.runner.feedback import pending, threads
from goose.runner.publish import Refusal


def human(body="Please move the example."):
    return dict(
        id="comment",
        databaseId=42,
        state="SUBMITTED",
        lastEditedAt=None,
        author={"login": "sam", "__typename": "User"},
        body=body,
    )


def conversation(*comments):
    return dict(
        id="thread", path="README.rst", line=5, isResolved=False, isOutdated=False, comments=list(comments or [human()])
    )


def page(nodes, after=None):
    return {"nodes": nodes, "pageInfo": {"endCursor": after, "hasNextPage": bool(after)}}


class Threads(unittest.TestCase):
    def test_pending_is_retried_without_losing_receipt(self):
        key = pending(conversation(), bool)["key"]
        digest = "d" * 64
        bot = dict(
            human(f"Reply\\n<!-- goose-pending:{key}:{digest} -->"),
            author={"__typename": "Bot", "login": "github-actions"},
        )
        self.assertEqual(pending(conversation(human(), bot), bool)["last_pending"], digest)

    def test_replies_are_idempotent_but_new_feedback_reopens_work(self):
        thread = conversation()
        key = pending(thread, bool)["key"]
        bot = dict(
            human(f"Reply\n<!-- goose-review:{key} -->"), author={"__typename": "Bot", "login": "github-actions"}
        )
        thread["comments"].append(bot)
        self.assertIsNone(pending(thread, bool))
        thread["comments"].append(dict(human("Move it further down"), id="next"))
        self.assertNotEqual(pending(thread, bool)["key"], key)
        thread["isResolved"] = True
        self.assertIsNone(pending(thread, bool))

    def test_acknowledgement_does_not_hide_an_unanswered_request(self):
        first = pending(conversation(), bool)
        thread = conversation(human(), dict(human("Thanks!"), id="ack"))
        self.assertEqual(pending(thread, bool), first)
        self.assertIsNone(pending(thread, bool, delivered=[first["key"]]))

    def test_reviewer_and_content_checks(self):
        self.assertIsNone(pending(conversation(human("Looks good!")), bool))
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
        (result,) = threads("sample/repo", 4)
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
        receipt = {
            "user": {"type": "Bot", "login": "github-actions[bot]"},
            "body": f"Thanks\n<!-- goose-review:{first['key']} -->",
        }
        fetch.side_effect = [[item, receipt], [review]]
        self.assertEqual(list(discussions("org/repo", 2, bool)), [second])


class TargetTests(unittest.TestCase):
    @patch("goose.runner.feedback.api")
    @patch("goose.runner.feedback.feedback")
    def test_same_repo_and_writer_only(self, collect, api):
        from goose.runner.feedback import snapshot

        repo = {"private": False, "full_name": "sam/repo", "default_branch": "main"}
        head = {"ref": "feature", "repo": repo, "sha": "a" * 40}
        pr = {"head": head, "base": dict(head, ref="main"), "number": 3, "state": "open", "title": "Test"}
        branch = {"protected": False, "name": "feature", "commit": head}
        api.side_effect = [repo, pr, branch, {"user": {"permissions": {"push": False}}}]
        collect.side_effect = lambda repo, number, allowed: [1] if allowed("sam") else []
        self.assertEqual(snapshot("sam/repo", 3)["items"], [])
        for bad in (
            dict(pr, state="closed"),
            dict(pr, head=dict(head, repo=None)),
            dict(pr, head=dict(head, ref="main")),
        ):
            api.side_effect = [repo, bad]
            with self.assertRaises(Refusal):
                snapshot("sam/repo", 3)
        api.side_effect = [repo, pr, dict(branch, protected=True)]
        with self.assertRaises(Refusal):
            snapshot("sam/repo", 3)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        import os

        from unittest.mock import Mock

        from goose.runner.update import publish_review

        env = patch.dict(os.environ, GITHUB_REPOSITORY="sam/repo", GITHUB_RUN_ID="11", GOOSE_PR="3")
        env.start()
        self.addCleanup(env.stop)
        self.item = dict(pending(conversation(), bool), kind="discussion_r")
        self.info = dict(
            items=[self.item], number=3, branch="topic", title="Feature", head="a" * 40, target="main", base="b" * 40
        )
        self.payload = dict(review=self.info, candidate=None, answers={self.item["key"]: "See this section."})
        self.tree = Mock(sha=self.info["head"], entries={})
        self.run_review = lambda: publish_review(self.tree, self.payload)

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.snapshot")
    def test_reply_and_retry(self, live, api):
        live.return_value = self.info
        self.run_review()
        self.assertTrue(api.call_args.args[0].endswith("/pulls/3/comments/42/replies"))
        live.return_value = dict(self.info, items=[])
        self.run_review()
        self.assertEqual(api.call_count, 1)
        for change in (dict(head="c" * 40), dict(base="c" * 40), dict(items=[dict(self.item, key="other")])):
            live.return_value = dict(self.info, **change)
            with self.assertRaises(Refusal):
                self.run_review()
        self.assertEqual(api.call_count, 1)

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.snapshot")
    def test_links_to_original_feedback(self, live, api):
        live.return_value = self.info
        for kind, anchor in (
            ("discussion_r", "discussion_r42"),
            ("issuecomment", "issuecomment-42"),
            ("pullrequestreview", "pullrequestreview-42"),
        ):
            self.item["kind"] = kind
            self.run_review()
            self.assertIn(f"/pull/3#{anchor})", api.call_args.args[2]["body"])

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.graphql")
    @patch("goose.runner.update.snapshot")
    def test_lost_commit_response_rechecks_tree_before_reply(self, live, graphql, api):
        import hashlib

        from goose.runner.progress import TransientError
        from goose.runner.publish import config

        settings = config()
        checks = {f"{k} {i+1}": "passed" for k in ("focused", "full") for i in range(len(settings[k]))}
        self.payload["candidate"] = dict(
            base=self.tree.sha,
            files={"README.rst": "abc"},
            outcome="passed",
            task="Edit",
            summary=[],
            history=[dict(attempt=1, review="ok", checks=checks)],
        )
        live.return_value = self.info
        graphql.side_effect = TransientError("timeout")
        with self.assertRaises(TransientError):
            self.run_review()
        self.assertEqual(graphql.call_args.kwargs["input"]["expectedHeadOid"], self.tree.sha)
        live.return_value = dict(self.info, head="c" * 40)
        commit = dict(
            message="Address review on PR #3 (Goose run 11)", parents=[dict(sha=self.tree.sha)], tree=dict(sha="tree")
        )
        blob = dict(path="README.rst", type="blob", mode="100644", sha=hashlib.sha1(b"blob 3\0abc").hexdigest())
        api.side_effect = [commit, dict(truncated=False, tree=[blob]), {}]
        self.run_review()
        self.assertEqual(graphql.call_count, 1)
        api.side_effect = [commit, dict(truncated=False, tree=[])]
        with self.assertRaises(Refusal):
            self.run_review()


class PrivatePolicy(unittest.TestCase):
    def test_private_execution_requires_approved_settings_and_default_branch(self):
        import os

        from goose.runner.publish import check_visibility

        agent = dict(harness="goose", provider="example", model="internal", key_env="MODEL_KEY")
        with patch.dict(
            os.environ,
            GITHUB_REF="refs/heads/main",
            GOOSE_DEFAULT_BRANCH="main",
            GOOSE_PRIVATE_ENABLED="",
            GOOSE_PRIVATE_AGENT="",
        ):
            check_visibility(False, agent)
            with self.assertRaises(Refusal):
                check_visibility(True, agent)
            os.environ.update(GOOSE_PRIVATE_ENABLED="true", GOOSE_PRIVATE_AGENT="goose/example/internal/MODEL_KEY")
            check_visibility(True, agent)
            with self.assertRaises(Refusal):
                check_visibility(True, dict(agent, model="other"))
            os.environ["GITHUB_REF"] = "refs/heads/untrusted"
            with self.assertRaises(Refusal):
                check_visibility(True, agent)
