import unittest

from goose.runner.agents import InvalidAnswer
from goose.runner.contracts import shape, validate


def accepted(stage, path):
    points = {
        "brainstorm": ["Small change", "Rewrite", "A: smaller"],
        "simplicity-first": ["Reuse", "No rewrite", "Existing helper"],
        "goal-driven-execution": ["Handles input - verify: test_a", "Retains default - verify: test_b"],
        "plan-review": ["R1: input covered", "R2: defaults covered"],
        "change-review": ["R1: regression test added", "R2: existing tests retained"],
    }.get(stage, ["Observation", "Limits"])
    result = dict(status="ok", points=points, paths=[path])
    if stage == "surgical-changes":
        result.update(kind="maintenance", work=[dict(path=path, action="Update behavior", check="Run existing checks")])
    return result


class ContractTests(unittest.TestCase):
    def test_independent_review_keeps_requirements_and_only_pending_work(self):
        from goose.runner.pipeline import single_review_packet

        goals = {"points": ["A - verify: example", "B - verify: control"]}
        previous = {"goal-driven-execution": goals, "plan-review": {"points": ["already correct"]}}
        work = [{"path": "a", "action": "chosen strategy"}, {"path": "b", "action": "cover compatibility"}]
        packet = dict(
            task="extend", clarifications=["keep defaults"], handoffs=previous, work=work, evidence={"a": "original"}
        )
        review = single_review_packet(packet, ["b"])
        self.assertEqual(review["handoffs"], {"goal-driven-execution": goals})
        self.assertEqual(review["work"], work[1:])
        self.assertEqual(single_review_packet(packet, [])["work"], [])
        for key in ("task", "evidence", "clarifications"):
            self.assertEqual(review[key], packet[key])
        self.assertEqual(len(packet["handoffs"]), 2)
        self.assertEqual(len(packet["work"]), 2)

    def test_ranked_helpers_stay_inside_search_hits(self):
        from unittest.mock import Mock

        from goose.runner.pipeline import related_sources

        tree = Mock()
        tree.text.return_value = "from .width import measure\nfrom .private import hidden"
        ranked = ["other/width.py", "src/layout.py", "src/width.py", "src/color.py"]
        self.assertEqual(related_sources(tree, ["tests/test_layout.py"], ranked), ["src/layout.py", "src/width.py"])
        tree.text.return_value = "ghp_" + "a" * 38 + "\nfrom .width import measure"
        self.assertEqual(related_sources(tree, ["tests/test_layout.py"], ranked), ["src/layout.py"])

    def test_routing_template_tracks_current_options(self):
        contract = shape("swarm/manager", {}, ["plan"])
        self.assertIn('"target": "plan"', contract)
        self.assertIn('"work"', contract)
        self.assertNotIn('"work"', shape("swarm/manager", {}, ["architect"]))
        self.assertNotIn("researcher", contract)
        self.assertIn('"assignments"', shape("swarm/coordinate", {}))
        self.assertIn('"intents"', shape("review/triage", {}))

    def test_exact_review_template(self):
        for count in range(2, 5):
            template = shape("plan-review", {"goal-driven-execution": {"points": ["goal"] * count}})
            for index in range(1, count + 1):
                self.assertIn(f"R{index}:", template)
            self.assertNotIn(f"R{count+1}:", template)

    def test_brainstorm_evaluates_evidence_without_parsing_prose(self):
        from goose.runner.pipeline import planning_reply

        def check(points, paths):
            data = dict(status="ok", points=points, paths=paths)
            return planning_reply("brainstorm", data, {}, {"src/x": "example"}, ["src/x"], None)

        ideas = ["Reuse the helper.", "It already handles defaults.", "A rewrite costs more.", "Check empty input."]
        for count in range(1, 5):
            self.assertEqual(check(ideas[:count], ["src/x"])["points"], ideas[:count])
        for points, paths in [
            (ideas, []),
            (ideas, ["missing"]),
            ([], ["src/x"]),
            (ideas + ["extra"], ["src/x"]),
            (["ghp_" + "a" * 38], ["src/x"]),
        ]:
            with self.assertRaises(InvalidAnswer):
                check(points, paths)

    def test_invalid_approvals(self):
        previous = {"goal-driven-execution": accepted("goal-driven-execution", "a")}
        for stage, points in [
            ("change-review", ["R1: yes", "R1: yes"]),
            ("plan-review", ["R1: yes"]),
            ("goal-driven-execution", ["x - verify: ", "y"]),
            ("surgical-changes", ["a", "b"]),
        ]:
            with self.subTest(stage=stage), self.assertRaises(InvalidAnswer):
                validate(stage, dict(accepted(stage, "a"), points=points), previous, {"a": "source"}, ["b"])


class DistributionTests(unittest.TestCase):
    def test_relay_outputs_match_both_workflow_copies(self):
        import re

        from goose.runner.progress import GOOSE

        workflow = (GOOSE / "install/goose.yml").read_text()
        relay = (GOOSE / "runner/action.yml").read_text()
        keys = set(re.findall(r"steps\.pipeline\.outputs\.([a-z0-9_]+)", workflow))
        self.assertEqual(keys, {"candidate_sha256", "publish", "tests_failing"})
        outputs = relay.split("outputs:\n")[1].split("\nruns:")[0]
        self.assertEqual(keys, set(re.findall(r"^  ([a-z0-9_]+):", outputs, re.M)))
        work, publish = workflow.split("\n  publish:\n")
        self.assertNotIn("secrets.", publish)
        self.assertNotIn("contents: write", work)
        self.assertEqual(workflow.count("persist-credentials: false"), workflow.count("uses: actions/checkout@"))

    def test_installed_prompt_contracts(self):
        from goose.runner.progress import GOOSE

        for path in (GOOSE / "prompts").glob("*/*.md"):
            with self.subTest(path=path):
                text = path.read_text(encoding="utf-8")
                self.assertTrue(text.strip())
                self.assertLessEqual(len(text), 6000)
                self.assertNotRegex(text, r"\{[{%#]")
