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
VALID = {"status": "ok", "paths": ["README.rst"], "points": ["Document locale normalization."]}


class PlanningHandoffTests(unittest.TestCase):
    def run_pipeline(self, ask):
        with patch("goose.runner.pipeline.context", return_value=(EVIDENCE, [])), redirect_stdout(io.StringIO()):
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
            with patch("goose.runner.agents.time.sleep"), redirect_stdout(io.StringIO()):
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


class EditGateTests(unittest.TestCase):
    BASE = "def f(x):\n    return x\n"

    def tree(self, files):
        return Mock(text=lambda path: files.get(path), validate=Mock())

    def test_syntax_and_anchor_errors_are_precise_and_repairable(self):
        from goose.runner.pipeline import edit_result

        tree = self.tree({"faker/a.py": self.BASE})
        settings = {"edit": ["faker/**/*.py"]}
        broken = {
            "status": "ok",
            "edits": [{"path": "faker/a.py", "old": "    return x\n", "new": "  return x\n    y\n"}],
        }
        with self.assertRaisesRegex(MalformedObservations, r"faker/a.py line 3: .*indent"):
            edit_result(broken, {}, tree, settings)
        missing = {"status": "ok", "edits": [{"path": "faker/a.py", "old": "return  x", "new": "return -x"}]}
        with self.assertRaisesRegex(MalformedObservations, "faker/a.py occurs 0 times"):
            edit_result(missing, {}, tree, settings)
        good = {"status": "ok", "edits": [{"path": "faker/a.py", "old": "return x", "new": "return -x"}]}
        self.assertEqual(edit_result(good, {}, tree, settings)[1], {"faker/a.py": "def f(x):\n    return -x\n"})

    def test_repair_excerpts_include_the_changed_lines_of_a_large_file(self):
        from goose.runner.pipeline import editing_evidence

        base = "".join(f"line {i} keyword\n" if i < 5 else f"line {i}\n" for i in range(800))
        candidate = base.replace("line 700\n", "line 700 CHANGED\n")
        tree = self.tree({"faker/big.py": base})
        excerpts = editing_evidence(tree, {"edit": ["faker/**/*.py"]}, {}, [], {"faker/big.py": candidate}, ["keyword"])
        self.assertTrue(any("line 700 CHANGED" in excerpt for excerpt in excerpts["faker/big.py"]))

    def test_an_unrepaired_bad_edit_spends_one_attempt_instead_of_ending_the_run(self):
        replies = [VALID] * 7 + [{"status": "ok", "edits": [{"path": "README.rst", "old": "absent", "new": "x"}]}] * 2
        replies += [{"status": "needs_clarification", "edits": []}]
        ask = Mock(side_effect=replies)
        tree = self.tree({"README.rst": "Locale names are normalized."})
        with (
            patch("goose.runner.pipeline.context", return_value=(EVIDENCE, [])),
            patch("goose.runner.pipeline.editing_evidence", return_value={"README.rst": ["text"]}),
            redirect_stdout(io.StringIO()),
        ):
            outcome = pipeline(tree, SETTINGS, "Describe locale normalization.", ask, Mock())
        self.assertEqual(outcome, (None, "edit needs clarification"))
        self.assertIn("occurs 0 times", ask.call_args.args[1]["review"][0])
        self.assertEqual(ask.call_args.args[0], "repair")
