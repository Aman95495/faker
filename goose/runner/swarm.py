"""Coordinate owners on a single runner. Only validated files cross workspace boundaries."""

import json
import re
import time

from goose.runner import contracts
from goose.runner.progress import GOOSE, PLAN_STAGES, SECRET, emit
from goose.runner.publish import Refusal, allowed_path, matches


def configuration():
    data = json.loads((GOOSE / "swarm.yml").read_text())
    roles = data["specialists"]
    if (
        not isinstance(roles, list)
        or not roles
        or any(r not in ("researcher", "architect", "tester") for r in roles)
        or type(data["max_delegations"]) is not int
        or not 1 <= data["max_delegations"] <= 4
    ):
        raise Refusal("Invalid specialist selection or delegation budget.")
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
        self.grants = {}
        self.messages = []
        self.direct = None
        self.submitted = False
        self.delegations = 0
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
        if self.direct is not None:
            return self.direct.collect()
        files, actions = {}, []
        for role, space in self.workspaces.items():
            changed, history = space.collect()
            for path in changed:
                if (
                    path in files
                    or owner(path, self.config["test_paths"]) != role
                    or (role in self.grants and path not in self.grants[role])
                ):
                    raise Refusal("Conflicting swarm edits or incorrect file ownership.")
            files.update(changed)
            actions.extend(history)
        if files:
            self.checks.tree.validate(files, self.settings)
        return files, actions

    def collect(self):
        return self.integrated()

    def budget(self):
        if time.monotonic() >= self.deadline:
            raise Refusal("Swarm deadline reached. Time reserved for verification.")

    def plan(self, packet, ask):
        from goose.runner.agents import MalformedObservations
        from goose.runner.pipeline import handoff, model_stage

        display = PLAN_STAGES[0]
        evidence = packet["evidence"]
        manager = self.checks.operator()
        for turn in range(self.config["max_delegations"] + 1):
            self.budget()
            available = self.config["specialists"].copy() if turn < self.config["max_delegations"] else []
            available.extend(["submit", "self", "plan"])

            def choose(reply):
                if not isinstance(reply, dict) or reply.get("status") != "ok":
                    return handoff(reply, evidence)
                data = reply.copy()
                target = data.pop("target", None)
                if target == "submit":
                    files, _ = manager.collect()
                    if not files:
                        raise MalformedObservations(
                            "No files to submit. Inspect the workspace or request clarification."
                        )
                    self.checks.tree.validate(files, self.settings)
                    evidence.update(dict.fromkeys((p for p in files if p not in evidence), ""))
                    data["work"] = [
                        dict(path=p, action="Review the submitted change", check="Verify against task and controls")
                        for p in files
                    ]
                decision = (
                    contracts.planned(data, evidence, self.settings["edit"], self.checks.tree)
                    if target in ("plan", "self", "submit")
                    else handoff(data, evidence)
                )
                if SECRET.search(json.dumps(target, ensure_ascii=False)):
                    raise Refusal("Unsafe assignment.")
                if target not in available:
                    raise MalformedObservations("Add a top-level target. Allowed now: " + ", ".join(available))
                if not decision["paths"]:
                    raise MalformedObservations("Select at least one citation ID for the assignment.")
                return dict(decision, target=target)

            work = dict(
                packet,
                available=available,
                memory=self.messages.copy(),
                remaining=self.config["max_delegations"] - turn,
            )
            decision = model_stage(display, "swarm/manager", work, ask, choose, workspace=manager)
            if decision["status"] != "ok":
                return decision
            role = decision.pop("target")
            current, _ = manager.collect()
            if current and role == "plan":
                raise Refusal("Cannot switch existing manager edits to disjoint writer workspaces.")
            if role in ("self", "submit"):
                packet["handoffs"]["plan"] = decision
                self.direct = manager
                self.submitted = role == "submit"
                self.direct.write = [item["path"] for item in decision["work"]]
                self.send(display, "orchestrator", "orchestrator", decision["points"], decision["paths"], 0)
                return decision
            if role == "plan":
                self.send(display, "orchestrator", "reviewer", decision["points"], decision["paths"], 0)
                gate = model_stage(
                    display,
                    "swarm/gate",
                    dict(packet, handoffs={"proposal": decision}),
                    ask,
                    lambda r: handoff(r, evidence),
                    reader=self.checks.reader(),
                )
                if gate["status"] == "ok":
                    self.send(display, "reviewer", "orchestrator", gate["points"], gate["paths"], 0)
                    packet["handoffs"].update(plan=decision, approval=gate)
                return gate
            self.send(display, "orchestrator", role, decision["points"], decision["paths"], 0)
            self.delegations += 1
            selected = {p: evidence[p] for p in decision["paths"]}
            worker = dict(task=" ".join(decision["points"]), evidence=selected, handoffs={}, role=role)
            name = "investigate" if role == "tester" else role
            reader = self.checks.reader(current)
            reader.owner, reader.read, reader.write = role, list(selected), []
            report = model_stage(display, "swarm/" + name, worker, ask, lambda r: handoff(r, selected), reader=reader)
            if report["status"] != "ok":
                return report
            self.send(display, role, "orchestrator", report["points"], report["paths"], 0)
        raise Refusal("Delegation budget exhausted.")

    def act(self, stage, packet, ask, attempt):
        """The manager can interrupt its own editing session for scoped investigations."""
        from goose.runner.agents import MalformedObservations
        from goose.runner.pipeline import handoff, model_stage, session_result

        while True:
            self.budget()
            available = self.config["specialists"] if self.delegations < self.config["max_delegations"] else []

            def decision(reply):
                if not isinstance(reply, dict) or "target" not in reply:
                    return session_result(reply)
                data = reply.copy()
                role = data.pop("target")
                if role not in available or data.get("status") != "ok":
                    raise MalformedObservations("Choose an available specialist or submit without target.")
                changed, _ = self.direct.collect()
                inspected = set(packet["evidence"]) | set(changed) | set(self.direct.opened())
                request = handoff(data, inspected)
                if not request["paths"]:
                    raise MalformedObservations("Give exact files for the investigation.")
                return dict(request, target=role)

            result = model_stage(
                stage,
                "swarm/act",
                dict(packet, available=available, memory=self.messages.copy()),
                ask,
                decision,
                workspace=self.direct,
            )
            if "target" not in result:
                return result
            role = result["target"]
            self.delegations += 1
            self.send(stage, "orchestrator", role, result["points"], result["paths"], attempt)
            files, _ = self.direct.collect()
            reader = self.checks.reader(files)
            reader.owner, reader.read, reader.write = role, result["paths"], []
            selected = dict.fromkeys(result["paths"], "")
            work = dict(task=" ".join(result["points"]), evidence=selected, handoffs={}, role=role)
            name = "investigate" if role == "tester" else role
            report = model_stage(stage, "swarm/" + name, work, ask, lambda r: handoff(r, selected), reader=reader)
            if report["status"] != "ok":
                return report
            self.send(stage, role, "orchestrator", report["points"], report["paths"], attempt)

    def execute(self, stage, packet, ask, attempt):
        from goose.runner.agents import MalformedObservations
        from goose.runner.pipeline import handoff, model_stage, session_result

        if self.submitted and attempt == 1:
            return dict(status="ok", points=packet["handoffs"]["plan"]["points"])
        if self.direct is not None:
            direct = self.act(stage, packet, ask, attempt)
            if direct.get("error"):
                return dict(status="revise", points=[direct["error"]], paths=[])
            return direct

        def route(reply):
            if not isinstance(reply, dict) or reply.get("status") != "ok":
                return handoff(reply, packet["evidence"])
            if SECRET.search(json.dumps(reply, ensure_ascii=False)):
                raise Refusal("Unsafe assignment.")
            data = reply.copy()
            target = data.pop("target", None)
            jobs = data.pop("assignments", None)
            decision = handoff(data, packet["evidence"])
            if target not in ("tester", "implementer", "both"):
                raise MalformedObservations("Choose tester, implementer or both.")
            roles = ["tester", "implementer"] if target == "both" else [target]
            if not isinstance(jobs, dict) or set(jobs) != set(roles):
                raise MalformedObservations("Give one assignment for each chosen role.")
            if attempt > 1 and repair_target(
                target, self.integrated()[0], packet["failed_checks"], self.config["test_paths"]
            ) not in (target, *roles):
                raise MalformedObservations("Include the owners of all files in the diagnostics.")
            for role, job in jobs.items():
                if not isinstance(job, dict) or set(job) != {"objective", "read", "write"}:
                    raise MalformedObservations("Assignments require objective, read and write.")
                handoff(dict(status="ok", points=[job["objective"]], paths=job["read"]), packet["evidence"])
                writes = job["write"]
                if not job["read"] or not isinstance(writes, list) or not 1 <= len(writes) <= 6:
                    raise MalformedObservations("Give one to six exact read and write paths.")
                if any(
                    not allowed_path(p)
                    or not matches(p, self.settings["edit"])
                    or owner(p, self.config["test_paths"]) != role
                    for p in writes
                ):
                    raise Refusal("Assignment outside permitted file ownership.")
            planned = {item["path"] for item in packet["work"]}
            assigned = {path for job in jobs.values() for path in job["write"]}
            if not assigned <= planned:
                raise Refusal("Assignment outside approved plan.")
            if not set(packet["pending"]) <= assigned:
                raise MalformedObservations("Assign every pending file to its correct owner in this round.")
            return dict(decision, assignments=jobs)

        self.budget()
        work = dict(packet, test_paths=self.config["test_paths"], memory=self.messages.copy(), round=attempt)
        decision = model_stage(
            stage, "swarm/coordinate", work, ask, route, reader=self.checks.reader(self.integrated()[0])
        )
        if decision["status"] != "ok":
            return decision
        issues = []
        for role, job in decision["assignments"].items():
            self.budget()
            self.send(stage, "orchestrator", role, [job["objective"]], job["write"], attempt)
            space = self.workspace(role)
            space.read = job["read"]
            space.write = job["write"]
            self.grants.setdefault(role, set()).update(space.write)
            request = dict(
                task=job["objective"],
                role=role,
                round=attempt,
                edit_scope=space.write,
                kind=packet["kind"],
                work=[
                    {k: v for k, v in item.items() if k != "requests"}
                    for item in packet["work"]
                    if item["path"] in space.write
                ],
                pending=[path for path in space.write if path in packet["pending"]],
                evidence={p: packet["evidence"][p] for p in space.read},
                handoffs={},
            )
            result = model_stage(stage, "swarm/" + role, request, ask, session_result, workspace=space)
            if result["status"] == "needs_clarification":
                return result
            try:
                files, _ = space.collect()
            except Exception:
                emit(stage, "failed", f"{role} workspace collection failed")
                raise
            missing = sorted(set(space.write) - set(files))
            report = list(result["points"])
            if result.get("error") or missing or result["status"] != "ok":
                issue = (
                    role + ": " + (result.get("error") or ("assignment incomplete" if missing else result["status"]))
                )
                issues.append(issue)
                report.append(issue)
                emit(stage, "active", issue)
            if missing:
                report.append("Assigned files still unchanged: " + ", ".join(missing))
            self.send(stage, role, "orchestrator", report, sorted(files), attempt)
        if issues:
            emit(stage, "failed", "Unverified assigned work · " + " · ".join(issues))
            return dict(status="revise", points=issues, paths=[])
        try:
            files, _ = self.integrated()
        except Exception:
            emit(stage, "failed", "Integration of assigned work failed")
            raise
        emit(stage, "active", f"Integrated {len(files)} files from isolated workspaces")
        return {"status": "ok" if files else result["status"], "points": decision["points"]}
