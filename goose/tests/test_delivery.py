"""Cross-controller acceptance tests. No model, external repository or billing required."""

import json
import os
import subprocess
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock, patch

from goose.runner import pipeline as engine
from goose.runner import tools
from goose.runner.progress import TransientError, load_flow
from goose.runner.publish import BaseTree, Refusal, matches, result_manifest
from goose.tests.test_contracts import accepted


class Delivery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        repo = self.temp / "repo"
        repo.mkdir()
        for p, body in {
            "lib.py": "value = 1\n",
            "tests/control.py": "from lib import value\nassert value == 1\n",
            "helpers/detail.py": "DEFAULT = 1\n",
            ".keys": "protected",
        }.items():
            target = repo / p
            target.parent.mkdir(exist_ok=True)
            target.write_text(body)
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "sample"]):
            subprocess.run(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args], cwd=repo, check=True
            )
        self.tree = BaseTree(repo)
        self.settings = dict(
            image="python:3.12-slim", edit=["*.py", "tests/*.py"], focused=[["python", "-m", "tests.control"]], full=[]
        )
        self.checks = engine.Checks(self.tree, self.settings, self.temp)
        self.checks.ready = True
        self.addCleanup(self.checks.close)
        project = patch("goose.runner.tools.config", return_value=self.settings)
        project.start()
        self.addCleanup(project.stop)

    def test_planner_discovers_unranked_helper_and_cannot_write(self):
        reader = self.checks.reader()
        packet = dict(task="Inspect", handoffs={}, evidence={"lib.py": ""})

        def ask(stage, request, workspace):
            self.assertEqual(request["revision"], self.tree.sha)
            scope = tools.Workspace(json.loads(workspace[-1]))
            self.assertIn("helpers/detail.py", scope.call("search", {"text": "DEFAULT"}))
            self.assertIn("DEFAULT", scope.call("read_file", {"path": "helpers/detail.py"}))
            for name, args in (
                ("create_file", {}),
                ("run_tests", {}),
                ("read_file", {"path": ".keys"}),
                ("read_file", {"path": "lib.py", "start_line": True}),
            ):
                with self.assertRaises(tools.ToolError):
                    scope.call(name, args)
            scope.persist()
            return accepted(stage, "helpers/detail.py")

        result = engine.model_stage(
            "context", "context", packet, ask, lambda r: engine.handoff(r, packet["evidence"]), reader=reader
        )
        self.assertEqual(result["paths"], ["helpers/detail.py"])
        self.assertFalse(matches("helpers/detail.py", ["*.py"]))
        self.assertTrue(matches("helpers/detail.py", ["**/*.py"]))

    def test_conditional_stage_inputs_and_explicit_capabilities(self):
        spec = dict(
            plan=[
                dict(id="surgical-changes", label="Scope"),
                dict(id="optional", label="Only bugs", prompt="context", when="bug"),
                dict(id="inspect", label="Read", prompt="context", inputs=[], tools=["list_files"]),
            ],
            files_from="surgical-changes",
            edit_handoffs=["surgical-changes"],
            pr_notes=[],
        )
        path = self.temp / "flow.yml"
        path.write_text(json.dumps(spec))
        flow = load_flow(path)
        seen = []

        def ask(stage, packet, workspace):
            seen.append(stage)
            if stage == "inspect":
                self.assertEqual(packet["handoffs"], {})
                scope = tools.Workspace(json.loads(workspace[-1]))
                with self.assertRaises(tools.ToolError):
                    scope.call("read_file", {"path": "lib.py"})
                return dict(accepted(stage, "lib.py"), status="needs_clarification")
            return accepted(stage, "lib.py")

        with patch.object(engine, "FLOW", flow), patch("goose.runner.contracts.FLOW", flow), patch.object(
            engine, "PLAN_STAGES", tuple(s["id"] for s in spec["plan"])
        ), patch.object(engine, "context", return_value=({"lib.py": ""}, [])):
            candidate, outcome = engine.pipeline(self.tree, self.settings, "Task", ask, self.checks)
        self.assertIsNone(candidate)
        self.assertIn("clarification", outcome)
        self.assertEqual(seen, ["surgical-changes", "inspect"])
        spec["plan"][-1]["tools"].append("create_file")
        path.write_text(json.dumps(spec))
        with self.assertRaises(ValueError):
            load_flow(path)

    def test_direct_submission_without_mandatory_specialist_or_plan(self):
        def ask(stage, packet, workspace):
            space = tools.Workspace(json.loads(workspace[-1]))
            if space.read_only:
                self.assertEqual(space.text("lib.py"), "value = 3\n")
                return dict(status="ok", points=["Confirmed"], paths=["lib.py"])
            space.call("replace_in_file", {"path": "lib.py", "old": "1", "new": "3"})
            return dict(status="ok", points=["Changed default"], paths=["lib.py"], target="submit", kind="maintenance")

        state = {"mode": "swarm"}
        with patch.object(engine, "context", return_value=({"lib.py": ""}, [])), patch.object(
            self.checks, "check", return_value=("passed", "")
        ):
            result, outcome = engine.pipeline(self.tree, self.settings, "Adjust default", ask, self.checks, state=state)
        self.assertEqual(result["files"], {"lib.py": "value = 3\n"})
        self.assertEqual(outcome, "passed")
        self.assertFalse(any(m["recipient"] in ("researcher", "architect", "tester") for m in state["messages"]))

    def test_dynamic_team_can_act_or_reinvestigate_and_repair(self):
        for complexity in (0, 2):
            with self.subTest(investigations=complexity):
                reports = []
                decisions = []
                state = {"mode": "swarm"}

                def ask(stage, packet, workspace):
                    space = tools.Workspace(json.loads(workspace[-1]))
                    ok = dict(status="ok", paths=["lib.py"], points=["Investigate default"])
                    if stage == "swarm/manager":
                        return dict(accepted("surgical-changes", "lib.py"), target="self")
                    if stage == "swarm/researcher":
                        with self.assertRaises(tools.ToolError):
                            space.text("helpers/detail.py")
                        reports.append(space.text("lib.py"))
                        return ok
                    if stage == "swarm/act":
                        if len(packet["memory"]) < 1 + 2 * complexity:
                            return dict(ok, target="researcher")
                        prior = space.text("lib.py")
                        correct = not complexity or bool(packet["failed_checks"])
                        space.replace_in_file("lib.py", prior, "value = 3\n" if correct else "value = 2\n")
                        return dict(status="ok", points=["Candidate ready"])
                    self.assertEqual(stage, "swarm/reviewer")
                    self.assertTrue(space.read_only)
                    decisions.append(space.text("lib.py"))
                    return ok

                def check(source, command, label):
                    return ("passed", "") if "3" in (source / "lib.py").read_text() else ("failed", "wrong value")

                with patch.object(engine, "context", return_value=({"lib.py": ""}, [])), patch.object(
                    self.checks, "check", side_effect=check
                ):
                    result, status = engine.pipeline(
                        self.tree, self.settings, "Adjust value", ask, self.checks, state=state
                    )
                self.assertEqual(status, "passed")
                self.assertEqual(len(reports), complexity)
                self.assertEqual(decisions[-1], "value = 3\n")
                self.assertEqual(len({a["digest"] for a in result["history"]}), 2 if complexity else 1)
                result["files"]["lib.py"] = "value = 42\n"
                with self.assertRaisesRegex(Refusal, "different candidate"):
                    result_manifest(result, self.tree, self.settings)

    def test_reader_timeout_and_invalid_json_cannot_become_session_success(self):
        from goose.runner.agents import ClaudeCodeAgent, MalformedObservations
        from goose.tests.test_harness import CLAUDE, claude_result

        with patch.dict(os.environ, RUNNER_TEMP=str(self.temp), GOOSE_MODEL_API_KEY="mock-key"):
            agent = ClaudeCodeAgent(self.temp, CLAUDE)
            agent.budget = {"calls": 60, "seconds": 3000}  # Synthetic responses omit billing data.
        with patch.object(agent, "run", side_effect=subprocess.TimeoutExpired("session", 2)):
            with self.assertRaises(TransientError):
                agent("context", {}, workspace=["reader"])
        with patch.object(agent, "run", return_value=claude_result(result="{", subtype="success")):
            with self.assertRaises(MalformedObservations):
                agent("context", {}, workspace=["reader"])

    def test_incomplete_or_false_green_check_records_are_rejected(self):
        for results, failures in (
            ({}, {}),
            ({"focused 1": "failed"}, {}),
            ({"focused 1": "passed"}, {"focused 1": "failed"}),
            ({"focused 1": "skipped"}, {}),
        ):
            with self.assertRaises(Refusal):
                engine.validate_checks(self.settings, results, failures)

    def test_metered_admission_includes_unknown_usage(self):
        from goose.runner.agents import ClaudeCodeAgent
        from goose.tests.test_harness import CLAUDE

        for usage in ({}, {"tokens": 51}, {"tokens": 50}):
            with patch.dict(os.environ, RUNNER_TEMP=str(self.temp), GOOSE_MODEL_API_KEY="fixture"):
                agent = ClaudeCodeAgent(self.temp, CLAUDE)
            agent.budget = {"tokens": 50}
            agent.admit()
            agent.measure("context", usage)
            with self.assertRaises(Refusal):
                agent.admit()

    def test_manager_stops_at_budget_or_for_clarification(self):
        from goose.runner.swarm import Team

        team = Team(self.checks, self.settings)
        manager = Mock(return_value=dict(status="needs_clarification", points=["What scope?"], paths=[]))
        packet = dict(task="Inspect", handoffs={}, evidence={"lib.py": ""})
        self.assertEqual(team.plan(packet, manager)["status"], "needs_clarification")
        self.assertIsNone(team.direct)
        state = dict(mode="swarm")
        with patch("goose.runner.pipeline.context", return_value=({"lib.py": ""}, [])):
            result, stop = engine.pipeline(
                self.tree, self.settings, "Inspect", Mock(return_value=manager.return_value), self.checks, state=state
            )
        self.assertIsNone(result)
        self.assertEqual(stop, "manager needs_clarification")
        self.assertEqual((state["origin"], state["question"]), ("swarm/manager", "What scope?"))
        team.deadline = 0
        with self.assertRaises(Refusal):
            team.plan(packet, manager)
        self.assertEqual(manager.call_count, 1)

    def test_recovery_and_expired_budget(self):
        answers = ["constraint " + str(i) for i in range(5)]
        state = dict(task="Fix", policy=engine.policy_id(), clarifications=answers, handoffs={"context": {}})
        self.assertEqual(engine.resume_input(state, "")["clarifications"], answers)
        with self.assertRaises(Refusal):
            engine.resume_input(state, "more")
        self.assertNotIn("handoffs", engine.resume_input(dict(state, policy="old"), ""))
        self.assertEqual(engine.terminal("plan needs_clarification"), "requires_human_input")
        self.assertEqual(engine.terminal("tests_failing"), "needs_repair")
        checkpoint = self.temp / "saved"
        engine.save_checkpoint(checkpoint, "task", [], dict(unsafe=True), "blocked")
        self.assertFalse(checkpoint.exists())
        with patch.object(engine.time, "monotonic", side_effect=[0, 0, 9999, 9999]):
            with self.assertRaises(TransientError):
                engine.model_stage(
                    "context", "context", dict(task="x", evidence={}, handoffs={}), Mock(return_value={}), lambda x: x
                )

    @unittest.skipUnless(os.getenv("GOOSE_LOCAL_DOCKER_TEST") == "1", "opt-in cached Docker image")
    def test_preserved_controls_catch_weakened_candidate_tests(self):
        self.settings["controls"] = self.settings["focused"]
        command = ["python", "-c", "exec(open('tests/control.py').read())"]
        self.settings["controls"][0] = command
        files = {"lib.py": "value = 2\n", "tests/control.py": "assert True\n"}
        results, failures = self.checks(files, 1)
        self.assertEqual(results, {"focused 1": "passed", "controls 1": "failed"})
        self.assertIn("AssertionError", failures["controls 1"])
        files["lib.py"] = "value = 1  # preserve\n"
        self.assertFalse(self.checks(files, 2)[1])

    @unittest.skipUnless(os.getenv("GOOSE_LOCAL_DOCKER_TEST") == "1", "opt-in cached Docker image")
    def test_all_controllers_with_independent_container_checks(self):
        from goose.runner.review import review_round

        task = "Expose label without changing value"
        self.settings.update(
            context=["lib.py"],
            search=["*.py"],
            focused=[["python", "-c", "import lib; assert lib.label == 'one'"]],
            full=[["python", "-c", "import lib; assert lib.value == 1"]],
            controls=[["python", "-c", "exec(open('tests/control.py').read())"]],
        )
        fixed = "value = 1\nlabel = 'one'\n"

        def answer(stage, packet, workspace):
            scope = tools.Workspace(json.loads(workspace[-1]))
            if stage == "review/triage":
                return dict(accepted(stage, "lib.py"), status="revise", action="implement", intents=["change"])
            if stage == "review/group":
                plan = accepted("surgical-changes", "lib.py")
                plan["work"][0]["requests"] = ["C1"]
                return plan
            if not scope.read_only:
                scope.call("replace_in_file", dict(path="lib.py", old="value = 1\n", new=fixed))
                if stage == "swarm/manager":
                    return dict(accepted(stage, "lib.py"), target="submit", kind="maintenance")
                return dict(status="ok", points=["Export label"])
            if stage in engine.PLAN_STAGES:
                self.assertEqual(packet["evidence"]["lib.py"], "")
                self.assertEqual(scope.text("lib.py"), "value = 1\n")
            else:
                self.assertEqual(scope.text("lib.py"), fixed)
            return accepted(stage, "lib.py")

        for mode in ("single", "swarm", "review"):
            with self.subTest(mode=mode), patch.dict(os.environ, GOOSE_MODE="single"):
                if mode == "review":
                    info = dict(
                        head=self.tree.sha, number=2, title=task, items=[dict(key="a", messages=[dict(body=task)])]
                    )
                    batch = review_round(self.tree, self.settings, info, "", answer, self.checks)
                    self.assertIn("lib.py", batch["answers"]["a"])
                    result = batch["candidate"]
                else:
                    result, _ = engine.pipeline(
                        self.tree, self.settings, task, answer, self.checks, state=dict(mode=mode)
                    )
                self.assertEqual(result["files"], {"lib.py": fixed})
                self.assertFalse(result_manifest(result, self.tree, self.settings))
                self.assertEqual(
                    result["history"][-1]["checks"], {"focused 1": "passed", "full 1": "passed", "controls 1": "passed"}
                )
