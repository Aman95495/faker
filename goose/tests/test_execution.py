"""Exercise the runner with scripted decisions, real temporary Git trees and known fixture code only."""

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

from goose.runner import contracts, tools
from goose.runner.agents import InvalidAnswer, MalformedObservations
from goose.runner.pipeline import PLAN_STAGES, AgentWorkspace, contrast_paths, pipeline
from goose.runner.publish import BaseTree, result_manifest
from goose.runner.review import review_round
from goose.tests.test_contracts import accepted

SOURCE, TEST = "src/example.py", "tests/test_example.py"
BASE = "def label(s):\n    return s.strip() if s else None\n"
SETTINGS = dict(edit=["src/*.py", "tests/*.py"], focused=[["fixture"]], full=[["fixture"]])
TEAM = dict(test_paths=["tests/*.py"], specialists=["researcher"], max_delegations=1)


def work(path):
    return dict(path=path, action="Update label behavior", check="Exercise label and the default")


class ExecutionTests(unittest.TestCase):
    def test_reference_identity_survives_reordering(self):
        data = contracts.resolve_refs(
            dict(
                points=["Use @5 with @6."],
                paths=["@5"],
                work=[dict(work("@5"), check="Compare @6")],
                assignments={"implementer": dict(read=["@6"], write=["@5"], objective="Edit @5")},
            ),
            {"@5": SOURCE, "@6": "src/helper.py"},
        )
        self.assertEqual(data["points"], ["Use src/example.py with src/helper.py."])
        self.assertEqual(data["work"][0]["check"], "Compare src/helper.py")
        self.assertEqual(data["assignments"]["implementer"]["objective"], "Edit " + SOURCE)
        with self.assertRaises(InvalidAnswer):
            contracts.resolve_refs({"points": ["Inspect @9"]}, {"@1": SOURCE})

    @patch("goose.runner.swarm.configuration", return_value=TEAM)
    def test_incomplete_or_unsafe_plan_never_grants_writes(self, _):
        plan = dict(status="ok", points=["Fix"], paths=[SOURCE], kind="feature")
        for paths in ([], [TEST], [SOURCE, SOURCE], ["goose/runner/tools.py"], ["src/../secret.py"]):
            with self.subTest(paths=paths), self.assertRaises(InvalidAnswer):
                contracts.planned(
                    dict(plan, work=list(map(work, paths))), {SOURCE: "", TEST: ""}, SETTINGS["edit"], None
                )
        with self.assertRaises(MalformedObservations):
            contracts.planned(
                dict(plan, work=[dict(work(SOURCE), requests=["C1"])]),
                {SOURCE: ""},
                SETTINGS["edit"],
                None,
                ["C1", "C2"],
            )

    def test_behavior_matrix(self):
        for mode in ("single", "swarm", "review", "review-swarm"):
            for kind in ("bug", "feature"):
                with self.subTest(mode=mode, kind=kind), tempfile.TemporaryDirectory() as directory, patch(
                    "goose.runner.tools.config", return_value=SETTINGS
                ), patch("goose.runner.swarm.configuration", return_value=TEAM), patch.dict(
                    os.environ, GOOSE_MODE="swarm" if "swarm" in mode else "single"
                ), redirect_stdout(
                    io.StringIO()
                ):
                    self.exercise(Path(directory), mode, kind)

    @patch("goose.runner.swarm.configuration", return_value=TEAM)
    def test_smaller_candidate(self, _):
        settings = dict(SETTINGS, targeted=["fixture"])
        for outcome in ("passed", "no contrast", "full failure"):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as directory, patch(
                "goose.runner.tools.config", return_value=settings
            ), patch.dict(os.environ, GOOSE_MODE="single"), redirect_stdout(io.StringIO()):
                self.exercise(Path(directory), "single", "bug", outcome)

    @patch("goose.runner.swarm.configuration", return_value=TEAM)
    def test_smaller_patch_limits(self, _):
        settings = dict(SETTINGS, targeted=["fixture"])
        files = {SOURCE: BASE, TEST: "assert True"}
        other = ["src/helper.py"]
        for changes, missing, kind, config, review in (
            ({TEST: "assert True"}, other, "bug", settings, False),
            (files, other, "feature", settings, True),
            (files, other, "maintenance", settings, False),
            (files, other, "bug", SETTINGS, False),
            (files, ["tests/test_missing.py"], "bug", settings, False),
            (dict(files, **{TEST: None}), other, "bug", settings, False),
        ):
            self.assertFalse(contrast_paths(changes, missing, kind, config, review))
        self.assertEqual(contrast_paths(files, other, "feature", settings, False), [TEST])
        for bad in (None, [], [" "], ["x" * 281], ["x", "y"], ["ghp_" + "a" * 38]):
            with self.assertRaises(InvalidAnswer):
                contracts.validate_omissions(other, bad)
        one = dict(status="ok", points=["Reuse the existing helper."], paths=[SOURCE])
        self.assertEqual(contracts.validate("brainstorm", one, {}, {SOURCE: BASE}, settings["edit"]), one)

    def exercise(self, root, mode, kind, smaller=None):
        repo = root / "repo"
        repo.mkdir()

        def git(*args):
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgSign=false",
                    "-c",
                    "core.hooksPath=/dev/null",
                    *args,
                ],
                cwd=repo,
                check=True,
                capture_output=True,
            )

        git("init", "-q")
        (repo / "src").mkdir()
        (repo / SOURCE).write_text(BASE)
        git("add", SOURCE)
        git("commit", "-qm", "fixture")
        tree = BaseTree(repo)
        if kind == "bug":
            task = "Return an empty string for an empty label."
            fixed = BASE.replace("if s else", "if s is not None else")
            test = "assert label('') == ''\n"
        else:
            task = "Support an optional prefix on a label."
            fixed = BASE.replace("label(s)", "label(s, prefix='')").replace(
                "return s.strip()", "return prefix + s.strip()"
            )
            test = "assert label(' a ', prefix='x') == 'xa'\n"
        control = "assert label(' a ') == 'a'\nassert label(None) is None\n"

        def run(source, assertions):
            return subprocess.run([sys.executable, "-I", "-c", source + assertions], capture_output=True).returncode

        self.assertNotEqual(run(BASE, test), 0)
        self.assertEqual(run(BASE, control), 0)

        def check(files, attempt):
            # Never execute model output. Compare exact fixture bytes before testing the constants.
            self.assertEqual(files, {SOURCE: fixed, TEST: test})
            self.assertEqual(run(fixed, test), 0)
            self.assertEqual(run(fixed, test + control), 0)
            if smaller == "full failure":
                return {"focused 1": "passed", "full 1": "failed"}, {"full 1": "regression"}
            return {"focused 1": "passed", "full 1": "passed"}, {}

        checks = Mock(tree=tree, side_effect=check)
        from goose.runner.pipeline import Checks

        checks.operator.side_effect = lambda: AgentWorkspace(tree, root / "manager", "fixture")
        checks.reader.side_effect = Checks(tree, dict(SETTINGS, image="fixture"), root).reader
        checks.contrast.return_value = ("passed" if smaller == "no contrast" else "failed", "passed")
        checks.workspace.side_effect = lambda: AgentWorkspace(
            tree, root / f"space{checks.workspace.call_count}", "fixture"
        )
        standard = dict(status="ok", points=["Observed"], paths=["@1"])
        order = []

        def ask(stage, packet, workspace=None):
            order.append(stage)
            if stage in ("surgical-changes", "swarm/manager", "review/group"):
                plan = dict(
                    standard, kind=kind, work=[work("@1"), work(TEST)], points=["Update @1", "Preserve default"]
                )
                if smaller:
                    plan["work"].append(work("src/helper.py"))
                if stage == "swarm/manager":
                    if not packet["memory"]:
                        return dict(standard, target="researcher")
                    plan["target"] = "plan"
                if stage == "review/group":
                    for item in plan["work"]:
                        item["requests"] = ["C1"]
                return plan
            if stage in PLAN_STAGES:
                return accepted(stage, SOURCE)
            if stage == "review/triage":
                return dict(standard, status="revise", intents=["change"])
            if stage == "swarm/coordinate":
                return dict(
                    standard,
                    target="both",
                    assignments={
                        role: dict(read=["@1"], write=[path], objective=task)
                        for role, path in (("implementer", SOURCE), ("tester", TEST))
                    },
                )
            if workspace and json.loads(workspace[-1]).get("read_only"):
                reader = tools.Workspace(json.loads(workspace[-1]))
                with self.assertRaises(tools.ToolError):
                    reader.call("create_file", {"path": TEST, "content": "pass"})
                if stage.endswith("reviewer") or stage.endswith("change-review"):
                    self.assertEqual(reader.text(SOURCE), fixed)
            if workspace and not json.loads(workspace[-1]).get("read_only"):
                space = tools.Workspace(json.loads(workspace[-1]))
                with self.assertRaises(tools.ToolError):
                    space.create_file("src/unplanned.py", "pass")
                if "swarm" in mode:
                    self.assertEqual(len(packet["work"]), 1)
                    self.assertNotIn("memory", packet)
                    self.assertNotIn("requests", packet)
                if stage in ("edit", "review/edit", "swarm/tester"):
                    space.create_file(TEST, test)
                else:
                    if "swarm" not in mode:
                        self.assertIn("src/helper.py" if smaller else SOURCE, packet["pending"])
                        self.assertIn(TEST, packet["diff"])
                    if not smaller or SOURCE in packet["pending"]:
                        space.replace_in_file(SOURCE, BASE, fixed)
                return dict(status="ok", points=["Done"])
            if stage in ("change-review", "swarm/reviewer", "review/change-review"):
                self.assertEqual(set(packet["changed_paths"]), {SOURCE, TEST})
                result = accepted("change-review", SOURCE)
                if smaller:
                    self.assertEqual(packet["unchanged_plan_paths"], ["src/helper.py"])
                    result["omissions"] = ["Existing label covers this case directly."]
                return dict(result, paths=["@1", "@2"])
            if stage == "review/answer":
                return dict(standard, paths=["@1", "@2"])
            return standard

        evidence = ({SOURCE: BASE}, [])
        if mode.startswith("review"):
            info = dict(number=1, head=tree.sha, title="Example", items=[dict(key="one", messages=[dict(body=task)])])
            with patch("goose.runner.review.context", return_value=evidence):
                response = review_round(tree, SETTINGS, info, "", ask, checks)
            self.assertIn(SOURCE, response["answers"]["one"])
            candidate = response["candidate"]
            self.assertNotIn("brainstorm", order)
        else:
            with patch("goose.runner.pipeline.context", return_value=evidence):
                candidate, outcome = pipeline(
                    tree,
                    dict(SETTINGS, targeted=["fixture"]) if smaller else SETTINGS,
                    task,
                    ask,
                    checks,
                    state={"mode": mode},
                )
            if smaller:
                checks.contrast.assert_called_with({SOURCE: fixed, TEST: test}, [TEST])
                if smaller != "passed":
                    self.assertIsNone(candidate)
                    self.assertEqual(checks.call_count, 0 if smaller == "no contrast" else 2)
                    return
                self.assertIn("Unchanged src/helper.py", candidate["summary"][1])
            self.assertEqual(outcome, "passed")
        self.assertEqual(result_manifest(candidate, tree, SETTINGS), [])
        self.assertEqual(checks.call_count, 1)
        self.assertEqual(len(candidate["history"]), 1 if "swarm" in mode else 2)
        self.assertEqual((repo / SOURCE).read_text(), BASE)
        self.assertFalse((repo / TEST).exists())
