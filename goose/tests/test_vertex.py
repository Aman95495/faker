"""Use a real loopback connection with a fake upstream. No Google credentials required."""

import http.client
import json
import os
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from goose.runner.agents import GooseAgent, parse_reply
from goose.runner.contracts import vertex_schema
from goose.runner.publish import Refusal, config
from goose.runner.vertex import report_finish, structured_request, vertex_session

MODEL = "gemini-3.8-flash"
SETTINGS = dict(provider="vertex-express", model=MODEL, key_env="GOOGLE_API_KEY", harness="goose", pace_seconds=0)
PATH = f"/v1beta/models/{MODEL}:streamGenerateContent?alt=sse"


def post(env, path=PATH, token=None, body=b"{}"):
    url = urlsplit(env["GOOGLE_HOST"])
    assert url.hostname == "127.0.0.1"
    conn = http.client.HTTPConnection(url.hostname, url.port, timeout=3)
    try:
        conn.request("POST", path, body, {"x-goog-api-key": token or env["GOOGLE_API_KEY"]})
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


class VertexTests(unittest.TestCase):
    def test_wire_contracts(self):
        original = {
            "tools": [{}],
            "toolConfig": {},
            "generationConfig": {"maxOutputTokens": 1000},
            "contents": [{"parts": [{"text": "task"}]}],
        }
        for stage, extra in [
            ("context", []),
            ("change-review", []),
            ("review/triage", ["intents", "confidence", "assessment", "action"]),
            ("swarm/manager", ["target", "kind", "work"]),
            ("surgical-changes", ["kind", "work"]),
            ("review/group", ["kind", "work"]),
            ("swarm/coordinate", ["target", "assignments"]),
        ]:
            wire = json.loads(structured_request(json.dumps(original), MODEL, vertex_schema(stage, ["tester", "plan"])))
            self.assertNotIn("tools", wire)
            self.assertNotIn("toolConfig", wire)
            self.assertEqual(wire["contents"], original["contents"])
            generation = wire["generationConfig"]
            self.assertEqual(generation["responseMimeType"], "application/json")
            self.assertEqual(generation["thinkingConfig"]["thinkingLevel"], "LOW")
            self.assertEqual(generation["maxOutputTokens"], 4096)
            schema = generation["responseSchema"]
            self.assertEqual(set(schema["properties"]), {"status", "points", "paths", *extra})
            self.assertIn("unsafe", schema["properties"]["status"]["enum"])

    @patch("goose.runner.vertex.log")
    def test_finish_logging_omits_text_and_unknown_values(self, log):
        report_finish(
            b'data: {"candidates":[{"finishReason":"MAX_TOKENS","text":"secret"}],"usageMetadata":{"thoughtsTokenCount":957,"candidatesTokenCount":"private"}}'
        )
        report_finish(b'data: {"candidates":[{"finishReason":"sensitive"}]}')
        log.assert_called_once_with("check", "Vertex finish MAX_TOKENS thoughtsTokenCount=957")

    def test_duplicate_verdict_is_never_accepted(self):
        with self.assertRaises(Refusal):
            parse_reply('{"status":"unsafe","status":"ok"}')

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_workspace_stream_preserves_tool_request(self, https):
        upstream = https.return_value
        upstream.getresponse.return_value.status = 200
        upstream.getresponse.return_value.read1.side_effect = [
            b'data: {"candidates":[{"finishReason":"MAX_',
            b'TOKENS","text":"private"}]}\n',
            b"",
        ]
        body = b'{"tools":[{"functionDeclarations":[{"name":"read_file"}]}],"toolConfig":{},"contents":[]}'
        env = {}
        with patch("goose.runner.vertex.log") as log, vertex_session(env, "example", MODEL):
            self.assertEqual(post(env, body=body)[0], 200)
        self.assertEqual(upstream.request.call_args.args[2], body)
        log.assert_called_once_with("check", "Vertex finish MAX_TOKENS")

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_editor_and_manager_effort_preserves_tools_and_limits(self, https):
        import subprocess

        upstream = https.return_value
        reply = upstream.getresponse.return_value
        reply.status = 200
        original = {
            "tools": [{"functionDeclarations": [{"name": "read_file"}]}],
            "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
            "contents": [{"parts": [{"text": "Example"}]}],
            "generationConfig": {"maxOutputTokens": 8192, "temperature": 0.3},
        }

        def invoke(*args, env, **kwargs):
            reply.read1.side_effect = [b"data: {}\n", b""]
            self.assertEqual(post(env, body=json.dumps(original).encode())[0], 200)
            return subprocess.CompletedProcess([], 0, stdout=b"", stderr=b"")

        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_PRIVATE="true", GOOSE_PRIVATE_VERTEX_API_KEY="example"),
            patch("goose.runner.agents.subprocess.run", side_effect=invoke),
        ):
            agent = GooseAgent(Path(temp), SETTINGS)
            agent.budget = {"calls": 60, "seconds": 3000}  # Synthetic responses omit billing data.
            for stage in (
                "edit",
                "repair",
                "swarm/manager",
                "review/edit",
                "review/repair",
                "swarm/implementer",
                "swarm/tester",
            ):
                with self.subTest(stage=stage), tempfile.TemporaryDirectory() as directory:
                    agent.run(
                        Path(directory), stage, {"task": "Example", "available": ["self"]}, workspace=["workspace"]
                    )
                    sent = json.loads(upstream.request.call_args.args[2])
                    if stage in ("edit", "repair", "swarm/manager", "review/edit", "review/repair"):
                        self.assertEqual(sent["generationConfig"].pop("thinkingConfig"), {"thinkingLevel": "LOW"})
                    self.assertEqual(sent, original)

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_workspace_limit_is_specific_to_last_response(self, https):
        import subprocess

        from goose.runner.agents import OUTPUT_LIMIT
        from goose.runner.pipeline import session_result

        reply = https.return_value.getresponse.return_value
        reply.status = 200
        limited = b'data: {"candidates":[{"finishReason":"MAX_TOKENS"}]}'
        stopped = b'data: {"candidates":[{"finishReason":"STOP"}]}'
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_PRIVATE="true", GOOSE_PRIVATE_VERTEX_API_KEY="example"),
            patch("goose.runner.agents.subprocess.run") as run,
        ):
            agent = GooseAgent(Path(temp), SETTINGS)
            agent.budget = {"calls": 60, "seconds": 3000}  # Synthetic responses omit billing data.
            for sequence in ((limited,), (limited, stopped), (limited, b"data: {}")):

                def invoke(*args, env, **kwargs):
                    self.assertEqual(env["GOOSE_MAX_TOKENS"], "8192")
                    for event in sequence:
                        reply.read1.side_effect = [event, b""]
                        self.assertEqual(post(env)[0], 200)
                    return subprocess.CompletedProcess([], 0, stdout=b"invalid", stderr=b"")

                run.side_effect = invoke
                result = agent("edit", {"task": "Example"}, workspace=["workspace"])
                self.assertEqual(session_result(result)["error"] == OUTPUT_LIMIT, sequence[-1] == limited)
            untrusted = session_result(dict(status="ok", error="sensitive untrusted detail"))
            self.assertNotIn("sensitive", untrusted["error"])

    def test_requires_dedicated_private_key(self):
        for private, key in (("true", ""), ("false", "example")):
            with patch.dict(
                os.environ,
                RUNNER_TEMP=".",
                GOOSE_PRIVATE=private,
                GOOSE_MODEL_API_KEY="old",
                GOOSE_PRIVATE_VERTEX_API_KEY=key,
            ):
                with self.assertRaises(Refusal):
                    GooseAgent(Path("."), SETTINGS)

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_stream(self, https):
        upstream = https.return_value
        reply = upstream.getresponse.return_value
        reply.status = 200
        reply.read1.side_effect = [b"data: ", b"{}\n\n", b""]
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_PRIVATE="true", GOOSE_PRIVATE_VERTEX_API_KEY="example"),
            patch("goose.runner.agents.subprocess.run") as run,
        ):

            def invoke(*args, env, **kwargs):
                self.assertEqual(env["GOOSE_MAX_TOKENS"], "4096")
                self.assertEqual(env["GOOSE_PROVIDER"], "google")
                self.assertNotIn("example", env.values())
                self.assertEqual(post(env, token="wrong")[0], 403)
                self.assertEqual(post(env, path="/other")[0], 403)
                https.assert_not_called()
                self.assertEqual(post(env), (200, b"data: {}\n\n"))
                return type("Success", (), {"returncode": 0})()

            run.side_effect = invoke
            GooseAgent(Path(temp), SETTINGS).run(Path(temp), "context", {"task": "Example"})
        https.assert_called_once_with("aiplatform.googleapis.com", timeout=100)
        upstream.request.assert_called_once_with(
            "POST",
            f"/v1/publishers/google/models/{MODEL}:streamGenerateContent?alt=sse",
            structured_request(b"{}", MODEL, vertex_schema("context")),
            {"Content-Type": "application/json", "x-goog-api-key": "example"},
        )

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_unavailable_model(self, https):
        https.return_value.getresponse.return_value.status = 404
        env = {}
        with self.assertRaisesRegex(Refusal, "Vertex Express HTTP 404"):
            with vertex_session(env, "example", MODEL):
                self.assertEqual(post(env)[0], 404)


class ProfileTests(unittest.TestCase):
    def test_switch_with_one_private_variable(self):
        project = config()
        project["agent"] = dict(SETTINGS, provider="google", model="gemini-3.1-flash-lite")
        project["private_agents"] = [SETTINGS]
        with (
            patch.dict(
                os.environ,
                GOOSE_PRIVATE="true",
                GOOSE_PRIVATE_ENABLED="true",
                GITHUB_REF="refs/heads/main",
                GOOSE_DEFAULT_BRANCH="main",
            ),
            patch.object(Path, "read_text", return_value=json.dumps(project)) as read,
        ):
            for expected in [SETTINGS, project["agent"]]:
                os.environ["GOOSE_PRIVATE_AGENT"] = f"goose/{expected['provider']}/{expected['model']}/GOOGLE_API_KEY"
                self.assertEqual(config()["agent"], expected)
            os.environ["GOOSE_PRIVATE_AGENT"] = "goose/vertex-express/unlisted/GOOGLE_API_KEY"
            with self.assertRaises(Refusal):
                config()
            os.environ["GOOSE_PRIVATE"] = "false"
            self.assertEqual(config()["agent"], project["agent"])
            project["private_agents"] = [dict(SETTINGS, model="../other")]
            read.return_value = json.dumps(project)
            with self.assertRaises(Refusal):
                config()
