"""Shared, bounded event schema. Cloud progress is visible to repository readers."""

import json
import os
import re
import time

STAGES = (
    ("context", "Project context"),
    ("brainstorm", "Brainstorming"),
    ("think-before-coding", "Think before coding"),
    ("simplicity-first", "Simplicity first"),
    ("surgical-changes", "Surgical changes"),
    ("goal-driven-execution", "Goal-driven execution"),
    ("plan-review", "Plan review"),
    ("edit", "Implementation"),
    ("change-review", "Change review"),
    ("verification", "Verification"),
    ("repair-1", "Repair 1"),
    ("change-review-2", "Review after repair 1"),
    ("verification-2", "Verify repair 1"),
    ("repair-2", "Repair 2"),
    ("change-review-3", "Review after repair 2"),
    ("verification-3", "Verify repair 2"),
    ("publish", "Draft publication"),
)
STATUS = {"active", "retrying", "succeeded", "failed", "skipped", "clarification", "stopped"}
SECRET = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:gh[pousr]_[A-Za-z0-9]{30,}"
    r"|github_pat_[A-Za-z0-9_]{30,}|AIza[A-Za-z0-9_-]{35}|AKIA[A-Z0-9]{16})"
)
PRIVATE = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
    r"(?i:https?://[^/\s:@]+:[^/\s@]+@|(?:authorization\s*:\s*bearer|api[_-]?key\s*[:=])\s*[^\s,]+)"
)


MAX_TASK = 12_000
MAX_ANSWER = 4_000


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


def bounded(stage, action):
    """Permit one transient retry and one schema repair per stage invocation."""
    transient_used = format_used = False
    correction = ""
    for attempt in range(1, 4):
        emit(stage, "active", f"Attempt {attempt}")
        try:
            return action(correction)
        except TransientError as error:
            if transient_used:
                emit(stage, "failed", str(error))
                raise
            transient_used = True
            message = f"Attempt {attempt}: {error}. Waiting {error.delay}s before retry."
            emit(stage, "retrying", message)
            print(f"Goose stage: {stage}: {message}", flush=True)
            time.sleep(error.delay)
        except RepairableFormat as error:
            if format_used:
                emit(stage, "failed", str(error))
                raise
            format_used = True
            correction = str(error)
            message = f"Attempt {attempt}: {error} Trying one schema repair."
            emit(stage, "retrying", message)
            print(f"Goose stage: {stage}: {message}", flush=True)
