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
        target = {"name": "main", "commit": {"sha": "b" * 40}}
        api.side_effect = [repo, pr, branch, target, {"user": {"permissions": {"push": False}}}]
        collect.side_effect = lambda repo, number, allowed: [1] if allowed("sam") else []
        info = snapshot("sam/repo", 3)
        self.assertEqual(info["items"], [])
        self.assertEqual(info["target_sha"], "b" * 40)
        self.assertEqual(info["base"], head["sha"])
        api.side_effect = [repo, pr, branch, dict(target, name="other")]
        with self.assertRaises(Refusal):
            snapshot("sam/repo", 3)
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
        # Simulate independent REST reads of successfully persisted replies.
        self.comments = []
        pages = patch("goose.runner.update.rest_pages", side_effect=lambda _: list(self.comments))
        pages.start()
        self.addCleanup(pages.stop)

    def posted(self, endpoint, method, payload):
        identifier = 100 + len(self.comments)
        inline = "/replies" in endpoint
        anchor = "discussion_r" if inline else "issuecomment-"
        comment = dict(
            id=identifier,
            user=dict(type="Bot", login="github-actions[bot]"),
            html_url=f"https://github.com/sam/repo/pull/3#{anchor}{identifier}",
            in_reply_to_id=42 if inline else None,
            body=payload["body"],
        )
        self.comments.append(comment)
        return comment

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.snapshot")
    def test_named_target_moves_while_pr_metadata_is_stale(self, live, api):
        self.info["target_sha"] = "b" * 40
        live.return_value = dict(self.info, target_sha="c" * 40)
        with self.assertRaisesRegex(Refusal, "target"):
            self.run_review()
        api.assert_not_called()

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.snapshot")
    def test_ambiguous_reply_is_not_reposted(self, live, api):
        from goose.runner.progress import TransientError, bounded

        live.return_value = self.info
        api.side_effect = TransientError("response lost")
        with self.assertRaisesRegex(Refusal, "delivery unknown"):
            bounded("publish", lambda _: self.run_review())
        self.assertEqual(api.call_count, 1)

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.snapshot")
    def test_reply_and_retry(self, live, api):
        api.side_effect = self.posted
        live.return_value = self.info
        self.run_review()
        self.assertTrue(api.call_args.args[0].endswith("/pulls/3/comments/42/replies"))
        live.return_value = dict(self.info, items=[])
        self.run_review()
        self.assertEqual(api.call_count, 1)
        for change in (
            dict(description="new scope"),
            dict(head="c" * 40),
            dict(base="c" * 40),
            dict(items=[dict(self.item, key="other")]),
        ):
            live.return_value = dict(self.info, **change)
            with self.assertRaises(Refusal):
                self.run_review()
        self.assertEqual(api.call_count, 1)

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.snapshot")
    def test_links_to_original_feedback(self, live, api):
        api.side_effect = self.posted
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
        checks = {f"{k} {i+1}": "passed" for k in ("focused", "full", "controls") for i in range(len(settings[k]))}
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
        reads = iter([commit, dict(truncated=False, tree=[blob])])
        api.side_effect = lambda *args: self.posted(*args) if len(args) == 3 else next(reads)
        self.run_review()
        self.assertEqual(graphql.call_count, 1)
        api.side_effect = [commit, dict(truncated=False, tree=[])]
        with self.assertRaises(Refusal):
            self.run_review()

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.snapshot")
    def test_receipt_requires_remote_bot_and_exact_version(self, live, api):
        from goose.runner.progress import TransientError

        live.return_value = self.info

        def lost(*args):
            self.posted(*args)
            raise TransientError("lost")

        api.side_effect = lost
        self.run_review()
        live.return_value = dict(self.info, items=[])
        self.run_review()
        self.assertEqual(api.call_count, 1)
        original = self.comments[0]
        for change in (
            dict(user=dict(type="User", login="github-actions[bot]")),
            dict(body="different"),
            dict(in_reply_to_id=1),
        ):
            self.comments[:] = [dict(original, **change)]
            with self.assertRaises(Refusal):
                self.run_review()
        self.comments.clear()
        with self.assertRaises(Refusal):
            self.run_review()
        self.assertEqual(api.call_count, 1)

    @patch("goose.runner.update.api")
    @patch("goose.runner.update.graphql")
    @patch("goose.runner.update.snapshot")
    def test_partial_commit_and_missing_second_reply(self, live, graphql, api):
        from goose.runner.progress import TransientError
        from goose.runner import outcome
        from goose.runner.update import publish_review

        first = self.item["key"]
        keys = [first, "b" * 64, "c" * 64]
        self.info["items"] = [dict(self.item, key=k, root=42 + i) for i, k in enumerate(keys)]
        self.payload.update(
            candidate=dict(files={"a": "b"}),
            answers={k: "Answer" for k in keys},
            actions={k: "implement" for k in keys},
            outstanding=[],
        )
        live.side_effect = [self.info] + [dict(self.info, head="c" * 40)] * 6
        graphql.side_effect = TransientError("lost commit response")

        def send(*args):
            if api.call_count == 1:
                return self.posted(*args)
            raise TransientError("lost reply")

        api.side_effect = send
        w = dict(
            identity={},
            base=self.tree.sha,
            digest="d" * 64,
            expected=outcome.describe(self.payload, "3"),
            reason="ready",
            verification="passed",
            pr="3",
            checkpoint="",
        )
        delivery = outcome.delivery_record(w)
        with patch("goose.runner.update.verify_commit") as verify, patch(
            "goose.runner.update.result_manifest", return_value=[]
        ):
            with self.assertRaisesRegex(Refusal, "delivery unknown"):
                publish_review(self.tree, self.payload, delivery)
        verify.assert_called_once()
        self.assertEqual(graphql.call_count, 1)
        self.assertEqual(api.call_count, 2)
        self.assertEqual(
            [delivery["effects"][k]["state"] for k in ("commit", "branch", *keys)],
            ["confirmed", "confirmed", "confirmed", "unknown", "unattempted"],
        )
        outcome.validate_delivery(delivery, w)
        self.assertEqual(outcome.resolve("completed", "failure", w, delivery)["title"], "Partially delivered")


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
