"""Regression coverage for bounded planning handoff repair."""

import io
import json
import os
import subprocess
import tempfile
import unittest

from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from goose.runner.agents import GooseAgent
from goose.runner.pipeline import InvalidAnswer, MalformedObservations, model_stage, pipeline
from goose.runner.publish import Refusal

EVIDENCE = {"README.rst": "Locale names are normalized."}
SETTINGS = {"edit": ["README.rst"], "focused": [], "full": []}
AGENT = {"harness": "goose", "provider": "google", "model": "m", "key_env": "GOOGLE_API_KEY", "pace_seconds": 0}
VALID = {"status": "ok", "paths": ["README.rst"], "points": ["Document locale normalization.", "No gaps."]}


class PlanningHandoffTests(unittest.TestCase):
    def run_pipeline(self, ask):
        with patch("goose.runner.pipeline.context", return_value=(EVIDENCE, [])), redirect_stdout(io.StringIO()):
            return pipeline(None, SETTINGS, "Describe locale normalization.", ask, Mock())

    def test_citation_ids_resolve_only_inside_the_current_packet(self):
        ask = Mock(side_effect=[dict(VALID, paths=["@1"]), dict(VALID, status="revise")])
        self.assertEqual(self.run_pipeline(ask), (None, "plan revise"))
        self.assertEqual(ask.call_args.args[1]["handoffs"]["context"]["paths"], ["README.rst"])
        for paths, why in (
            (["@2"], "unknown file"),
            (["@1", "README.rst"], "duplicate citation"),
            ([{}], "invalid citation type"),
        ):
            ask = Mock(return_value=dict(VALID, paths=paths))
            with self.assertRaisesRegex(InvalidAnswer, why):
                self.run_pipeline(ask)
            self.assertEqual(ask.call_count, 1)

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

    def test_provider_parser_repairs_bad_json_and_stops_for_malformed_unsafe(self):
        def completed(text):
            transcript = {
                "metadata": {"status": "completed"},
                "messages": [
                    {"role": "assistant", "content": [{"type": "text", "text": text}]},
                ],
            }
            return subprocess.CompletedProcess([], 0, json.dumps(transcript).encode(), b"")

        packet = {"task": "Public task", "evidence": EVIDENCE, "handoffs": {}}
        with tempfile.TemporaryDirectory() as temp, patch.dict(
            os.environ, RUNNER_TEMP=temp, GOOSE_MODEL_API_KEY="mock"
        ):
            ask = GooseAgent(Path(temp), AGENT)
            ask.budget = {"calls": 60, "seconds": 3000}  # Synthetic responses omit billing data.
            with patch("goose.runner.agents.time.sleep"), redirect_stdout(io.StringIO()) as output:
                with patch(
                    "goose.runner.agents.subprocess.run", return_value=completed('{"points":["untrusted sample')
                ):
                    with self.assertRaises(MalformedObservations):
                        ask("context", packet)
                    self.assertIn("JSON incomplete offset=", output.getvalue())
                    self.assertNotIn("untrusted sample", output.getvalue())
                with patch(
                    "goose.runner.agents.subprocess.run",
                    side_effect=[completed('{"status":'), completed(json.dumps(VALID))],
                ) as run:
                    self.assertEqual(model_stage("edit", "edit", packet, ask, lambda reply: reply), VALID)
                    self.assertEqual(run.call_count, 2)
                with patch("goose.runner.agents.subprocess.run", return_value=completed('{"status":"unsafe",')) as run:
                    with self.assertRaisesRegex(Refusal, "malformed stop"):
                        model_stage("edit", "edit", packet, ask, lambda reply: reply)
                    run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
