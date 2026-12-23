import json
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

    def test_triage_retry_reports_specific_contract_without_echoing_values(self):
        for bad, reason in [
            (dict(intents=["private-value"]), "distinct intents"),
            (dict(intents=["change"], action="private-value"), "Choose action"),
            (dict(intents=["change"], action="implement"), "status revise"),
            (dict(intents=["suggestion"], action="decline"), "assessment"),
            (dict(intents=["verify"], action="answer"), "verification"),
        ]:
            with self.subTest(reason=reason):
                self.agent.reset_mock()
                self.agent.side_effect = [dict(self.ok, **bad)] + [dict(self.ok, intents=["question"])] * 2
                self.run_round()
                correction = self.agent.call_args_list[1].args[1]["schema_repair"]
                self.assertIn(reason, correction)
                self.assertNotIn("private-value", correction)
                self.assertEqual(self.agent.call_count, 3)
                self.checks.assert_not_called()

    def plan(self, *ids):
        return dict(
            self.ok,
            kind="maintenance",
            work=[dict(path="doc", action="Correct example", check="Check example", requests=list(ids))],
        )

    def run_round(self):
        with patch("goose.runner.review.context", return_value=({"doc": "old"}, [])):
            return review_round(
                self.tree, dict(edit=["doc"], focused=[["check"]], full=[]), self.info, "", self.agent, self.checks
            )

    @patch("goose.runner.review.implement")
    def test_mixed_feedback_and_passed_diff(self, work):
        self.agent.side_effect = [
            dict(self.ok, intents=["question"]),
            dict(
                self.ok,
                status="revise",
                intents=["suggestion"],
                action="implement",
                assessment="Clearer naming avoids ambiguity.",
            ),
            self.plan("C1"),
            self.ok,
            dict(self.ok, points=["The revised example now explains why."]),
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
        self.assertIn("now explains why", result["answers"]["one"])
        self.assertEqual(result["candidate"]["files"], {"doc": "new\n"})

    @patch("goose.runner.review.implement")
    def test_blocked_checks_have_no_candidate(self, work):
        self.agent.side_effect = [dict(self.ok, status="revise", intents=["change"])] * 2 + [self.plan("C1", "C2")]
        work.return_value = ({"files": {"doc": "new"}}, "tests_failing")
        result = self.run_round()
        self.assertIsNone(result["candidate"])
        self.assertTrue(result["tests_failing"])
        self.assertIn("tests_failing", result["answers"]["one"])

    def test_same_file_threads_keep_separate_current_excerpts_and_original_diff(self):
        self.tree.entries = {"doc": ("100644", "a" * 40)}
        self.tree.text = lambda p: "\n".join(f"row{i}" for i in range(100))
        self.info["diff"] = {"doc": "+ prior work"}
        for item, line in zip(self.info["items"], (2, 90)):
            item.update(path="doc", line=line)
        self.agent.return_value = dict(self.ok, intents=["question"])
        self.run_round()
        first, last = [call.args[1] for call in self.agent.call_args_list]
        self.assertIn("row1", first["current_excerpt"])
        self.assertNotIn("row89", first["current_excerpt"])
        self.assertIn("row89", last["current_excerpt"])
        self.assertIn("prior work", last["evidence"]["doc"])
        self.checks.assert_not_called()

    @patch("goose.runner.review.implement")
    def test_incomplete_batch_discards_unpublished_verification_claims(self, work):
        self.agent.side_effect = [
            dict(self.ok, status="revise", intents=["change"]),
            dict(self.ok, intents=["verify"]),
            self.plan("C1"),
            dict(self.ok, points=["Changed this example"]),
            dict(self.ok, status="revise", points=["Cannot verify"]),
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
        self.assertIsNone(result["candidate"])
        self.assertEqual(set(result["outstanding"]), {"one", "two"})
        self.assertNotIn("Changed this example", str(result["answers"]))

    @patch("goose.runner.review.implement")
    def test_user_gets_actual_edit_question_in_blocked_round(self, work):
        self.agent.side_effect = [dict(self.ok, status="revise", intents=["change"])] * 2 + [self.plan("C1", "C2")]

        def clarify(tree, settings, packet, ask, checks, state, team, review_round):
            state["question"] = "Which default should remain?"
            return None, "edit needs clarification"

        work.side_effect = clarify
        result = self.run_round()
        self.assertIsNone(result["candidate"])
        self.assertEqual(result["answers"]["one"], "Which default should remain?")
        self.assertEqual(len(result["outstanding"]), 2)

    def test_requested_change_can_be_declined_and_uncertainty_stops_writes(self):
        self.agent.side_effect = [
            dict(
                self.ok,
                intents=["change", "suggestion"],
                action="decline",
                confidence="high",
                assessment="Caching here would retain stale data.",
                points=["The caller already caches."],
            ),
            dict(self.ok, intents=["question"], action="answer", confidence="low"),
        ]
        with patch("goose.runner.review.emit") as emit:
            result = self.run_round()
        rows = [json.loads(c.args[3][0][1]) for c in emit.call_args_list if c.args[2] == "Feedback assessed"]
        self.assertEqual([row["action"] for row in rows], ["decline", "clarify"])
        self.assertEqual(rows[0]["points"], ["The caller already caches."])
        self.assertIn("stale data", rows[0]["assessment"])
        self.assertEqual(rows[1]["confidence"], "low")
        self.assertIsNone(result["candidate"])
        self.assertIn("stale data", result["answers"]["one"])
        self.assertEqual(result["outstanding"], ["two"])
        self.checks.workspace.assert_not_called()
        self.checks.assert_not_called()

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
