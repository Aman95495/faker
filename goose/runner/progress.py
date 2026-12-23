"""Shared, bounded event schema. Cloud progress is visible to repository readers."""

import json
import os
import re
import time

from pathlib import Path

GOOSE = Path(__file__).resolve().parents[1]
# Stages after planning are fixed: the runner owns edit, review, verification, repair and publication.
FIXED_STAGES = (
    ("edit", "Implementation"),
    ("change-review", "Change review"),
    ("verification", "Verification"),
    ("repair-1", "Repair 1"),
    ("change-review-2", "Review after repair 1"),
    ("verification-2", "Verify repair 1"),
    ("repair-2", "Repair 2"),
    ("change-review-3", "Review after repair 2"),
    ("verification-3", "Verify repair 2"),
    ("publish", "PR publication and replies"),
)
STAGE_ID = re.compile(r"[a-z][a-z0-9-]{1,39}")


def load_flow(path=GOOSE / "flow.yml"):
    """Read and validate the planning flow. See "Change the flow" in goose/README.md."""
    try:
        flow = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(flow, dict) or flow.keys() - {"execution", "budget"} != {
            "plan",
            "files_from",
            "edit_handoffs",
            "pr_notes",
        }:
            raise ValueError("expected keys plan, files_from, edit_handoffs and pr_notes")
        budgets = flow.get("budget", {})
        if not isinstance(budgets, dict) or budgets.keys() - {"calls", "seconds", "tokens", "cost_microusd"}:
            raise ValueError("invalid run budget")
        for key, ceiling in (
            ("calls", 100),
            ("seconds", 3000),
            ("tokens", 100_000_000),
            ("cost_microusd", 100_000_000),
        ):
            if key in budgets and (type(budgets[key]) != int or not 1 <= budgets[key] <= ceiling):
                raise ValueError(f"invalid run budget for {key}")
        execution = flow.get("execution", {})
        if not isinstance(execution, dict) or execution.keys() - {"order", "edit", "repair", "change-review"}:
            raise ValueError("invalid execution settings")
        if execution.get("order", ["review", "verify"]) not in (["review", "verify"], ["verify", "review"]):
            raise ValueError("review and verify are mandatory")
        for role, spec in execution.items():
            if role == "order":
                continue
            if not isinstance(spec, dict) or spec.keys() - {"prompt", "timeout", "retries", "turns", "tools"}:
                raise ValueError("invalid execution stage policy")
            for key, low, high in (("turns", 1, 40), ("timeout", 1, 900), ("retries", 0, 2)):
                if key in spec and (type(spec[key]) != int or not low <= spec[key] <= high):
                    raise ValueError("invalid execution budget")
            name = spec.get("prompt", role)
            if not STAGE_ID.fullmatch(name) or not (GOOSE / "prompts/singleAgent" / (name + ".md")).is_file():
                raise ValueError("invalid execution prompt")
            allowed = {"search", "list_files", "read_file"}
            if role != "change-review":
                allowed.update({"replace_in_file", "create_file", "delete_file", "run_tests"})
            if "tools" in spec and (not isinstance(spec["tools"], list) or not set(spec["tools"]) <= allowed):
                raise ValueError("invalid execution tool grant")
        plan = flow["plan"]
        if not isinstance(plan, list) or not 1 <= len(plan) <= 12:
            raise ValueError("plan must list 1 to 12 stages")
        reserved = {stage for stage, _ in FIXED_STAGES} | {"repair"}
        for stage in plan:
            if not isinstance(stage, dict) or not {"id", "label"} <= stage.keys() <= {
                "id",
                "label",
                "group",
                "about",
                "prompt",
                "tools",
                "inputs",
                "output",
                "when",
                "turns",
                "timeout",
                "retries",
            }:
                raise ValueError("each plan stage needs id and label, and may have group and about")
            if not isinstance(stage["id"], str) or not STAGE_ID.fullmatch(stage["id"]) or stage["id"] in reserved:
                raise ValueError(f"invalid or reserved stage id {stage['id']!r}")
            for key, limit in (("label", 40), ("group", 40), ("about", 200)):
                if key in stage and (not isinstance(stage[key], str) or not 0 < len(stage[key]) <= limit):
                    raise ValueError(f"{stage['id']}: {key} must be 1 to {limit} characters")
            prompt = stage.get("prompt", stage["id"])
            if not isinstance(prompt, str) or not STAGE_ID.fullmatch(prompt):
                raise ValueError("invalid prompt name")
            if not (GOOSE / "prompts" / "singleAgent" / f"{prompt}.md").is_file():
                raise ValueError(f"missing prompt goose/prompts/singleAgent/{stage['id']}.md")
        ids = [stage["id"] for stage in plan]
        if len(set(ids)) != len(ids):
            raise ValueError("stage ids must be unique")
        roles = [flow["files_from"], *flow["edit_handoffs"], *flow["pr_notes"]]
        if any(
            not isinstance(flow[k], list) or len(set(flow[k])) != len(flow[k]) for k in ("edit_handoffs", "pr_notes")
        ):
            raise ValueError("handoff and note selectors must be lists of distinct stages")
        if any(role not in ids for role in roles) or not flow["edit_handoffs"]:
            raise ValueError("files_from, edit_handoffs and pr_notes must name plan stages")
        for index, stage in enumerate(plan):
            prior = ids[:index]
            inputs = stage.get("inputs", prior)
            if not isinstance(inputs, list) or len(set(inputs)) != len(inputs) or any(i not in prior for i in inputs):
                raise ValueError("stage inputs must be distinct earlier stages")
            tools = stage.get("tools", ["list_files", "search", "read_file"])
            if not isinstance(tools, list) or not set(tools) <= {"list_files", "search", "read_file"}:
                raise ValueError("planning can only select read tools")
            for key, low, high in (("turns", 1, 30), ("timeout", 1, 600), ("retries", 0, 2)):
                if key in stage and (type(stage[key]) != int or not low <= stage[key] <= high):
                    raise ValueError(f"invalid {key} budget")
            name = stage["id"]
            expected = "work" if name == flow["files_from"] else "observations"
            if stage.get("output", expected) != expected:
                raise ValueError("output must match the configured role")
            if "when" in stage and (
                stage["when"] not in ("bug", "feature", "maintenance")
                or flow["files_from"] not in prior
                or name in roles
                or name in ("plan-review", "goal-driven-execution")
            ):
                raise ValueError("only optional stages after work selection may be conditional")
            if name == "plan-review" and (
                flow["files_from"] not in inputs
                or ("goal-driven-execution" in ids and "goal-driven-execution" not in inputs)
            ):
                raise ValueError("plan reviewer needs work and acceptance inputs")
    except (OSError, TypeError, KeyError, ValueError) as exc:
        raise ValueError(f"Invalid goose/flow.yml: {exc}") from None
    return flow


FLOW = load_flow()
PLAN_STAGES = tuple(stage["id"] for stage in FLOW["plan"])
STAGES = tuple((stage["id"], stage["label"]) for stage in FLOW["plan"]) + FIXED_STAGES
STATUS = {"active", "retrying", "succeeded", "failed", "skipped", "clarification", "stopped"}
SECRET = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:gh[pousr]_[A-Za-z0-9]{30,}"
    r"|github_pat_[A-Za-z0-9_]{30,}|AIza[A-Za-z0-9_-]{35}|AKIA[A-Z0-9]{16}|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,})"
)
PRIVATE = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
    r"(?i:https?://[^/\s:@]+:[^/\s@]+@|(?:authorization\s*:\s*bearer|api[_-]?key\s*[:=])\s*[^\s,]+)"
)


MAX_TASK = 12_000
MAX_ANSWER = 4_000


def log(label, message):
    print(f"Goose {label}: {message}", flush=True)


def safe_text(text, max_chars):
    return PRIVATE.sub("[redacted]", SECRET.sub("[redacted]", str(text)))[:max_chars]


def readable_path(path):
    """Read project text but exclude hidden paths, credential stores and unsafe names."""
    if not isinstance(path, str) or not path.isprintable() or "\\" in path or SECRET.search(path):
        return False
    parts = path.casefold().split("/")
    return all(
        part
        and not part.startswith((".", "secret", "credential", "id_rsa", "id_ed25519"))
        and not part.endswith((".key", ".pem", ".p12", ".pfx", ".jks", ".kdbx", ".env"))
        for part in parts
    )


def text_error(text, limit=MAX_TASK):
    """Return why task or clarification text cannot be sent, or None. Multi-line text is allowed."""
    if not isinstance(text, str) or not text.strip():
        return "The task text is empty."
    if len(text) > limit:
        return f"The task text exceeds {limit} characters."
    if any(not char.isprintable() and char not in "\n\t" for char in text):
        return "The task text contains control characters."
    if SECRET.search(text) or PRIVATE.search(text):
        return "The task text contains apparent credentials."
    return None


last_stage = ""
last_role = ""
account = None


def emit(stage, status, message, details=(), *, activity=None, retry=None):
    global last_stage
    if status != "skipped":
        last_stage = stage
    target = os.environ.get("GOOSE_EVENTS")
    if not target:
        return
    if stage not in dict(STAGES) or status not in STATUS:
        raise ValueError("Invalid dashboard event")
    entry = {
        "stage": stage,
        "status": status,
        "message": safe_text(message, 400),
        "details": [{"title": safe_text(title, 100), "text": safe_text(body, 18000)} for title, body in details[:4]],
        "time": int(time.time() * 1000),
    }
    if retry:
        entry["retry"] = retry
    if activity:
        entry["activity"] = activity
    with open(target, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=True) + "\n")


class TransientError(Exception):
    """An operation can retry within its own bounded budget."""

    def __init__(self, reason, delay=10):
        super().__init__(reason)
        self.delay = delay


class RepairableFormat(Exception):
    """The response can be regenerated without replaying rejected text."""


def bounded(stage, action, transient=1, *, deadline=None, agent=None):
    """A wait reserves no allowance. Count only retries entering the harness."""
    transient_used, format_used = 0, False
    correction, trigger = "", ""
    started = False

    def note(state, reason=""):
        number = (
            attempt + 1 if state in ("scheduled", "considered") or (state == "suppressed" and scheduling) else attempt
        )
        message = f"Retry {state} · attempt {number} · {trigger}"
        if reason:
            message += f" · {reason}"
        emit(stage, "retrying" if state == "scheduled" else "active", message, retry=dict(state=state, attempt=number))
        log("stage", safe_text(message, 400))

    def begin():
        nonlocal started
        note("admitted")
        started = True
        note("started")

    for attempt in range(1, transient + 3):
        started = False
        scheduling = False
        try:
            if deadline is not None and time.monotonic() >= deadline:
                if trigger:
                    note("suppressed", "stage deadline")
                raise TransientError("Stage deadline exceeded")
            emit(
                stage,
                "active",
                f"Attempt {attempt}",
                retry={"state": "started", "attempt": attempt} if trigger and agent is None else None,
            )
            if agent is not None and trigger:
                agent.retry_start = begin
            result = action(correction)
            if started:
                note("completed")
            return result
        except (TransientError, RepairableFormat) as error:
            if started:
                note("failed", safe_text(error, 150))
            if isinstance(error, TransientError):
                if transient_used >= transient or str(error) == "Stage deadline exceeded":
                    emit(stage, "failed", str(error))
                    raise
                transient_used += 1
                delay = error.delay * transient_used
            else:
                if format_used:
                    emit(stage, "failed", str(error))
                    raise
                correction = str(error)
                format_used = True
                delay = 0
            scheduling = True
            trigger = safe_text(error, 180)
            if agent is not None:
                note("considered")
            try:
                if deadline is not None and time.monotonic() + delay >= deadline:
                    raise TransientError("Retry would exceed the stage deadline")
                if agent is not None:
                    agent.check_budget(delay=delay)
            except Exception as blocked:
                note("suppressed", str(blocked))
                raise blocked from error
            note("scheduled", f"wait {delay}s" if delay else "schema correction")
            if delay:
                time.sleep(delay)
        except Exception as error:
            if trigger:
                note(
                    "failed" if started else "suppressed",
                    str(error) if getattr(error, "admission", False) else type(error).__name__,
                )
            raise
        finally:
            if agent is not None:
                agent.retry_start = None
