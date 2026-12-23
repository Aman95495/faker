"""Agent session coverage: the workspace tools, their MCP transport and the session loop in the pipeline."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from goose.runner import tools
from goose.runner.agents import GooseAgent, make_agent
from goose.runner.pipeline import PLAN_STAGES, failure_excerpt, pipeline
from goose.runner.publish import GOOSE
from goose.tests.test_contracts import accepted

SOURCE = "def f(x):\n    return x\n"
OK = {"status": "ok", "paths": ["faker/a.py"], "points": ["Fine."]}


class FailureExcerptTests(unittest.TestCase):
    def test_short_output_and_non_pytest_failures(self):
        self.assertEqual(failure_excerpt("broken"), "broken")
        text = "first cause\n" + "detail\n" * 800 + "last result"
        result = failure_excerpt(text)
        self.assertTrue(result.startswith("first cause"))
        self.assertTrue(result.endswith("last result"))
        self.assertLessEqual(len(result), 2200)

    def test_early_failure_and_final_summary_survive_redaction(self):
        secret = "ghp_" + "a" * 38
        text = (
            "." * 3500
            + "\n>    example.render()\nE   AttributeError: missing method "
            + secret
            + "\n"
            + "later traceback\n" * 400
            + "FAILED tests/test_api.py::test_render\n4 failed"
        )
        result = failure_excerpt(text)
        self.assertIn("example.render()", result)
        self.assertIn("AttributeError: missing method", result)
        self.assertIn("FAILED tests/test_api.py::test_render", result)
        self.assertNotIn(secret, result)
        self.assertLessEqual(len(result), 2200)

    def test_near_end_error_does_not_duplicate(self):
        result = failure_excerpt("x" * 5000 + "\nerror: last line")
        self.assertEqual(result.count("error: last line"), 1)


class WorkspaceToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name) / "repo"
        (root / "faker").mkdir(parents=True)
        (root / "faker/a.py").write_text(SOURCE)
        (root / "setup.py").write_text("setup()\n")
        state = Path(self.temp.name) / "state.json"
        # File grants belong to the fixture, independent of the host repository's project.yml.
        with patch.object(
            tools, "config", return_value={"edit": ["faker/**/*.py"], "focused": [["python", "-m", "pytest"]]}
        ):
            self.workspace = tools.Workspace({"root": root, "state": state, "stage": "edit", "image": "img"})

    def tearDown(self):
        self.temp.cleanup()

    def call(self, name, **arguments):
        try:
            return self.workspace.call(name, arguments)
        except tools.ToolError as error:
            return f"REFUSED: {error}"

    @patch("goose.runner.tools.PACE_SECONDS", 0)
    def test_real_operations_in_context_include_ownership_and_reversal(self):
        w = self.workspace
        w.stage = "context"
        w.actor = "swarm/manager"
        events = Path(self.temp.name) / "events"
        path = "faker/a.py"
        tasks = [("read_file", dict(path=path))]
        for old, new in (("x", "a"), ("a", "b"), ("b", "x"), ("absent", "bad")):
            tasks.append(("replace_in_file", dict(path=path, old="return " + old, new="return " + new)))
        tasks.extend(
            [
                ("create_file", dict(path="faker/new.py", content="pass")),
                ("delete_file", dict(path="faker/new.py")),
                ("read_file", dict(path=".git/hidden")),
            ]
        )
        requests = [
            json.dumps(dict(id=i, method="tools/call", params=dict(name=n, arguments=a)))
            for i, (n, a) in enumerate(tasks)
        ]
        with patch.dict(os.environ, GOOSE_EVENTS=str(events)):
            tools.serve(w, requests, io.StringIO())
        rows = [json.loads(line)["activity"] for line in events.read_text().splitlines()]
        self.assertEqual(len({r["id"] for r in rows}), 8)
        self.assertEqual({r["actor"] for r in rows}, {"swarm/manager"})
        self.assertEqual([r["state"] for r in rows], ["success"] * 4 + ["failed", "success", "success", "refused"])
        self.assertNotIn(".git/hidden", events.read_text())
        self.assertEqual((w.root / path).read_text(), SOURCE)
        self.assertFalse((w.root / "faker/new.py").exists())

    def test_refuses_symlink_to_another_file_inside_workspace(self):
        root = self.workspace.root
        (root / "faker/alias.py").symlink_to(root / "setup.py")
        self.assertIn("REFUSED", self.call("replace_in_file", path="faker/alias.py", old="setup()", new="other()"))
        self.assertEqual((root / "setup.py").read_text(), "setup()\n")

    def test_read_search_and_list_like_an_editor(self):
        self.assertEqual(self.call("read_file", path="faker/a.py"), "1: def f(x):\n2:     return x\n")
        self.assertIn("faker/a.py:2: return x", self.call("search", text="return x"))
        self.assertEqual(self.call("list_files", pattern="faker/**/*.py"), "faker/a.py")
        for path in ("../etc/passwd", ".git/config", "/etc/passwd", "faker/missing.py"):
            self.assertTrue(self.call("read_file", path=path).startswith("REFUSED"), path)

    def test_edits_report_the_region_syntax_and_closest_match(self):
        result = self.call("replace_in_file", path="faker/a.py", old="    return x\n", new="    return -x\n")
        self.assertIn("2:     return -x", result)
        self.assertIn("Syntax check passed", result)
        broken = self.call("replace_in_file", path="faker/a.py", old="    return -x\n", new="  return -x\n    y\n")
        self.assertIn("Syntax check FAILED", broken)
        missing = self.call("replace_in_file", path="faker/a.py", old="def f(y):", new="def g(y):")
        self.assertIn("occurs 0 times", missing)
        self.assertIn("closest line is 1", missing)
        self.assertEqual(json.loads(self.workspace.state.read_text())["changed"], ["faker/a.py"])

    def test_scope_and_file_budget_are_enforced(self):
        self.assertIn("outside the edit scope", self.call("replace_in_file", path="setup.py", old="setup", new="x"))
        self.assertIn("outside the edit scope", self.call("create_file", path="docs/x.md", content="x"))
        self.assertIn("already exists", self.call("create_file", path="faker/a.py", content="x"))
        for index in range(6):
            self.assertIn("Wrote", self.call("create_file", path=f"faker/n{index}.py", content="x = 1\n"))
        self.assertIn("at most 6 files", self.call("create_file", path="faker/n6.py", content="x = 1\n"))

    def test_only_files_created_in_the_run_can_be_deleted(self):
        self.assertIn("Only files created", self.call("delete_file", path="faker/a.py"))
        self.call("create_file", path="faker/scratch.py", content="x = 1\n")
        self.assertIn("Wrote", self.call("create_file", path="faker/scratch.py", content="x = 2\n"))
        self.assertEqual((self.workspace.root / "faker/scratch.py").read_text(), "x = 2\n")
        self.assertEqual(self.call("delete_file", path="faker/scratch.py"), "Deleted faker/scratch.py.")
        self.assertFalse((self.workspace.root / "faker/scratch.py").exists())
        self.assertEqual(json.loads(self.workspace.state.read_text())["changed"], [])

    def test_run_tests_uses_the_isolated_check_and_a_budget(self):
        with patch("goose.runner.tools.run_check", return_value=("failed", "E   AssertionError: boom")) as check:
            first = self.call("run_tests")
            for _ in range(tools.MAX_TEST_RUNS - 1):
                self.call("run_tests")
            last = self.call("run_tests")
        self.assertIn(f"remaining in this session: {tools.MAX_TEST_RUNS - 1}.", first)
        self.assertIn("FAILED", first)
        self.assertIn("AssertionError: boom", first)
        self.assertEqual(check.call_args.args[:2], ("img", self.workspace.root))
        self.assertIn("budget", last)

    def test_targeted_runs_take_validated_test_paths(self):
        self.workspace.test_runs = 0
        self.workspace.project = dict(self.workspace.project, targeted=["python", "-m", "pytest"])
        with patch("goose.runner.tools.run_check", return_value=("passed", "1 passed")) as check:
            result = self.call("run_tests", paths=["faker/a.py::test_f"])
            for bad in (["--rootdir=/"], ["faker/missing.py"], ["faker/a.py::x;rm"]):
                self.assertTrue(self.call("run_tests", paths=bad).startswith("REFUSED"), bad)
        self.assertIn("targeted", result)
        self.assertEqual(check.call_args.args[2], ["python", "-m", "pytest", "faker/a.py::test_f"])
        self.assertEqual(check.call_count, 1)

    @patch.object(tools, "PACE_SECONDS", 0)
    def test_denied_path_never_reaches_event_or_saved_actions(self):
        events = Path(self.temp.name) / "events"
        marker = "ungranted-123.py"
        self.workspace.scope = ["faker/**/*.py"]
        for reader in (True, False):
            self.workspace.read_only = reader
            for name in ("read_file", "create_file"):
                request = dict(id=1, method="tools/call", params=dict(name=name, arguments=dict(path=marker)))
                out = io.StringIO()
                with patch.dict(os.environ, GOOSE_EVENTS=str(events)):
                    tools.serve(self.workspace, io.StringIO(json.dumps(request) + "\n"), out)
                self.assertTrue(json.loads(out.getvalue())["result"]["isError"])
                for trace in (events.read_text(), self.workspace.state.read_text(), str(self.workspace.actions)):
                    self.assertNotIn(marker, trace)
                    self.assertIn("refused", trace)

    def test_mcp_stdio_handshake_and_call(self):
        fixture = self.workspace.root / "tests/sample.py"
        fixture.parent.mkdir(exist_ok=True)
        fixture.write_text(SOURCE)
        settings = {"root": str(self.workspace.root), "state": str(self.workspace.state), "stage": "edit", "image": "i"}
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "read_file", "arguments": {"path": "tests/sample.py"}},
            },
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "run_shell", "arguments": {}}},
        ]
        process = subprocess.run(
            [sys.executable, "-B", str(GOOSE / "runner/tools.py"), json.dumps(settings)],
            input="\n".join(json.dumps(message) for message in messages) + "\n",
            capture_output=True,
            text=True,
            timeout=60,
            env={"PATH": os.environ["PATH"]},
        )
        replies = [json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2, 3, 4])
        self.assertEqual(replies[0]["result"]["capabilities"], {"tools": {}})
        self.assertEqual([tool["name"] for tool in replies[1]["result"]["tools"]], list(tools.NAMES))
        self.assertEqual(replies[2]["result"]["content"][0]["text"], "1: def f(x):\n2:     return x\n")
        self.assertTrue(replies[3]["result"]["isError"])


class FakeWorkspace:
    def __init__(self, outcomes):
        self.outcomes = outcomes

    def tool_server(self, stage, *, read_only=False):
        return ["python3", "tools.py", stage]

    def summary(self):
        return {"changed_files": ["faker/a.py"], "created_files": [], "recent_actions": []}

    def collect(self):
        return self.outcomes.pop(0), ["read_file faker/a.py: 1: def f(x):"]


PLAN = [accepted(stage, "faker/a.py") for stage in PLAN_STAGES]
REVIEW = accepted("change-review", "faker/a.py")


class SessionLoopTests(unittest.TestCase):
    def run_pipeline(self, ask, outcomes, results):
        tree = Mock(sha="a" * 40, text=lambda path: SOURCE if path == "faker/a.py" else None, validate=Mock())
        checks = Mock(side_effect=results)
        checks.workspace.return_value = FakeWorkspace(outcomes)
        settings = {"edit": ["faker/**/*.py"], "focused": [["pytest"]], "full": []}
        with (
            patch("goose.runner.pipeline.context", return_value=({"faker/a.py": SOURCE}, [])),
            redirect_stdout(io.StringIO()),
        ):
            return pipeline(tree, settings, "Negate f.", ask, checks), checks

    def test_session_files_are_reviewed_verified_and_published(self):
        fixed = {"faker/a.py": SOURCE.replace("return x", "return -x")}
        ask = Mock(side_effect=PLAN + [{"status": "ok", "points": ["Negated f."]}, REVIEW])
        (result, outcome), checks = self.run_pipeline(ask, [fixed], [({"focused 1": "passed"}, {})])
        self.assertEqual(outcome, "passed")
        self.assertEqual(result["files"], fixed)
        session = ask.call_args_list[len(PLAN_STAGES)]
        self.assertEqual(session.args[0], "edit")
        self.assertEqual(session.kwargs["workspace"], ["python3", "tools.py", "edit"])
        checks.assert_called_once_with(fixed, 1)
        self.assertEqual(session.args[1]["workspace_state"]["changed_files"], ["faker/a.py"])

    def test_a_session_without_changes_spends_an_attempt_and_repair_continues(self):
        fixed = {"faker/a.py": SOURCE.replace("return x", "return -x")}
        replies = PLAN + [{"status": "ok", "points": ["Done."]}, {"status": "ok"}, REVIEW]
        ask = Mock(side_effect=replies)
        (result, outcome), _ = self.run_pipeline(ask, [{}, fixed], [({"focused 1": "passed"}, {})])
        self.assertEqual(outcome, "passed")
        self.assertEqual([entry["review"] for entry in result["history"]], ["invalid", "ok"])
        repair = ask.call_args_list[len(PLAN_STAGES) + 1]
        self.assertEqual(repair.args[0], "repair")
        self.assertIn("left no valid change", repair.args[1]["review"][0])

    def test_a_provider_outage_mid_session_still_hands_over_the_files(self):
        from goose.runner.progress import TransientError

        fixed = {"faker/a.py": SOURCE.replace("return x", "return -x")}
        ask = Mock(side_effect=PLAN + [TransientError("model provider service error")] * 3 + [REVIEW])
        with patch("goose.runner.progress.time.sleep"):
            (result, outcome), _ = self.run_pipeline(ask, [fixed, fixed], [({"focused 1": "passed"}, {})])
        self.assertEqual((outcome, result["files"]), ("passed", fixed))

    def test_rejected_files_cannot_win_a_second_review_unchanged(self):
        bad = {"faker/a.py": "pass"}
        ask = Mock(
            side_effect=PLAN + [{"status": "ok"}, dict(REVIEW, status="revise"), {"status": "ok"}, {"status": "ok"}]
        )
        (result, outcome), checks = self.run_pipeline(
            ask, [bad, bad.copy(), bad.copy()], [({"focused 1": "passed"}, {})]
        )
        self.assertIsNone(result)
        self.assertIn("no reviewed candidate", outcome)
        self.assertEqual(checks.call_count, 1)
        self.assertEqual(sum(c.args[0] == "change-review" for c in ask.call_args_list), 1)

    def test_provider_failure_during_unchanged_repair_stops(self):
        from goose.runner.progress import TransientError

        bad = {"faker/a.py": "pass"}
        ask = Mock(
            side_effect=PLAN + [{"status": "ok"}, dict(REVIEW, status="revise")] + [TransientError("rate limit")] * 3
        )
        with patch("goose.runner.progress.time.sleep"), self.assertRaises(TransientError):
            self.run_pipeline(ask, [bad, bad.copy()], [({"focused 1": "failed"}, {"focused 1": "failure"})])

    def test_repair_receives_actionable_feedback_without_untrusted_summary(self):
        bad = {"faker/a.py": "pass"}
        fixed = {"faker/a.py": SOURCE.replace("return x", "return -x")}
        ask = Mock(
            side_effect=PLAN
            + [
                {"status": "ok"},
                dict(REVIEW, status="revise"),
                {"status": "ok", "error": "untrusted text"},
                {"status": "ok"},
                REVIEW,
            ]
        )
        (result, outcome), checks = self.run_pipeline(
            ask,
            [bad, bad.copy(), fixed],
            [({"focused 1": "failed"}, {"focused 1": "assertion failed"}), ({"focused 1": "passed"}, {})],
        )
        last = ask.call_args_list[-2].args[1]
        self.assertIn("Apply a correction", last["review"][0])
        self.assertNotIn("untrusted text", str(last))
        self.assertEqual(last["failed_checks"], {"focused 1": "assertion failed"})
        self.assertEqual((outcome, checks.call_count, result["files"]), ("passed", 2, fixed))

    def test_refusals_show_categories_without_echoing_text(self):
        from goose.runner.tools import summary

        for error, label in [
            ("old occurs 0 times in ", "text not found"),
            ("old occurs 2 times in ", "multiple matches"),
            ("Another specialist owns", "write outside assignment"),
            ("The test budget", "test budget exhausted"),
            ("unexpected", "refused"),
        ]:
            message = summary("replace_in_file", {}, error + " private text", True)
            self.assertIn(label, message)
            self.assertNotIn("private text", message)

    def test_unsafe_session_never_falls_through_to_review(self):
        from goose.runner.publish import Refusal

        ask = Mock(side_effect=PLAN + [dict(status="unsafe", points=["stop"])])
        with self.assertRaises(Refusal):
            self.run_pipeline(ask, [{"faker/a.py": "pass"}], [])
        self.assertEqual(ask.call_count, len(PLAN) + 1)

    def test_session_question_stops_for_clarification(self):
        question = {"status": "needs_clarification", "points": ["Should f round?"]}
        ask = Mock(side_effect=PLAN + [question])
        (_, outcome), _ = self.run_pipeline(ask, [{}], [])
        self.assertEqual(outcome, "edit needs clarification")


class HarnessSessionTests(unittest.TestCase):
    SETTINGS = {"harness": "goose", "provider": "google", "model": "m", "key_env": "GOOGLE_API_KEY", "pace_seconds": 0}

    def test_goose_session_attaches_only_the_workspace_server(self):
        server = ["python3", "-B", "tools.py", "{}"]
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_MODEL_API_KEY="k"):
            with patch("goose.runner.agents.subprocess.run") as run:
                GooseAgent(Path(temp), self.SETTINGS).run(Path(temp), "edit", {"task": "t"}, server)
                recipe = json.loads(Path(run.call_args.args[0][3]).read_text())
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--max-turns") + 1], "40")
        (extension,) = recipe["extensions"]
        self.assertEqual((extension["cmd"], extension["args"]), ("python3", server[1:]))
        self.assertNotIn("never call a tool", recipe["prompt"])

    def test_claude_session_preapproves_only_workspace_tools(self):
        settings = dict(self.SETTINGS, harness="claude-code", key_env="ANTHROPIC_API_KEY")
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_MODEL_API_KEY="k"):
            with patch("goose.runner.agents.subprocess.run") as run:
                make_agent(Path(temp), settings).run(Path(temp), "repair", {"task": "t"}, ["python3", "tools.py"])
                command = run.call_args.args[0]
                servers = json.loads(Path(command[command.index("--mcp-config") + 1]).read_text())
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertEqual(servers["mcpServers"]["workspace"]["args"], ["tools.py"])
        self.assertTrue(command[command.index("--allowedTools") + 1].startswith("mcp__workspace__list_files"))

    def test_a_session_that_hits_its_turn_limit_hands_over_its_files(self):
        transcript = {"metadata": {"status": "error"}, "messages": []}
        ended = subprocess.CompletedProcess([], 1, json.dumps(transcript).encode(), b"")
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, RUNNER_TEMP=temp, GOOSE_MODEL_API_KEY="k"),
            patch("goose.runner.agents.subprocess.run", return_value=ended),
            redirect_stdout(io.StringIO()),
        ):
            reply = GooseAgent(Path(temp), self.SETTINGS)("edit", {"task": "t"}, workspace=["python3", "tools.py"])
        self.assertEqual(reply["status"], "ok")
        self.assertIn("limit", reply["error"])


if __name__ == "__main__":
    unittest.main()
