import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from goose.runner.publish import BaseTree, Refusal
from goose.runner.swarm import Team
from goose.runner.tools import ToolError, Workspace


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tree = Mock(spec=BaseTree, sha="a"*40, entries={}, text=lambda path: None)
        self.tree.validate.side_effect = lambda files, settings: BaseTree.validate(self.tree, files, settings)
        self.checks = Mock(tree=self.tree)
        self.team = Team(self.checks, {"edit": ["tests/**/*.py", "faker/**/*.py"]})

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
