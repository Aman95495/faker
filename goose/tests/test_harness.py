"""Harness adapters and configurable flow coverage."""

import io
import json
import os
import subprocess
import tempfile
import unittest

from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from goose.runner.agents import ClaudeCodeAgent, GooseAgent, make_agent
from goose.runner.pipeline import model_stage, pipeline
from goose.runner.progress import TransientError, load_flow
from goose.runner.publish import Refusal

CLAUDE = {"harness": "claude-code", "provider": "anthropic", "model": "claude-haiku-5-5"}
CLAUDE.update(key_env="ANTHROPIC_API_KEY", pace_seconds=0)
OK = {"status": "ok", "paths": ["README.rst"], "points": ["Fine."]}


def claude_result(**fields):
    return subprocess.CompletedProcess([], 0, json.dumps({"type": "result", **fields}).encode(), b"")


class ClaudeCodeTests(unittest.TestCase):
    def call(self, *results):
        packet = {"task": "Public task", "evidence": {"README.rst": "text"}, "handoffs": {}}
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_MODEL_API_KEY="mock-key"),
            patch("goose.runner.agents.subprocess.run", side_effect=results) as run,
            redirect_stdout(io.StringIO()),
        ):
            agent = make_agent(Path(temp), CLAUDE)
            self.assertIsInstance(agent, ClaudeCodeAgent)
            try:
                return agent("context", packet), run
            except Exception as error:
                return error, run

    def test_tool_less_call_returns_the_json_answer(self):
        reply, run = self.call(
            claude_result(subtype="success", is_error=False, result="```json\n" + json.dumps(OK) + "\n```")
        )
        self.assertEqual(reply, OK)
        command, kwargs = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertIn("--bare", command)
        self.assertIn(b'"README.rst"', kwargs["input"])
        self.assertEqual(kwargs["env"]["ANTHROPIC_API_KEY"], "mock-key")
        self.assertNotIn("GOOSE_MODEL_API_KEY", kwargs["env"])

    def test_errors_are_classified(self):
        limited = claude_result(subtype="success", is_error=True, result="", api_error_status=429)
        error, _ = self.call(limited)
        self.assertIsInstance(error, TransientError)
        auth = subprocess.CompletedProcess([], 1, json.dumps({"is_error": True, "api_error_status": 401}).encode(), b"")
        error, _ = self.call(auth)
        self.assertIsInstance(error, Refusal)
        self.assertIn("authentication", str(error))
        from goose.runner.agents import provider_error

        gemini = b"Request failed: Bad request (400): API key not valid. Please pass a valid API key."
        self.assertIn("authentication", provider_error(gemini))


class GooseRecipeTests(unittest.TestCase):
    def test_packet_text_cannot_become_recipe_template_syntax(self):
        # Faker evidence is full of format strings such as {{name}}; Goose would read them as recipe parameters.
        packet = {"task": "t", "evidence": {"README.rst": "data_columns=('{{name}}', '{% x %}', '{# c #}')"}}
        settings = dict(CLAUDE, harness="goose", provider="google", key_env="GOOGLE_API_KEY")
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_MODEL_API_KEY="k"),
            patch("goose.runner.agents.subprocess.run") as run,
        ):
            GooseAgent(Path(temp), settings).run(Path(temp), "context", packet)
            recipe = json.loads(Path(run.call_args.args[0][3]).read_text())
        self.assertNotRegex(recipe["prompt"], r"\{[{%#]")
        self.assertEqual(recipe["extensions"], [])
        embedded = json.loads(recipe["prompt"].split("Evidence packet:\n", 1)[1])
        self.assertEqual(embedded, packet)


class TurnLimitTests(unittest.TestCase):
    def test_spent_turns_get_one_repair_then_succeed(self):
        def transcript(status, messages):
            return subprocess.CompletedProcess(
                [],
                1 if status == "error" else 0,
                json.dumps({"metadata": {"status": status}, "messages": messages}).encode(),
                b"",
            )

        tool_call = {"type": "toolRequest", "toolCall": {"value": {"name": "todo__write"}}}
        looped = transcript("error", [{"role": "assistant", "content": [tool_call]}] * 3)
        answered = transcript(
            "completed", [{"role": "assistant", "content": [{"type": "text", "text": json.dumps(OK)}]}]
        )
        settings = dict(CLAUDE, harness="goose", provider="google", key_env="GOOGLE_API_KEY")
        packet = {"task": "t", "evidence": {"README.rst": "x"}, "handoffs": {}}
        prompts, replies = [], [looped, answered]

        def record(command, **_):
            prompts.append(json.loads(Path(command[3]).read_text())["prompt"])
            return replies.pop(0)

        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_MODEL_API_KEY="k"),
            patch("goose.runner.agents.subprocess.run", side_effect=record) as run,
            patch("goose.runner.progress.time.sleep"),
            redirect_stdout(io.StringIO()),
        ):
            agent = make_agent(Path(temp), settings)
            agent.budget = {"calls": 60, "seconds": 3000}  # Synthetic responses omit billing data.
            reply = model_stage("repair-1", "repair", packet, agent, lambda reply: reply)
        self.assertEqual(reply, OK)
        self.assertEqual(run.call_count, 2)
        self.assertIn("call no tools", prompts[1])
        self.assertNotIn("call no tools", prompts[0])


class FlowTests(unittest.TestCase):
    def check(self, flow):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "flow.yml"
            path.write_text(json.dumps(flow))
            return load_flow(path)

    def test_invalid_flows_are_rejected(self):
        good = {"plan": [{"id": "context", "label": "Context"}], "files_from": "context"}
        good.update(edit_handoffs=["context"], pr_notes=[])
        self.assertEqual(self.check(good)["files_from"], "context")
        for broken, reason in (
            (dict(good, plan=[{"id": "edit", "label": "Edit"}]), "reserved"),
            (dict(good, plan=[{"id": "no-prompt-yet", "label": "New"}]), "missing prompt"),
            (dict(good, files_from="brainstorm"), "must name plan stages"),
            (dict(good, extra=1), "expected keys"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.check(broken)

    def test_pipeline_follows_a_custom_flow(self):
        flow = {"plan": [{"id": "context", "label": "Context"}, {"id": "plan-review", "label": "Review"}]}
        flow.update(files_from="context", edit_handoffs=["context"], pr_notes=["context"])
        ask = Mock(
            side_effect=[
                dict(
                    OK,
                    points=["fact", "limit"],
                    kind="maintenance",
                    work=[dict(path="@1", action="Example", check="Check text")],
                ),
                dict(OK, status="revise"),
            ]
        )
        with (
            patch("goose.runner.pipeline.FLOW", flow),
            patch("goose.runner.pipeline.PLAN_STAGES", ("context", "plan-review")),
            patch("goose.runner.pipeline.context", return_value=({"README.rst": "text"}, [])),
            redirect_stdout(io.StringIO()),
        ):
            outcome = pipeline(None, {"edit": ["README.rst"], "focused": [], "full": []}, "Task", ask, Mock())
        self.assertEqual(outcome, (None, "plan revise"))
        self.assertEqual([call.args[0] for call in ask.call_args_list], ["context", "plan-review"])


if __name__ == "__main__":
    unittest.main()
