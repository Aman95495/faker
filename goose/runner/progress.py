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
        if not isinstance(flow, dict) or flow.keys() != {"plan", "files_from", "edit_handoffs", "pr_notes"}:
            raise ValueError("expected keys plan, files_from, edit_handoffs and pr_notes")
        plan = flow["plan"]
        if not isinstance(plan, list) or not 1 <= len(plan) <= 12:
            raise ValueError("plan must list 1 to 12 stages")
        reserved = {stage for stage, _ in FIXED_STAGES} | {"repair"}
        for stage in plan:
            if not isinstance(stage, dict) or not {"id", "label"} <= stage.keys() <= {"id", "label", "group", "about"}:
                raise ValueError("each plan stage needs id and label, and may have group and about")
            if not isinstance(stage["id"], str) or not STAGE_ID.fullmatch(stage["id"]) or stage["id"] in reserved:
                raise ValueError(f"invalid or reserved stage id {stage['id']!r}")
            for key, limit in (("label", 40), ("group", 40), ("about", 200)):
                if key in stage and (not isinstance(stage[key], str) or not 0 < len(stage[key]) <= limit):
                    raise ValueError(f"{stage['id']}: {key} must be 1 to {limit} characters")
            if not (GOOSE / "prompts" / "singleAgent" / f"{stage['id']}.md").is_file():
                raise ValueError(f"missing prompt goose/prompts/singleAgent/{stage['id']}.md")
        ids = [stage["id"] for stage in plan]
        if len(set(ids)) != len(ids):
            raise ValueError("stage ids must be unique")
        roles = [flow["files_from"], *flow["edit_handoffs"], *flow["pr_notes"]]
        if any(role not in ids for role in roles) or not flow["edit_handoffs"]:
            raise ValueError("files_from, edit_handoffs and pr_notes must name plan stages")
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


def text_error(text, limit=MAX_TASK):
    """Return why task or clarification text cannot be sent, or None. Multi-line text is allowed."""
    if not isinstance(text, str) or not text.strip():
        return "The task text is empty."
    if len(text) > limit:
        return f"The task text exceeds {limit} characters."
    if any(not char.isprintable() and char not in "\n\t" for char in text):
        return "The task text contains control characters."
    if SECRET.search(text):
        return "The task text contains apparent credentials."
    return None


def emit(stage, status, message, details=()):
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
    with open(target, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=True) + "\n")


class TransientError(Exception):
    """An operation can retry within its own bounded budget."""

    def __init__(self, reason, delay=10):
        super().__init__(reason)
        self.delay = delay


class RepairableFormat(Exception):
    """The response can be regenerated without replaying rejected text."""


def bounded(stage, action, transient=1):
    """Permit `transient` retries (with growing waits) and one schema repair per stage invocation."""
    transient_used, format_used = 0, False
    correction = ""
    for attempt in range(1, transient + 3):
        emit(stage, "active", f"Attempt {attempt}")
        try:
            return action(correction)
        except TransientError as error:
            if transient_used >= transient:
                emit(stage, "failed", str(error))
                raise
            transient_used += 1
            delay = error.delay * transient_used
            message = f"Attempt {attempt}: {error}. Waiting {delay}s before retry."
            emit(stage, "retrying", message)
            print(f"Goose stage: {stage}: {message}", flush=True)
            time.sleep(delay)
        except RepairableFormat as error:
            if format_used:
                emit(stage, "failed", str(error))
                raise
            format_used = True
            correction = str(error)
            message = f"Attempt {attempt}: {error} Trying one schema repair."
            emit(stage, "retrying", message)
            print(f"Goose stage: {stage}: {message}", flush=True)
