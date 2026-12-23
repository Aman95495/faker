import io
import json
import os
import subprocess
import tempfile
import unittest

from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from goose.runner import usage, progress, outcome
from goose.runner.agents import AdmissionDenied, make_agent
from goose.runner.pipeline import model_stage
from goose.runner.vertex import vertex_session
from goose.tests.test_harness import CLAUDE, OK, claude_result
from goose.tests.test_vertex import SETTINGS, post


class Accounting(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.events = self.root / "events"
        self.enterContext(
            patch.dict(
                os.environ,
                RUNNER_TEMP=temp.name,
                GOOSE_EVENTS=str(self.events),
                GOOSE_MODEL_API_KEY="test",
                GOOSE_PRIVATE_VERTEX_API_KEY="test",
                GOOSE_PRIVATE="true",
                GITHUB_RUN_ID="19",
                GITHUB_RUN_ATTEMPT="3",
                GITHUB_REPOSITORY="org/repo",
                GITHUB_SHA="b" * 40,
                GITHUB_WORKFLOW_REF="org/repo/.github/workflows/goose.yml@refs/heads/main",
                GOOSE_TESTED_BASE="a" * 40,
                GOOSE_PR="",
            )
        )
        self.enterContext(redirect_stdout(io.StringIO()))
        self.agent = make_agent(self.root, CLAUDE)
        self.agent.budget = {}
        self.packet = dict(task="test", evidence={}, handoffs={})

    def entries(self):
        return [json.loads(s) for s in self.events.read_text().splitlines()]

    def test_states_and_dimensions(self):
        for sample, state in [
            (None, "unavailable"),
            ({}, "unavailable"),
            ({"totalTokenCount": 10}, "partial"),
            ({"promptTokenCount": True}, "malformed"),
            ({"promptTokenCount": 10, "totalTokenCount": 2}, "malformed"),
            ({"promptTokenCount": 0, "totalTokenCount": 0}, "full"),
            ({"promptTokenCount": 2, "totalTokenCount": 9, "candidatesTokenCount": 1}, "partial"),
        ]:
            row = usage.observation("edit", SETTINGS, sample, "s", "id")
            self.assertEqual(row["metering"], state)
            if state == "unavailable":
                self.assertNotIn("tokens", row)
            if state != "full":
                self.assertNotIn("nano_usd", row)
        sample = dict(
            promptTokenCount=10,
            cachedContentTokenCount=3,
            candidatesTokenCount=5,
            thoughtsTokenCount=2,
            toolUsePromptTokenCount=4,
            totalTokenCount=21,
            private="secret",
        )
        obs = usage.observation("edit", SETTINGS, sample, "s", "id")
        self.assertEqual((obs["thinking"], obs["tools"], obs["cached"], obs["price"]), (2, 4, 3, "estimated"))
        self.assertNotIn("private", obs["raw"])
        self.assertEqual(
            usage.observation("edit", dict(SETTINGS, model="other"), sample, "s", "id")["price"], "unavailable"
        )

    def test_cli_reported_zero_and_missing(self):
        def parse(x):
            return usage.observation("edit", CLAUDE, usage.cli_usage(json.dumps(x), "claude-code"), "session", "id")

        self.assertEqual(parse(dict(total_cost_usd=0))["price"], "reported")
        self.assertEqual(parse(dict(usage=dict(input_tokens="12")))["metering"], "malformed")
        self.assertEqual(parse(dict(usage=dict(output_tokens=2)))["metering"], "partial")
        self.assertEqual(parse({})["price"], "unavailable")
        self.assertEqual(parse(dict(total_cost_usd=-1))["price"], "malformed")

    def test_roles_sessions_replay_and_wrong_attempt(self):
        a = self.agent
        a.admit()
        for n in ("one", "one", "two"):
            a.measure("swarm/manager", dict(tokens=6, input=4, output=2, nano_usd=90), n)
        a.admit()
        a.measure("swarm/tester", {}, "three")
        self.assertEqual(a.samples, 3)
        self.assertEqual(a.totals["tokens"], 12)
        state = {"run": "19", "attempt": 3}
        for event in self.entries() * 2:
            usage.accumulate(state, event)
        u = state["usage"]
        self.assertEqual(len(u["sessions"]), 2)
        self.assertEqual(u["roles"]["swarm/manager"]["units"], 2)
        self.assertEqual((u["reported_nano"], u["estimated_nano"], u["measured"], u["unavailable"]), (180, 0, 2, 1))
        other = {"run": "19", "attempt": 4}
        usage.accumulate(other, self.entries()[0])
        self.assertNotIn("usage", other)
        self.assertTrue(other["incomplete"])

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_guard_inside_session(self, https):
        response = https.return_value.getresponse.return_value
        response.status = 200
        response.read1.side_effect = [
            b'data: {"usageMetadata":{"totalTokenCount":6}}\n',
            b"",
            b'data: {"usageMetadata":{"totalTokenCount":7}}\n',
            b"",
        ]
        env = {}
        a = self.agent
        a.budget = {"tokens": 12}
        a.admit()

        def meter(raw):
            a.measure("edit", dict(tokens=raw["totalTokenCount"]))

        with self.assertRaisesRegex(AdmissionDenied, "exhausted"):
            with vertex_session(
                env, "fixture", SETTINGS["model"], meter=meter, guard=lambda: a.check_budget(request=True)
            ):
                self.assertEqual([post(env)[0] for _ in range(3)], [200, 200, 403])
        self.assertEqual(https.call_count, 2)
        self.assertEqual(a.measured["tokens"], 13)
        self.assertEqual(a.totals["overshoot"], 1)
        self.assertIn("exceeded", self.events.read_text())

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_vertex_forecast_before_forward(self, https):
        with patch.dict(os.environ, GOOSE_PRIVATE_VERTEX_API_KEY="fixture"):
            agent = make_agent(self.root, SETTINGS)
        agent.budget = {"cost_microusd": 100000}
        agent.admit_vertex(b"{}")
        self.assertEqual(agent.measured["cost_microusd"], 0)
        agent.measured["cost_microusd"] = 99999
        env = {}
        with self.assertRaisesRegex(AdmissionDenied, "remaining budget"):
            with vertex_session(env, "fixture", SETTINGS["model"], admit_body=agent.admit_vertex):
                self.assertEqual(post(env)[0], 403)
        https.assert_not_called()
        with self.assertRaisesRegex(AdmissionDenied, "limit unavailable"):
            agent.admit_vertex(b'{"generationConfig":{"maxOutputTokens":0}}')
        agent.unmeasured.add("cost_microusd")
        with self.assertRaisesRegex(AdmissionDenied, "usage unavailable"):
            agent.admit_vertex(b"{}")

    def test_timeout_preserves_received_metadata(self):
        partial = b'{"usage":{"input_tokens":3,"output_tokens":8},"total_cost_usd":0.01}'
        with patch.object(self.agent, "run", side_effect=subprocess.TimeoutExpired("fake", 2, output=partial)):
            with self.assertRaises(progress.TransientError):
                self.agent("context", self.packet)
        self.assertEqual(self.agent.totals["tokens"], 11)
        self.assertEqual(self.agent.samples, 1)

    def test_exception_after_observation_does_not_double_count(self):
        def interrupted(*args):
            self.agent.measure("context", dict(tokens=22))
            raise OSError("finalization")

        with patch.object(self.agent, "run", side_effect=interrupted), self.assertRaises(OSError):
            self.agent("context", self.packet)
        self.assertEqual(self.agent.samples, 1)
        self.assertEqual(self.agent.totals["tokens"], 22)

    @patch("goose.runner.progress.time.sleep")
    def test_missing_price_suppresses_retry_and_preserves_trigger(self, sleep):
        a = self.agent
        a.budget = {"cost_microusd": 100}
        with patch.object(a, "run", side_effect=progress.TransientError("interrupted")) as call:
            with self.assertRaisesRegex(AdmissionDenied, "usage unavailable") as caught:
                model_stage("context", "context", self.packet, a, lambda x: x)
        self.assertIn("interrupted", str(caught.exception.__cause__))
        self.assertEqual(call.call_count, 1)
        self.assertEqual([e["retry"]["state"] for e in self.entries() if "retry" in e], ["considered", "suppressed"])

    @patch("goose.runner.progress.time.sleep")
    def test_admitted_retries_and_limit(self, sleep):
        success = claude_result(subtype="success", result=json.dumps(OK), usage=dict(input_tokens=1, output_tokens=2))
        with patch(
            "goose.runner.agents.subprocess.run",
            side_effect=[progress.TransientError("busy"), progress.TransientError("busy"), success],
        ) as call:
            self.assertEqual(model_stage("context", "context", self.packet, self.agent, lambda x: x), OK)
        self.assertEqual(call.call_count, 3)
        phases = ["considered", "scheduled", "admitted", "started"]
        self.assertEqual(
            [e["retry"]["state"] for e in self.entries() if "retry" in e], phases + ["failed"] + phases + ["completed"]
        )

    def test_work_receipt_preserves_unknown(self):
        def work(report):
            os.environ["GOOSE_MODEL_API_KEY"] = "fixture"
            a = make_agent(self.root, CLAUDE)
            a.budget = {"tokens": 1}
            a.admit()
            a.measure("review/triage", {})
            a.admit()

        with self.assertRaises(AdmissionDenied):
            outcome.run_work(work)
        w = json.loads((self.root / "goose-work.json").read_bytes())
        self.assertEqual(w["reason"], "usage_unknown")
        self.assertEqual(w["accounting"]["unknown"], 1)
        self.assertEqual(w["accounting"]["measured"], 0)
        self.assertFalse(outcome.resolve("completed", "failure", w)["success"])
        from goose.runner.recovery import allowance

        self.assertIn("new allowance", allowance())
        self.assertIn("unknown usage stays unknown", allowance())

    def test_interrupted_vertex_stream_preserves_partial_known_totals(self):
        sample = {"promptTokenCount": 9, "candidatesTokenCount": 1, "totalTokenCount": 10, "interrupted": True}
        row = usage.observation("edit", SETTINGS, sample, "session", "id")
        self.assertEqual((row["tokens"], row["metering"], row["price"]), (10, "partial", "unavailable"))
        self.agent.budget = {"tokens": 50}
        self.agent.measure("edit", dict(tokens=10, interrupted=True))
        with self.assertRaisesRegex(AdmissionDenied, "unavailable"):
            self.agent.admit()

    def test_session_limit_stops_before_retry_or_second_worker(self):
        a = self.agent
        a.remaining_calls = 1
        with patch.object(a, "run", side_effect=progress.TransientError("service error")) as call:
            with self.assertRaisesRegex(AdmissionDenied, "invocation budget exhausted"):
                model_stage("context", "context", self.packet, a, lambda x: x)
            with self.assertRaisesRegex(AdmissionDenied, "invocation budget exhausted"):
                a("swarm/tester", self.packet)
        self.assertEqual(call.call_count, 1)
        self.assertNotIn("Retry started", self.events.read_text())

    def test_time_limit_rechecked_after_pacing(self):
        a = self.agent
        a.next_call = 5
        a.run_deadline = 6
        with patch("goose.runner.agents.time.monotonic", side_effect=[1, 2, 7]), patch(
            "goose.runner.agents.time.sleep"
        ), patch.object(a, "run") as call:
            with self.assertRaisesRegex(AdmissionDenied, "time budget"):
                a("context", self.packet)
        call.assert_not_called()
        self.assertEqual(a.samples, 0)

    def test_recipe_failure_is_not_a_started_retry(self):
        with patch("goose.runner.progress.time.sleep"), patch.object(
            self.agent, "run", side_effect=[progress.TransientError("busy"), OSError("recipe")]
        ):
            with self.assertRaises(OSError):
                model_stage("context", "context", self.packet, self.agent, lambda x: x)
        self.assertEqual(
            [e["retry"]["state"] for e in self.entries() if "retry" in e], ["considered", "scheduled", "suppressed"]
        )
