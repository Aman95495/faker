import unittest

from goose.runner.agents import InvalidAnswer
from goose.runner.contracts import validate


def accepted(stage, path):
    points = {
        "brainstorm": ["Small change", "Rewrite", "A: smaller"],
        "simplicity-first": ["Reuse", "No rewrite", "Existing helper"],
        "goal-driven-execution": ["Handles input - verify: test_a", "Retains default - verify: test_b"],
        "plan-review": ["R1: input covered", "R2: defaults covered"],
        "change-review": ["R1: regression test added", "R2: existing tests retained"],
    }.get(stage, ["Observation", "Limits"])
    return dict(status="ok", points=points, paths=[path])


class ContractTests(unittest.TestCase):
    def test_invalid_approvals(self):
        previous = {"goal-driven-execution": accepted("goal-driven-execution", "a")}
        for stage, points in [
            ("brainstorm", ["a", "b", "C: neither"]),
            ("change-review", ["R1: yes", "R1: yes"]),
            ("plan-review", ["R1: yes"]),
            ("goal-driven-execution", ["x - verify: ", "y"]),
            ("surgical-changes", ["a", "b"]),
        ]:
            with self.subTest(stage=stage), self.assertRaises(InvalidAnswer):
                validate(stage, dict(accepted(stage, "a"), points=points), previous, {"a": "source"}, ["b"])
