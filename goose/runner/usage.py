"""Allowlisted provider accounting. One observation per Vertex response or other CLI session."""

import hashlib
import json
import math
import os
import re

from datetime import datetime, timezone

from goose.runner.progress import emit, log

TITLE = "Model usage"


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
    if not all(map(count, (prompt, answer, cached, thinking, tools, total))) or cached > prompt:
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
        return _cli_counts(json.loads(stdout), harness)
    except (TypeError, ValueError, RecursionError):
        return {}


def _cli_counts(data, harness):
    try:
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
        if all(map(count, (total, inp, out))) and total == inp + out:
            return dict(tokens=total, input=inp, output=out)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError):
        pass
    return {}


def cli_usage(stdout, harness):
    """Only retain numerical allowlisted CLI fields. Never persist transcripts."""
    try:
        data = json.loads(stdout)
        claude = harness == "claude-code"
        raw = data.get("usage" if claude else "metadata")
        if raw is None:
            raw = {}
        keys = ("input_tokens", "output_tokens") + (
            ("cache_creation_input_tokens", "cache_read_input_tokens") if claude else ("total_tokens",)
        )
        if not isinstance(raw, dict):
            return {"malformed": True}
        numeric = {k: raw[k] for k in keys if k in raw and count(raw[k])}
        values = _cli_counts(data, harness)
        if claude and "cache_read_input_tokens" not in numeric:
            values.pop("cached", None)
        if not values:
            for name, key in (
                ("input", "input_tokens"),
                ("output", "output_tokens"),
                ("tokens", "total_tokens"),
                ("cached", "cache_read_input_tokens"),
            ):
                if key in numeric:
                    values[name] = numeric[key]
            if len(numeric) != sum(k in raw for k in keys) or (
                not claude
                and len(numeric) == 3
                and numeric["total_tokens"] != numeric["input_tokens"] + numeric["output_tokens"]
            ):
                values["malformed"] = True
        if claude and "total_cost_usd" in data:
            price = data["total_cost_usd"]
            if type(price) in (int, float) and 0 <= price < 10000:
                values["nano_usd"] = round(price * 1e9)
            else:
                values["malformed_price"] = True
        return dict(values, raw=numeric)
    except (ValueError, AttributeError, TypeError, RecursionError, OverflowError):
        return {"malformed": True} if stdout else {}


def observation(stage, settings, usage, session, identifier):
    model, provider = settings["model"], settings["provider"]
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    vertex = provider == "vertex-express"
    malformed = usage is not None and not isinstance(usage, dict)
    usage = usage if isinstance(usage, dict) else {}
    allocated = True
    interrupted = usage.get("interrupted") is True
    if vertex:
        names = dict(
            promptTokenCount="input",
            candidatesTokenCount="output",
            cachedContentTokenCount="cached",
            thoughtsTokenCount="thinking",
            toolUsePromptTokenCount="tools",
            totalTokenCount="tokens",
        )
        raw = {k: usage[k] for k in names if k in usage and count(usage[k])}
        malformed |= any(k in usage and k not in raw for k in names)
        values = {names[k]: v for k, v in raw.items()}
        parsed = vertex_counts(raw, model, day)
        if "input" in values and "tokens" in values:
            malformed |= (
                values.get("cached", 0) > values["input"]
                or sum(values.get(k, 0) for k in ("input", "output", "thinking", "tools")) > values["tokens"]
            )
        if "input" in parsed:
            values.update(input=parsed["input"], output=parsed["output"])
            if "nano_usd" in parsed and not malformed and not interrupted:
                values["nano_usd"] = parsed["nano_usd"]
        elif "tokens" in values:
            allocated = False
    else:
        raw = {
            k: v
            for k, v in usage.get("raw", {}).items()
            if k
            in (
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
            )
            and count(v)
        }
        values = {
            k: v for k, v in usage.items() if k in ("tokens", "input", "output", "thinking", "cached") and count(v)
        }
        malformed |= bool(usage.get("malformed")) or any(
            k in usage and k not in values for k in ("tokens", "input", "output", "thinking", "cached")
        )
        if type(usage.get("nano_usd")) is int and 0 <= usage["nano_usd"] < 10**13:
            values["nano_usd"] = usage["nano_usd"]
    state = (
        "malformed"
        if malformed
        else (
            "full"
            if not interrupted and allocated and all(k in values for k in ("input", "output", "tokens"))
            else "partial" if raw or "tokens" in values else "unavailable"
        )
    )
    pricing = "unavailable"
    if usage.get("malformed_price"):
        pricing = "malformed"
    if "nano_usd" in values:
        pricing = "estimated" if vertex else "reported"
    return dict(
        id=identifier,
        session=session,
        stage=stage,
        model=model,
        provider=provider,
        run=os.getenv("GITHUB_RUN_ID", "local"),
        attempt=os.getenv("GITHUB_RUN_ATTEMPT", "1"),
        timestamp=now.isoformat(),
        level="request" if vertex else "session",
        metering=state,
        interrupted=interrupted,
        price=pricing,
        unit="nanoUSD",
        raw=raw,
        rate=(
            ("vertex-global-text-v1" if day < "2027-01-01" else "vertex-global-text-v2")
            if pricing == "estimated"
            else "cli" if pricing == "reported" else None
        ),
        **values,
    )


def record(display, payload):
    text = json.dumps(payload, separators=(",", ":"))
    log("usage", text)
    emit(display, "active", TITLE, [(TITLE, text)])


def accumulate(totals, entry):
    """Deduplicate stable observation identities before evicting any UI history."""
    try:
        data = json.loads(entry["details"][0]["text"])

        def label(key):
            value = data[key]
            return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,100}", value) else "unknown"

        model, provider, role = map(label, ("model", "provider", "stage"))
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        totals["incomplete"] = True
        return
    if data.get("run") and (
        str(totals.get("run", data["run"])) != data["run"]
        or str(totals.get("attempt", data.get("attempt"))) != data.get("attempt")
    ):
        totals["incomplete"] = True
        return
    if "metering" in data and (
        data["metering"] not in ("full", "partial", "unavailable", "malformed")
        or data.get("price") not in ("estimated", "reported", "unavailable", "malformed")
        or not isinstance(data.get("session"), str)
        or not data.get("id")
    ):
        totals["incomplete"] = True
        return
    if data.get("id"):
        key = label("id")
        seen = totals.setdefault("usage_ids", {})
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        if key in seen:
            if seen[key] != digest:
                totals["incomplete"] = True
            return
        seen[key] = digest
    usage = totals.setdefault("usage", dict(model=model, provider=provider, stages={}, roles={}, sessions={}))
    amount = data.get("nano_usd")
    state = data.get("metering", "legacy")
    valid = count(data.get("tokens")) and state != "malformed"
    priced = type(amount) is int and 0 <= amount < 10**13
    estimate = data.get("price", "estimated") == "estimated"
    if data.get("price") not in (None, "estimated", "reported"):
        priced = False
    values = dict(
        units=1,
        measured=int(valid),
        priced=int(priced),
        nano_usd=amount if priced else 0,
        estimated=int(priced and estimate),
        reported=int(priced and not estimate),
        estimated_nano=amount if priced and estimate else 0,
        reported_nano=amount if priced and not estimate else 0,
        partial=int(state == "partial"),
        malformed=int(state == "malformed"),
        unavailable=int(state == "unavailable"),
    )
    for key in ("tokens", "input", "output", "cached", "thinking", "tools"):
        known = count(data.get(key)) and state != "malformed"
        values[key] = data[key] if known else 0
        values[key + "_known"] = int(known)
    groups = [usage, usage["stages"].setdefault(entry["stage"], {}), usage["roles"].setdefault(role, {})]
    if "session" in data:
        groups.append(usage["sessions"].setdefault(label("session"), {}))
    for group in groups:
        for key, value in values.items():
            group[key] = group.get(key, 0) + value
