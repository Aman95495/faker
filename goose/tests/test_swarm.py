import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock, patch

from goose.runner.publish import BaseTree, Refusal
from goose.runner.swarm import Team, repair_target
from goose.runner.tools import ToolError, Workspace


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tree = Mock(spec=BaseTree, sha="a" * 40, entries={}, text=lambda path: None)
        self.tree.validate.side_effect = lambda files, settings: BaseTree.validate(self.tree, files, settings)
        self.checks = Mock(tree=self.tree)
        self.team = Team(self.checks, {"edit": ["tests/**/*.py", "faker/**/*.py"]})

    def test_repair_routes_to_owner_of_failed_file(self):
        paths = ["tests/**/*.py"]
        files = {"tests/test_proxy.py": "example"}
        failures = {"lint": "tests/test_proxy.py:167:1: W293 blank line contains whitespace"}
        self.assertEqual(repair_target("implementer", files, failures, paths), "tester")
        self.assertEqual(repair_target("implementer", files, {"test": "unknown"}, paths), "implementer")
        self.assertEqual(repair_target("implementer", {}, failures, paths), "implementer")
        files["src/app.py"] = "example"
        self.assertEqual(repair_target("implementer", files, failures, paths), "both")

    def test_assignment_cannot_be_guessed_from_prose(self):
        packet = dict(task="Test", evidence={}, handoffs={})
        from goose.runner.agents import MalformedObservations

        for target in (None, "admin", ["tester"]):
            ask = Mock(return_value=dict(status="ok", target=target, points=["both"], paths=[]))
            with self.assertRaises(MalformedObservations):
                self.team.execute("edit", packet, ask, 1)
            self.assertEqual(ask.call_count, 2)
        self.checks.workspace.assert_not_called()

    def test_tools_reject_cross_role_writes(self):
        for role, blocked in (("tester", "faker/code.py"), ("implementer", "tests/test_example.py")):
            space = Workspace(dict(root=self.root, state=self.root / "state", owner=role, stage="edit", image="image"))
            with self.assertRaises(ToolError):
                space.create_file(blocked, "x")

    def test_integrator_rejects_wrong_owner_and_total_budget(self):
        def files(prefix):
            return {f"{prefix}/example{i}.py": "pass" for i in range(4)}

        tester = Mock()
        self.team.workspaces["tester"] = tester
        tester.collect.return_value = (files("faker"), [])
        with self.assertRaisesRegex(Refusal, "ownership"):
            self.team.integrated()
        tester.collect.return_value = (files("tests"), [])
        dev = Mock()
        dev.collect.return_value = (files("faker"), [])
        self.team.workspaces["implementer"] = dev
        with self.assertRaisesRegex(Refusal, "six"):
            self.team.integrated()

    def test_peer_files_are_visible_and_removable(self):
        tester, dev = Mock(), Mock(root=self.root, peer_paths=set())
        dev.collect.return_value = ({}, [])
        self.team.workspaces.update(tester=tester, implementer=dev)
        tester.collect.return_value = ({"tests/check.py": "assert True"}, [])
        self.team.sync("implementer")
        path = self.root / "tests/check.py"
        self.assertEqual(path.read_text(), "assert True")
        tester.collect.return_value = ({}, [])
        self.team.sync("implementer")
        self.assertFalse(path.exists())

    def test_two_workers_then_single_owner_repair(self):
        from goose.runner.pipeline import PLAN_STAGES, pipeline

        files = {"tester": {"tests/check.py": "assert True"}, "implementer": {"faker/code.py": "x = 1"}}
        spaces = {}
        for role in files:
            root = self.root / role
            root.mkdir()
            space = Mock(root=root, peer_paths=set())
            space.collect.side_effect = lambda role=role: (files[role], [])
            space.summary.return_value = {}
            spaces[role] = space
        self.checks.workspace.side_effect = [spaces["tester"], spaces["implementer"]]
        self.checks.side_effect = [({"full 1": "failed"}, {"full 1": "assertion"}), ({"full 1": "passed"}, {})]
        settings = dict(self.team.settings, focused=[], full=[["test"]])
        calls = []

        def ask(stage, packet, workspace=None):
            calls.append(stage)
            if stage in PLAN_STAGES or stage == "change-review":
                from goose.tests.test_contracts import accepted

                return accepted(stage, "faker/code.py")
            if stage == "swarm/coordinate":
                target = "both" if packet["round"] == 1 else "implementer"
                return dict(status="ok", target=target, points=["Fix the issue"], paths=[])
            if stage == "swarm/tester":
                self.assertIn("Tests only.", packet["task"])
            if stage == "swarm/implementer":
                self.assertIn("Leave tests to the tester.", packet["task"])
                self.assertTrue((spaces["implementer"].root / "tests/check.py").exists())
                if packet["round"] == 2:
                    self.assertIn("full 1", packet["failed_checks"])
                    files["implementer"]["faker/code.py"] = "x = 2"
            return dict(status="ok", points=["Worked"], paths=[])

        with patch("goose.runner.pipeline.context", return_value=({"faker/code.py": "x"}, [])):
            result, outcome = pipeline(self.tree, settings, "Test and fix", ask, self.checks, state={"mode": "swarm"})
        self.assertEqual(outcome, "passed")
        self.assertEqual(calls[: len(PLAN_STAGES)], list(PLAN_STAGES))
        self.assertEqual(calls.count("swarm/tester"), 1)
        self.assertEqual(calls.count("swarm/implementer"), 2)
        self.assertEqual(result["files"]["faker/code.py"], "x = 2")
        self.assertEqual(len(result["history"]), 2)
