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

    def test_manager_must_cover_all_pending_work_before_either_writer_starts(self):
        from goose.runner.agents import MalformedObservations

        paths = ["tests/a.py", "faker/app.py"]
        packet = dict(
            task="Fix",
            evidence=dict.fromkeys(paths, "x"),
            handoffs={},
            work=[dict(path=p) for p in paths],
            pending=paths,
        )
        reply = dict(
            status="ok",
            target="tester",
            paths=["@1"],
            points=["Assign tests"],
            assignments={"tester": dict(objective="Check this", read=["@1"], write=["@1"])},
        )
        with self.assertRaisesRegex(MalformedObservations, "pending"):
            self.team.execute("edit", packet, Mock(return_value=reply), 1)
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

    def test_worker_cannot_discover_or_execute_unassigned_files(self):
        (self.root / "other.py").write_text("hidden")
        space = Workspace(
            dict(
                root=self.root,
                state=self.root / "state",
                owner="tester",
                stage="edit",
                image="image",
                read=["doc"],
                write=["tests/test_a.py"],
            )
        )
        self.assertEqual(list(space.files()), [])
        for op, args in (
            ("run_tests", {}),
            ("read_file", {"path": "other.py"}),
            ("create_file", {"path": "tests/test_b.py", "text": "x"}),
        ):
            with self.assertRaises(ToolError):
                space.call(op, args)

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
        self.checks.operator.return_value.opened.return_value = []
        self.checks.operator.return_value.collect.return_value = ({}, [])
        self.checks.workspace.side_effect = [spaces["tester"], spaces["implementer"]]
        self.checks.side_effect = [({"full 1": "failed"}, {"full 1": "assertion"}), ({"full 1": "passed"}, {})]
        settings = dict(self.team.settings, focused=[], full=[["test"]])
        calls = []

        def ask(stage, packet, workspace=None):
            calls.append(stage)
            ok = dict(status="ok", points=["Assess behavior"], paths=["faker/code.py"])
            if stage == "swarm/manager":
                if not packet["memory"]:
                    return dict(ok, target="architect")
                return dict(
                    ok,
                    target="plan",
                    kind="bug",
                    work=[dict(path=p, action="Fix", check="Test") for f in files.values() for p in f],
                )
            if stage == "swarm/reviewer":
                return dict(ok, paths=["tests/check.py", "faker/code.py"])
            if stage == "swarm/coordinate":
                roles = ["tester", "implementer"] if packet["round"] == 1 else ["implementer"]
                return dict(
                    ok,
                    target="both" if len(roles) == 2 else roles[0],
                    assignments={
                        r: dict(objective="Fix the issue", read=["faker/code.py"], write=list(files[r])) for r in roles
                    },
                )
            if stage in ("swarm/implementer", "swarm/tester", "swarm/architect"):
                self.assertEqual(packet["handoffs"], {})
                if stage in ("swarm/tester", "swarm/implementer"):
                    self.assertEqual([i["path"] for i in packet["work"]], list(files[packet["role"]]))
                for key in ("messages", "memory", "diff", "failed_checks", "review"):
                    self.assertNotIn(key, packet)
                if stage == "swarm/implementer":
                    self.assertFalse((spaces["implementer"].root / "tests/check.py").exists())
                    if packet["round"] == 2:
                        files["implementer"]["faker/code.py"] = "x = 2"
            return dict(status="ok", points=["Worked"], paths=[])

        with patch("goose.runner.pipeline.context", return_value=({"faker/code.py": "x"}, [])):
            result, outcome = pipeline(self.tree, settings, "Test and fix", ask, self.checks, state={"mode": "swarm"})
        self.assertEqual(outcome, "passed")
        self.assertEqual(calls[:4], ["swarm/manager", "swarm/architect", "swarm/manager", "swarm/gate"])
        self.assertFalse(set(calls).intersection(PLAN_STAGES))
        self.assertEqual(calls.count("swarm/tester"), 1)
        self.assertEqual(calls.count("swarm/implementer"), 2)
        self.assertEqual(result["files"]["faker/code.py"], "x = 2")
        self.assertEqual(len(result["history"]), 2)
