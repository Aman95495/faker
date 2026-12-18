"""Coordinate owners on a single runner. Only validated files cross workspace boundaries."""

import json
import re
import time

from goose.runner.progress import GOOSE, PLAN_STAGES, SECRET, emit
from goose.runner.publish import Refusal, allowed_path, matches


def configuration():
    data = json.loads((GOOSE / "swarm.yml").read_text())
    roles = data["roles"]
    if set(roles) != set(PLAN_STAGES) or not set(roles.values()) <= {
        "researcher",
        "architect",
        "orchestrator",
        "tester",
        "reviewer",
    }:
        raise Refusal("Assign a swarm role to each planning stage in swarm.yml.")
    paths = data["test_paths"]
    if (
        not isinstance(paths, list)
        or not paths
        or any(
            not isinstance(pattern, str) or not allowed_path(pattern.replace("*", "x").replace("?", "x"))
            for pattern in paths
        )
    ):
        raise Refusal("Invalid swarm test paths.")
    return data


def owner(path, patterns):
    return "tester" if matches(path, patterns) else "implementer"


def repair_target(target, files, failures, patterns):
    """Never omit the owner of a changed file named in a location diagnostic."""
    owners = set()
    for detail in failures.values():
        for line in detail.splitlines():
            match = re.match(r"^(?:/repo/)?([^:]+):[0-9]+:[0-9]+:", line)
            if match and match[1] in files:
                owners.add(owner(match[1], patterns))
    if not owners:
        return target
    if len(owners) == 1 and len(files) == 1:
        return next(iter(owners))
    return target if owners == {target} else "both"


class Team:
    """Serialize model sessions to share pacing. Each writer owns a separate checkout."""

    def __init__(self, checks, settings):
        self.checks = checks
        self.settings = settings
        self.config = configuration()
        self.workspaces = {}
        self.messages = []
        self.deadline = time.monotonic() + 45 * 60

    def send(self, stage, sender, recipient, points, paths, attempt):
        record = dict(
            sender=sender,
            recipient=recipient,
            points=points,
            paths=paths,
            round=attempt,
            id=len(self.messages) + 1,
            base=self.checks.tree.sha,
        )
        self.messages.append(record)
        emit(stage, "active", f"{sender} → {recipient}", [("Team message", json.dumps(record))])

    def workspace(self, role):
        if role not in self.workspaces:
            space = self.checks.workspace()
            space.owner = role
            self.workspaces[role] = space
        return self.workspaces[role]

    def integrated(self):
        files, actions = {}, []
        for role, space in self.workspaces.items():
            changed, history = space.collect()
            for path in changed:
                if path in files or owner(path, self.config["test_paths"]) != role:
                    raise Refusal("Conflicting swarm edits or incorrect file ownership.")
            files.update(changed)
            actions.extend(history)
        if files:
            self.checks.tree.validate(files, self.settings)
        return files, actions

    def sync(self, role):
        """Make peer edits visible for tests without giving the recipient write ownership."""
        space = self.workspace(role)
        combined, _ = self.integrated()
        peer_files = {p: text for p, text in combined.items() if owner(p, self.config["test_paths"]) != role}
        for path in getattr(space, "peer_paths", set()) - peer_files.keys():
            original = self.checks.tree.text(path)
            target = space.root / path
            if original is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(original.encode())
        for path, text in peer_files.items():
            target = space.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode())
        space.peer_paths = set(peer_files)
        return space

    def collect(self):
        return self.integrated()

    def execute(self, stage, packet, ask, attempt):
        from goose.runner.agents import MalformedObservations
        from goose.runner.pipeline import handoff, model_stage, session_result

        def route(reply):
            if not isinstance(reply, dict) or reply.get("status") != "ok":
                return handoff(reply, packet["evidence"])
            data = reply.copy()
            target = data.pop("target", None)
            decision = handoff(data, packet["evidence"])
            if SECRET.search(json.dumps(target, ensure_ascii=False)):
                raise Refusal("Unsafe assignment.")
            if target not in ("tester", "implementer", "both"):
                raise MalformedObservations("Set the top-level target field to tester, implementer or both.")
            decision["target"] = target
            return decision

        if time.monotonic() >= self.deadline:
            raise Refusal("Swarm editing deadline reached. Time reserved for verification.")
        work = dict(packet, test_paths=self.config["test_paths"], messages=self.messages[-8:], round=attempt)
        decision = model_stage(stage, "swarm/coordinate", work, ask, route)
        if decision["status"] != "ok":
            return decision
        target = decision["target"]
        if attempt > 1 and packet["failed_checks"]:
            files, _ = self.integrated()
            target = repair_target(target, files, packet["failed_checks"], self.config["test_paths"])
            if target != decision["target"]:
                emit(stage, "active", f"Routing repair to {target} based on failed check locations")
                decision = dict(decision, target=target)
        roles = ["tester", "implementer"] if target == "both" else [target]
        for role in roles:
            if time.monotonic() >= self.deadline:
                raise Refusal("Swarm editing deadline reached.")
            self.send(stage, "orchestrator", role, decision["points"], decision["paths"], attempt)
            space = self.sync(role)
            scope = (
                "Tests only. Leave all documentation and implementation to the implementer."
                if role == "tester"
                else "Implementation and documentation only. Leave tests to the tester."
            )
            request = dict(work, assignment=decision, messages=self.messages[-8:], role=role)
            request["task"] = f"Your assignment: {scope} Shared project goal for context: {work['task']}"
            result = model_stage(stage, "swarm/" + role, request, ask, session_result, workspace=space)
            if result["status"] == "needs_clarification":
                return result
            files, actions = space.collect()
            notes = result["points"] + [line for line in actions if line.startswith("run_tests ")][-2:]
            recipient = "implementer" if role == "tester" and target == "both" else "orchestrator"
            self.send(stage, role, recipient, notes, sorted(files), attempt)
        files, _ = self.integrated()
        emit(stage, "active", f"Integrated {len(files)} files from isolated workspaces")
        return {"status": "ok" if files else result["status"], "points": decision["points"]}
