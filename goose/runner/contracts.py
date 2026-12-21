"""Planning contracts. IDs come from the runner, never from generated prose."""

import json

from goose.runner.progress import GOOSE

FIELDS = {
    "context": ("Observed behavior", "Missing evidence or limits"),
    "brainstorm": ("Option A and tradeoff", "Option B and tradeoff", "Recommendation starting with A or B"),
    "think-before-coding": ("Interpretation", "Assumption or ambiguity"),
    "simplicity-first": ("Minimal solution", "Exclusions", "Reuse"),
    "surgical-changes": ("Intended changes", "Unchanged behavior"),
}


def prompt(stage):
    group, _, name = stage.rpartition("/")
    folder = {"": "singleAgent", "swarm": "multiAgent", "review": "reviewAddressAgent"}[group]
    return GOOSE / "prompts" / folder / (name + ".md")


def criteria(previous):
    return {f"R{i}": point for i, point in enumerate(previous.get("goal-driven-execution", {}).get("points", []), 1)}


def rule(stage, previous):
    if stage in FIELDS:
        labels = FIELDS[stage]
        return (
            f"On ok give exactly {len(labels)} points in this order: "
            + ", ".join(labels)
            + ". Cite relevant files by ID."
        )
    if stage == "goal-driven-execution":
        return "On ok give 2-4 distinct points each formatted as observable outcome - verify: specific check."
    if stage in ("plan-review", "change-review") and criteria(previous):
        ids = list(criteria(previous))
        return f"On ok give exactly {len(ids)} points, one per requirement in order. Prefix each with the ID and colon. Required IDs: {', '.join(ids)}. Do not approve missing coverage."
    return ""


def shape(stage, previous, available=()):
    """A filled-in shape is less ambiguous than a generic array length plus prose."""
    if stage == "swarm/manager":
        return (
            " Mandatory ok shape: "
            + json.dumps(
                dict(target=available[-1], status="ok", points=["specific assignment or final plan"], paths=["@1"])
            )
            + ". Choose one target exactly. Never omit target or use the literal alternatives."
        )
    if stage == "swarm/coordinate":
        job = dict(objective="specific behavior to implement", read=["@1"], write=["@1"])
        return (
            " Required ok shape for a single owner: "
            + json.dumps(
                dict(
                    target="implementer", assignments={"implementer": job}, status="ok", points=["reason"], paths=["@1"]
                )
            )
            + ". Choose the actual owner and paths. For both use two assignments keyed tester and implementer."
        )
    if stage == "review/triage":
        return ' Required change example: {"status":"revise","intents":["suggestion","change"],"points":["reason"],"paths":["@1"]}. Always supply intents for ok or revise.'
    if stage in FIELDS:
        points = list(FIELDS[stage])
        if stage == "brainstorm":
            points[-1] = "A: reason for preferring this approach (or B: reason)"
    elif stage in ("plan-review", "change-review") and criteria(previous):
        points = [f"{key}: explain the concrete evidence" for key in criteria(previous)]
    elif stage == "goal-driven-execution":
        points = ["observable behavior - verify: check name", "compatibility condition - verify: regression test"]
    else:
        return ""
    return (
        " On approval only, follow this exact shape. Replace sample text and select actual citation IDs. "
        + json.dumps(dict(status="ok", points=points, paths=["@1"]))
    )


def validate(stage, result, previous, evidence, edit):
    from goose.runner.agents import InvalidAnswer, MalformedObservations
    from goose.runner.publish import matches

    if result["status"] != "ok":
        return result
    points, paths = result["points"], result["paths"]
    if stage == "surgical-changes" and any(not matches(path, edit) for path in paths):
        raise InvalidAnswer("Proposed edit outside project scope.")
    if stage in FIELDS and evidence and not paths:
        raise MalformedObservations("Cite relevant evidence paths or stop for missing evidence.")
    if stage in FIELDS and len(points) != len(FIELDS[stage]):
        raise MalformedObservations(rule(stage, previous))
    if stage == "brainstorm" and (points[0] == points[1] or points[-1].split()[0].rstrip(":.,") not in ("A", "B")):
        raise MalformedObservations(rule(stage, previous))
    if stage == "goal-driven-execution":
        pairs = [point.partition(" - verify: ") for point in points]
        if (
            len(set(p[0].strip().casefold() for p in pairs)) != len(points)
            or len(points) < 2
            or any(not goal.strip() or not check.strip() for goal, _, check in pairs)
        ):
            raise MalformedObservations(rule(stage, previous))
    ids = criteria(previous)
    if stage in ("plan-review", "change-review") and ids:
        if len(ids) != len(points) or any(
            not text.startswith(key + ":") or not text.partition(":")[2].strip() for key, text in zip(ids, points)
        ):
            raise MalformedObservations(rule(stage, previous))
    return result


def vertex_schema(stage, available=()):
    """Bound the wire shape. The stage validator still decides which answers are admissible."""

    def strings(limit, **item):
        return {"type": "ARRAY", "items": {"type": "STRING", **item}, "maxItems": limit}

    fields = {
        "status": {"type": "STRING", "enum": ["ok", "needs_clarification", "revise", "unsafe"]},
        "points": dict(
            strings(4, description="One concise printable line. Aim for 160 characters. Hard limit 280 characters."),
            minItems=1,
        ),
        "paths": strings(6),
    }
    if stage == "review/triage":
        fields["intents"] = strings(5, enum=["question", "verify", "change", "suggestion", "disagree"])
    elif stage == "swarm/manager":
        fields["target"] = {"type": "STRING", "enum": list(available)}
    elif stage == "swarm/coordinate":
        job = {
            "type": "OBJECT",
            "properties": {"objective": {"type": "STRING"}, "read": strings(6), "write": strings(6)},
            "required": ["objective", "read", "write"],
        }
        fields["target"] = {"type": "STRING", "enum": ["tester", "implementer", "both"]}
        fields["assignments"] = {"type": "OBJECT", "properties": {"tester": job, "implementer": job}}
    return {"type": "OBJECT", "properties": fields, "required": ["status", "points", "paths"]}
