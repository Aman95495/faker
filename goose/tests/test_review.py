import unittest

from unittest.mock import Mock, patch

from goose.runner.publish import Refusal
from goose.runner.review import review_round


class ReviewRoundTests(unittest.TestCase):
    def setUp(self):
        self.tree = Mock(sha="a" * 40, entries={}, text=lambda path: "old\n")
        self.info = dict(
            head=self.tree.sha,
            number=2,
            title="Test",
            items=[
                {"key": "one", "messages": [{"body": "Why?"}]},
                {"key": "two", "messages": [{"body": "Change this."}]},
            ],
        )
        self.ok = dict(status="ok", points=["Verified the example."], paths=["doc"])
        self.agent = Mock()
        self.checks = Mock()

    def run_round(self):
        with patch("goose.runner.review.context", return_value=({"doc": "old"}, [])):
            return review_round(
                self.tree, dict(edit=["doc"], focused=[["check"]], full=[]), self.info, "", self.agent, self.checks
            )

    @patch("goose.runner.review.implement")
    def test_mixed_feedback_and_passed_diff(self, work):
        self.agent.side_effect = [
            dict(self.ok, intents=["question"]),
            dict(self.ok, status="revise", intents=["suggestion", "change"]),
            self.ok,
            self.ok,
        ]
        work.return_value = (
            dict(
                base=self.tree.sha,
                files={"doc": "new\n"},
                outcome="passed",
                task="Change this",
                summary=[],
                history=[dict(attempt=1, review="ok", checks={"focused 1": "passed"})],
            ),
            "passed",
        )
        result = self.run_round()
        self.assertFalse(result["tests_failing"])
        self.assertEqual(set(result["answers"]), {"one", "two"})
        self.assertIn("+new", self.agent.call_args.args[1]["diff"])
        self.assertEqual(result["candidate"]["files"], {"doc": "new\n"})

    @patch("goose.runner.review.implement")
    def test_blocked_checks_have_no_candidate(self, work):
        self.agent.side_effect = [dict(self.ok, status="revise", intents=["change"])] * 2 + [self.ok]
        work.return_value = ({"files": {"doc": "new"}}, "tests_failing")
        result = self.run_round()
        self.assertIsNone(result["candidate"])
        self.assertTrue(result["tests_failing"])
        self.assertIn("tests_failing", result["answers"]["one"])

    def test_verification_without_edit(self):
        self.agent.side_effect = [dict(self.ok, intents=["verify"]), dict(self.ok, intents=["disagree"]), self.ok]
        self.checks.return_value = ({"focused 1": "passed"}, {})
        result = self.run_round()
        self.assertIsNone(result["candidate"])
        self.checks.assert_called_once_with({}, 1)
        self.assertEqual(self.agent.call_args.args[0], "review/verify")
        self.checks.workspace.assert_not_called()

    def test_unanswered_requests_are_retained(self):
        self.agent.side_effect = [
            dict(self.ok, status="needs_clarification"),
            dict(self.ok, status="revise", intents=["change"]),
        ]
        self.assertEqual(set(self.run_round()["outstanding"]), {"one", "two"})
        self.checks.assert_not_called()

    def test_unsafe_or_empty_feedback(self):
        self.agent.return_value = dict(self.ok, status="unsafe")
        with self.assertRaises(Refusal):
            self.run_round()
        self.info["items"] = []
        self.assertIsNone(self.run_round())
        self.checks.assert_not_called()
