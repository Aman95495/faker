"""Planning contracts. IDs come from the runner, never from generated prose."""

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
        return "On ok give one point per criterion, in order, starting R1: evidence, R2: evidence, etc. Do not approve missing coverage."
    return ""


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
