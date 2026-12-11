"""Regression coverage for bounded planning handoff repair."""

import io
import unittest

from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from pipeline import InvalidAnswer, MalformedObservations, pipeline

EVIDENCE = {"README.rst": "Locale names are normalized."}
SETTINGS = {"edit": ["README.rst"], "focused": [], "full": []}
VALID = {"status": "ok", "paths": ["README.rst"], "points": ["Document locale normalization."]}


class PlanningHandoffTests(unittest.TestCase):
    def run_pipeline(self, ask):
        with patch("pipeline.context", return_value=(EVIDENCE, [])), redirect_stdout(io.StringIO()):
            return pipeline(None, SETTINGS, "Describe locale normalization.", ask, Mock())

    def test_invalid_observations_are_classified_and_repaired(self):
        cases = (
            ("not a list", "must be an array"),
            ([], "one to four"),
            ([42], "must be a string"),
            ([" "], "must not be empty"),
            (["two\nlines"], "single-line printable"),
            (["x" * 281], "at most 280"),
        )
        for points, reason in cases:
            with self.subTest(reason=reason):
                ask = Mock(
                    side_effect=[
                        dict(VALID, points=points),
                        VALID,
                        dict(VALID, status="needs_clarification"),
                    ]
                )
                self.assertEqual(self.run_pipeline(ask), (None, "plan needs_clarification"))
                first, repair, next_stage = ask.call_args_list
                self.assertEqual(
                    (first.args[0], repair.args[0], next_stage.args[0]), ("context", "context", "brainstorm")
                )
                retry_data = repair.args[1]
                self.assertIn(reason, retry_data["schema_repair"])
                self.assertEqual(retry_data["evidence"], EVIDENCE)
                self.assertNotIn("schema_repair", next_stage.args[1])

    def test_only_one_schema_repair_per_stage(self):
        invalid = dict(VALID, points=["x" * 281])
        for replies in ([invalid, invalid], [invalid, VALID, invalid, invalid]):
            with self.subTest(attempts=len(replies)):
                ask = Mock(side_effect=replies)
                with self.assertRaisesRegex(MalformedObservations, "at most 280"):
                    self.run_pipeline(ask)
                self.assertEqual(ask.call_count, len(replies))

    def test_a_schema_repair_failure_classification_reaches_the_same_stage(self):
        ask = Mock(side_effect=[MalformedObservations("invalid JSON"), VALID, dict(VALID, status="unsafe")])
        self.assertEqual(self.run_pipeline(ask), (None, "plan unsafe"))
        self.assertEqual(ask.call_args_list[1].args[1]["schema_repair"], "invalid JSON")

    def test_trust_failures_are_never_retried(self):
        cases = (
            (dict(VALID, points=[], paths=[".github/workflows/goose.yml"]), "outside its packet"),
            (dict(VALID, points=[], paths=["README.rst", "README.rst"]), "outside its packet"),
            (dict(VALID, points=[{"nested": "ghp_" + "x" * 32}]), "apparent credentials"),
            (dict(VALID, points=[], status="unsafe"), "one to four"),
            (dict(VALID, points=[], status="unknown"), "Invalid stage status"),
            (dict(VALID, points=[], extra="untrusted"), "Invalid stage handoff keys"),
        )
        for result, reason in cases:
            with self.subTest(reason=reason):
                ask = Mock(return_value=result)
                with self.assertRaisesRegex(InvalidAnswer, reason):
                    self.run_pipeline(ask)
                ask.assert_called_once()

    def test_unsafe_handoff_stops_planning(self):
        ask = Mock(return_value=dict(VALID, status="unsafe"))
        self.assertEqual(self.run_pipeline(ask), (None, "plan unsafe"))
        ask.assert_called_once()


if __name__ == "__main__":
    unittest.main()
