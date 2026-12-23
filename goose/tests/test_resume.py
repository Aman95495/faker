"""Checkpoint resume, task text and prompt file coverage."""

import io
import json
import tempfile
import unittest

from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from goose.runner.pipeline import PLAN_STAGES, load_checkpoint, pipeline, save_checkpoint
from goose.runner.progress import text_error
from goose.runner.publish import GOOSE, Refusal

EVIDENCE = {"README.rst": "Locale names are normalized."}
SETTINGS = {"edit": ["README.rst"], "focused": [], "full": [["check"]]}
OK = {"status": "ok", "paths": ["README.rst"], "points": ["Document locale normalization.", "Missing locale."]}


def run(ask, saved=None, state=None):
    with patch("goose.runner.pipeline.context", return_value=(EVIDENCE, [])), redirect_stdout(io.StringIO()) as out:
        return pipeline(None, SETTINGS, "Describe locale normalization.", ask, Mock(), saved, state), out.getvalue()


class ResumeTests(unittest.TestCase):
    def test_clarification_resumes_at_the_stage_that_asked(self):
        question = dict(OK, status="needs_clarification", points=["Which locale should the example use?"])
        state = {}
        ask = Mock(side_effect=[OK, dict(OK, points=["one", "two", "A: first"]), question])
        (result, outcome), output = run(ask, state=state)
        self.assertEqual((result, outcome), (None, "plan needs_clarification"))
        self.assertIn("Goose question: Which locale should the example use?", output)
        self.assertEqual(list(state["handoffs"]), ["context", "brainstorm"])

        saved = {"handoffs": state["handoffs"], "clarifications": ["Use en_US."]}
        ask = Mock(return_value=dict(OK, status="revise"))
        (result, outcome), _ = run(ask, saved)
        self.assertEqual(outcome, "plan revise")
        stage, packet = ask.call_args.args
        self.assertEqual(stage, "think-before-coding")
        self.assertEqual(packet["clarifications"], ["Use en_US."])
        self.assertEqual(list(packet["handoffs"]), ["context", "brainstorm"])

    def test_restored_handoffs_are_revalidated_against_this_runs_evidence(self):
        stale = dict(OK, paths=["docs/removed.rst"])
        saved = {"handoffs": {"context": OK, "brainstorm": stale, "think-before-coding": OK}}
        ask = Mock(return_value=dict(OK, status="needs_clarification"))
        run(ask, saved)
        self.assertEqual(ask.call_args.args[0], "brainstorm")
        self.assertEqual(list(ask.call_args.args[1]["handoffs"]), ["context"])

    def test_edit_feedback_is_restored_only_after_a_complete_plan(self):
        saved = {
            "handoffs": {
                stage: dict(
                    OK,
                    **(
                        dict(
                            kind="maintenance", work=[dict(path="README.rst", action="Example", check="Verify example")]
                        )
                        if stage == "surgical-changes"
                        else {}
                    ),
                    points={
                        "brainstorm": ["one", "two", "A: one"],
                        "simplicity-first": ["one", "two", "three"],
                        "goal-driven-execution": ["a - verify: one", "b - verify: two"],
                        "plan-review": ["R1: done", "R2: done"],
                    }.get(stage, OK["points"]),
                )
                for stage in PLAN_STAGES
            },
            "feedback": ["Keep the example under ten lines."],
            "failures": {"full 1": "AssertionError in test_proxy"},
        }
        ask = Mock(return_value={"status": "needs_clarification", "points": ["Which seed?"]})
        (_, outcome), _ = run(ask, saved)
        self.assertEqual(outcome, "edit needs clarification")
        stage, packet = ask.call_args.args
        self.assertEqual(stage, "edit")
        self.assertEqual(packet["review"], saved["feedback"])
        self.assertEqual(packet["failed_checks"], saved["failures"])

        bad = dict(saved, failures={"rm -rf": "x"}, feedback=["x" * 281])
        run(ask, bad)
        self.assertEqual((ask.call_args.args[1]["review"], ask.call_args.args[1]["failed_checks"]), ([], {}))

    def test_edit_clarification_rebuilds_instead_of_reusing_an_invalid_plan(self):
        for outcome in ("edit needs clarification", "change review needs_clarification"):
            saved = {"handoffs": {"context": OK}, "outcome": outcome, "clarifications": ["Use the new parser."]}
            ask = Mock(return_value=dict(OK, status="revise"))
            run(ask, saved)
            self.assertEqual(ask.call_args.args[0], "context")
            self.assertEqual(ask.call_args.args[1]["clarifications"], saved["clarifications"])

    def test_old_inline_citations_replan_even_on_same_base(self):
        saved = {"handoffs": {"context": dict(OK, points=["Inspect @1", "Limits"])}}
        ask = Mock(return_value=dict(OK, status="revise"))
        run(ask, saved)
        self.assertEqual(ask.call_args.args[0], "context")

    def test_changed_base_replans_even_when_paths_match(self):
        saved = {"base": "a" * 40, "handoffs": {"context": OK}, "clarifications": ["Use en_US."]}
        ask = Mock(return_value=dict(OK, status="revise"))
        state = {}
        with patch("goose.runner.pipeline.context", return_value=(EVIDENCE, [])), redirect_stdout(io.StringIO()):
            pipeline(Mock(sha="b" * 40), SETTINGS, "task", ask, Mock(), saved, state)
        self.assertEqual(ask.call_args.args[0], "context")
        self.assertEqual(ask.call_args.args[1]["clarifications"], saved["clarifications"])
        self.assertEqual(state["base"], "b" * 40)

    def test_unsafe_stops_are_marked_not_resumable(self):
        state = {}
        run(Mock(return_value=dict(OK, status="unsafe")), state=state)
        self.assertTrue(state["unsafe"])

    def test_checkpoint_round_trip_and_rejection(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "checkpoint.json"
            save_checkpoint(path, "Task\nsecond line", ["Use en_US."], {"handoffs": {"context": OK}}, "plan revise")
            data = load_checkpoint(path)
            self.assertEqual((data["task"], data["clarifications"]), ("Task\nsecond line", ["Use en_US."]))
            self.assertNotIn("files", data)
            for broken in ("{}", "not json", json.dumps(dict(data, task="")), json.dumps(dict(data, version=99))):
                path.write_text(broken)
                with self.assertRaises(Refusal):
                    load_checkpoint(path)


class TextTests(unittest.TestCase):
    def test_task_text_rules(self):
        self.assertIsNone(text_error("# Spec\n\n\tIndented line\n- item"))
        self.assertIn("empty", text_error(" \n "))
        self.assertIn("control", text_error("bell\x07"))
        self.assertIn("credentials", text_error("key AIza" + "x" * 35))
        self.assertIn("exceeds", text_error("x" * 4001, 4000))

    def test_prompt_files_fit_the_recipe(self):
        for path in sorted((GOOSE / "prompts").glob("*/*.md")):
            with self.subTest(prompt=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertTrue(0 < len(text) <= 6000)
                # Goose renders recipe prompts as templates.
                self.assertNotRegex(text, r"\{[{%#]")
        self.assertEqual(
            {path.stem for path in (GOOSE / "prompts" / "singleAgent").glob("*.md")},
            {*PLAN_STAGES, "edit", "repair", "change-review"},
        )


if __name__ == "__main__":
    unittest.main()
