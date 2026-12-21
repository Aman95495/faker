"""Allowlisted provider accounting. One observation per Vertex response or other CLI session."""

import json
import math
import re
import uuid

from datetime import datetime, timezone

from goose.runner.progress import emit, log

TITLE = "Model usage"
FIELDS = ("tokens", "input", "output", "cached", "thinking", "units", "measured", "priced", "nano_usd")


def count(value):
    return type(value) is int and 0 <= value < 100_000_000


def vertex_counts(usage, model, day):
    if not isinstance(usage, dict):
        return {}
    prompt = usage.get("promptTokenCount")
    answer = usage.get("candidatesTokenCount", 0)
    cached = usage.get("cachedContentTokenCount", 0)
    thinking = usage.get("thoughtsTokenCount", 0)
    tools = usage.get("toolUsePromptTokenCount", 0)
    total = usage.get("totalTokenCount")
    if not all(map(count, (prompt, answer, cached, thinking, tools, total))) or cached > prompt or not total:
        return {}
    if total != prompt + answer + thinking + tools:
        return {"tokens": total}
    result = dict(tokens=total, input=prompt + tools, output=answer + thinking, cached=cached, thinking=thinking)
    # Standard global text list prices, USD per billion tokens expressed as nanodollars per token.
    if model == "gemini-3.8-flash":
        factor = 1 if day < "2027-01-01" else 2
        result["nano_usd"] = factor * ((prompt + tools - cached) * 750 + cached * 75 + (answer + thinking) * 3750)
    return result


def cli_counts(stdout, harness):
    try:
        data = json.loads(stdout)
        if harness == "claude-code":
            usage = data["usage"]
            cached = usage.get("cache_read_input_tokens", 0)
            inputs = [usage["input_tokens"], cached, usage.get("cache_creation_input_tokens", 0)]
            out = usage["output_tokens"]
            if not all(map(count, [*inputs, out])):
                return {}
            result = dict(tokens=sum(inputs) + out, input=sum(inputs), output=out, cached=cached)
            cost = data.get("total_cost_usd")
            if type(cost) in (int, float) and math.isfinite(cost) and 0 <= cost < 10000:
                result["nano_usd"] = round(cost * 1e9)
            return result
        meta = data["metadata"]
        total, inp, out = (meta[k] for k in ("total_tokens", "input_tokens", "output_tokens"))
        if all(map(count, (total, inp, out))) and total and total == inp + out:
            return dict(tokens=total, input=inp, output=out)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError):
        pass
    return {}


def record(display, stage, settings, usage):
    model = settings["model"]
    provider = settings["provider"]
    if provider == "vertex-express":
        usage = vertex_counts(usage, model, datetime.now(timezone.utc).date().isoformat())
    payload = dict(id=uuid.uuid4().hex, stage=stage, model=model, provider=provider, **usage)
    text = json.dumps(payload, separators=(",", ":"))
    emit(display, "active", TITLE, [(TITLE, text)])
    log("usage", text)


def accumulate(totals, entry):
    """Process once after artifact deduplication, before the rolling event window is trimmed."""
    try:
        data = json.loads(entry["details"][0]["text"])

        def label(key):
            value = data[key]
            return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,100}", value) else "unknown"

        model, provider, role = map(label, ("model", "provider", "stage"))
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        return
    usage = totals.setdefault("usage", dict(model=model, provider=provider, stages={}, roles={}))
    amount = data.get("nano_usd")
    valid = count(data.get("tokens")) and data["tokens"] > 0
    priced = valid and type(amount) is int and 0 <= amount < 10**13
    values = dict(units=1, measured=int(valid), priced=int(priced), nano_usd=amount if priced else 0)
    for key in ("tokens", "input", "output", "cached", "thinking"):
        values[key] = data[key] if valid and count(data.get(key)) else 0
    for group in (usage, usage["stages"].setdefault(entry["stage"], {}), usage["roles"].setdefault(role, {})):
        for key in FIELDS:
            group[key] = group.get(key, 0) + values[key]
