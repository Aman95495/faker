"""Planning contracts. IDs come from the runner, never from generated prose."""

import json
import re

from copy import deepcopy

from goose.runner.progress import FLOW, GOOSE

FIELDS = {
    "context": ("Observed behavior", "Missing evidence or limits"),
    "think-before-coding": ("Interpretation", "Assumption or ambiguity"),
    "simplicity-first": ("Minimal solution", "Exclusions", "Reuse"),
    "surgical-changes": ("Intended changes", "Unchanged behavior"),
}


def prompt(stage):
    group, _, name = stage.rpartition("/")
    folder = {"": "singleAgent", "swarm": "multiAgent", "review": "reviewAddressAgent"}[group]
    if not group:
        name = FLOW.get("execution", {}).get(stage, {}).get("prompt", name)
        name = next((s.get("prompt", name) for s in FLOW["plan"] if s["id"] == stage), name)
    return GOOSE / "prompts" / folder / (name + ".md")


def criteria(previous):
    return {f"R{i}": point for i, point in enumerate(previous.get("goal-driven-execution", {}).get("points", []), 1)}


def rule(stage, previous):
    if stage == "brainstorm":
        return "Cite relevant evidence. Use one to four points for the recommendation and supporting reasoning."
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
    template = output_shape(stage, previous, available)
    if stage in PLANNERS and (stage != "swarm/manager" or "plan" in available):
        return (
            template
            + (" For plan or self include kind and work:" if stage == "swarm/manager" else "")
            + plan_shape(stage)
        )
    return template


def output_shape(stage, previous, available=()):
    """A filled-in shape is less ambiguous than a generic array length plus prose."""
    if stage == "review/group":
        return " Map required edits to request_id values from requests."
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
        return ' Required change example: {"status":"revise","intents":["suggestion"],"action":"implement","assessment":"trade-off","confidence":"high","points":["reason"],"paths":["@1"]}. Always supply intents for ok or revise.'
    if stage == "brainstorm":
        points = ["Recommended approach", "Reason based on evidence"]
    elif stage in FIELDS:
        points = list(FIELDS[stage])
    elif stage in ("plan-review", "change-review") and criteria(previous):
        points = [f"{key}: explain the concrete evidence" for key in criteria(previous)]
    elif stage == "goal-driven-execution":
        points = ["observable behavior - verify: check name", "compatibility condition - verify: regression test"]
    else:
        return ""
    return (
        " On approval, include these fields. Replace sample text and select all required citation IDs. "
        + json.dumps(dict(status="ok", points=points, paths=["@1"]))
    )


def validate(stage, result, previous, evidence, edit):
    from goose.runner.agents import InvalidAnswer, MalformedObservations

    if result["status"] != "ok":
        return result
    points, paths = result["points"], result["paths"]
    if stage == FLOW["files_from"]:
        from goose.runner.publish import matches

        if not result.get("work"):
            raise MalformedObservations("Missing file-level work plan.")
        if any(not matches(item["path"], edit) for item in result["work"]):
            raise InvalidAnswer("Work outside permitted edit scope.")
    if (stage in FIELDS or stage == "brainstorm") and evidence and not paths:
        raise MalformedObservations("Cite relevant evidence paths or stop for missing evidence.")
    if stage in FIELDS and len(points) != len(FIELDS[stage]):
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


def vertex_schema(stage, available=(), omissions=False):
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
    if stage in PLANNERS and (stage != "swarm/manager" or "plan" in available):
        fields.update(plan_schema(stage))
    if omissions:
        fields["omissions"] = strings(6)
    if stage == "review/triage":
        fields["action"] = {
            "type": "STRING",
            "enum": ["answer", "verify", "implement", "partial", "decline", "clarify"],
        }
        fields["confidence"] = {"type": "STRING", "enum": ["low", "medium", "high"]}
        fields["assessment"] = {"type": "STRING"}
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


# Paths in work bound the authorized edits. Evidence paths can also be read-only references.
PLANNERS = (FLOW["files_from"], "swarm/manager", "review/group")


def plan_shape(stage):
    item = dict(path="@1", action="specific symbol and intended behavior", check="observable result and check")
    if stage == "review/group":
        item["requests"] = ["C1"]
    return (
        ' For an approved execution plan add top-level kind ("bug", "feature" or "maintenance") and work, '
        "one item per required file, 1-6 files total. Use an evidence ID for existing files or an exact path for a new file. "
        "Keep read-only dependencies in paths, never work. No scratch files. Each action and check is one line, at most 280 characters. "
        "Example additional fields: " + json.dumps(dict(kind="bug", work=[item]))
    )


def plan_schema(stage):
    fields = {key: {"type": "STRING"} for key in ("path", "action", "check")}
    if stage == "review/group":
        fields["requests"] = {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": 12}
    return dict(
        kind={"type": "STRING", "enum": ["bug", "feature", "maintenance"]},
        work={
            "type": "ARRAY",
            "maxItems": 6,
            "items": {"type": "OBJECT", "properties": fields, "required": list(fields)},
        },
    )


def resolve_refs(result, refs):
    """Remove call-local citation numbers before any handoff, delegation or checkpoint."""
    from goose.runner.agents import InvalidAnswer

    def path(value):
        return refs.get(value, value) if isinstance(value, str) else value

    def expand(value):
        def resolve(match):
            if match[0] not in refs:
                raise InvalidAnswer("Unknown inline evidence citation.")
            return refs[match[0]]

        return re.sub(r"(?<![\w@])@\d+\b", resolve, value) if isinstance(value, str) else value

    if not isinstance(result, dict):
        return result

    result = deepcopy(result)
    for key, transform in (("paths", path), ("points", expand), ("omissions", expand)):
        if isinstance(result.get(key), list):
            result[key] = [transform(v) for v in result[key]]
    if isinstance(result.get("assignments"), dict):
        for job in result["assignments"].values():
            if not isinstance(job, dict):
                continue
            for key in ("read", "write"):
                if isinstance(job.get(key), list):
                    job[key] = [path(v) for v in job[key]]
            if "objective" in job:
                job["objective"] = expand(job["objective"])
    if isinstance(result.get("work"), list):
        for item in result["work"]:
            if isinstance(item, dict):
                for key in ("path", "action", "check"):
                    if key in item:
                        item[key] = path(item[key]) if key == "path" else expand(item[key])
    return result


def planned(reply, evidence, edit, tree, requests=()):
    """Validate a bounded plan before any tool has write access."""
    from goose.runner.agents import InvalidAnswer, MalformedObservations
    from goose.runner.pipeline import handoff, observations_error
    from goose.runner.progress import SECRET
    from goose.runner.publish import MAX_FILES, allowed_path, matches

    if not isinstance(reply, dict) or reply.get("status") != "ok":
        return handoff(reply, evidence)
    if SECRET.search(json.dumps(reply, ensure_ascii=False)):
        raise InvalidAnswer("Plan contains apparent credentials.")
    data = reply.copy()
    kind, work = data.pop("kind", None), data.pop("work", None)
    decision = handoff(data, evidence)
    if kind not in ("bug", "feature", "maintenance") or not isinstance(work, list) or not 1 <= len(work) <= MAX_FILES:
        raise MalformedObservations("Include kind and one work item per required file.")
    fields = {"path", "action", "check"} | ({"requests"} if requests else set())
    seen, covered = set(), set()
    for item in work:
        if not isinstance(item, dict) or set(item) != fields or observations_error([item["action"], item["check"]]):
            raise MalformedObservations(
                "Give each file a concise action and a verifiable check using the stated fields."
            )
        path = item["path"]
        if not allowed_path(path) or not matches(path, edit):
            raise InvalidAnswer("Work outside permitted edit scope.")
        if path not in evidence and tree is not None and path in tree.entries:
            raise InvalidAnswer("Plan references an existing file outside the evidence.")
        if path in seen:
            raise MalformedObservations("Combine work for the same file.")
        seen.add(path)
        if requests:
            ids = item["requests"]
            if not isinstance(ids, list) or not ids or any(i not in requests for i in ids) or len(ids) != len(set(ids)):
                raise MalformedObservations("Map each edit to distinct current change request IDs.")
            covered.update(ids)
    if covered != set(requests):
        raise MalformedObservations("Cover every change request or stop for clarification.")
    if kind in ("bug", "feature"):
        from goose.runner.swarm import configuration

        tests = configuration()["test_paths"]
        if all(matches(path, tests) for path in seen):
            raise MalformedObservations(
                "A behavior change needs an implementation file. For test-only tasks use maintenance."
            )
    return dict(decision, kind=kind, work=work)


OMISSION_RULE = (
    " Some planned files were left unchanged. Reject missing behavior or a file explicitly requested by the user. "
    "Approve a smaller patch only if each omitted edit is demonstrably unnecessary. For ok add omissions, an array "
    "of one explanation per unchanged_plan_paths entry in order, each up to 280 characters. "
    "Cite the concrete implementation or test that covers that behavior. Otherwise return revise."
)


def validate_omissions(paths, reasons):
    from goose.runner.agents import InvalidAnswer, MalformedObservations
    from goose.runner.progress import SECRET

    if SECRET.search(json.dumps(reasons, ensure_ascii=False)):
        raise InvalidAnswer("Omission explanation contains apparent credentials.")
    if (
        not isinstance(reasons, list)
        or len(reasons) != len(paths)
        or any(
            not isinstance(reason, str) or not reason.isprintable() or len(reason) > 280 or not reason.strip()
            for reason in reasons
        )
    ):
        raise MalformedObservations(OMISSION_RULE)
