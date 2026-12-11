import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import pipeline as p
from publish import BaseTree, config

assert os.environ.pop("DIAGNOSTIC_TASK") == "Run the fixed Goose edit diagnostic."
task = "Add a short README.rst example near Localization showing that Faker accepts en-US and normalizes it to en_US. Leave seeding docs unchanged."
tree, settings = BaseTree(Path("project-base")), config()
evidence, terms = p.context(tree, task, settings)
real = subprocess.run

def observed(cmd, **kwargs):
    cmd = list(cmd)
    cmd[cmd.index("--max-turns") + 1] = "5"
    result = real(cmd, **kwargs)
    state = Path(kwargs["env"]["XDG_STATE_HOME"])
    raw = result.stderr + b"\n" + result.stdout
    for path in (state / "goose/logs/cli").rglob("*.log*"):
        if path.is_file():
            raw += path.read_bytes()[-32768:]
    kinds = {
        "tool_configuration": rb"invalid tool|tool.*not found|unknown tool|tool registration|tool.*schema",
        "invalid_argument": rb"INVALID_ARGUMENT|status(?: code)?[ :=]+400|HTTP 400",
        "turn_limit": rb"max(?:imum)? (?:number of )?turns|turn.{0,12}limit|too many turns",
        "token_limit": rb"MAX_TOKENS|token limit|exceeded.*tokens",
        "filesystem_denial": rb"outside allowed directories|access denied|permission denied",
        "stream_error": rb"error.*stream|stream.*error|unexpected eof",
        "thought_signature": rb"thought.signature|thoughtSignature.*required",
    }
    tags = [key for key, regex in kinds.items() if re.search(regex, raw, re.I)]
    codes = sorted(set(int(code) for code in re.findall(rb"(?:HTTP|status(?: code)?)\D{0,10}(400|401|403|404|429|500|502|503|504)\b", raw, re.I)))
    status, assistant, requests, responses = "unavailable", 0, 0, 0
    try:
        transcript = json.loads(result.stdout)
        value = transcript.get("metadata", {}).get("status")
        status = value if value in ("completed", "error", "failed", "in_progress", "cancelled", "interrupted") else "other"
        for m in transcript.get("messages", []):
            assistant += m.get("role") == "assistant"
            for part in m.get("content", []):
                requests += part.get("type") == "toolRequest"
                responses += part.get("type") == "toolResponse"
    except (ValueError, TypeError, AttributeError):
        pass
    print("Goose outcome: " + json.dumps(dict(exit=result.returncode, transcript=status, stdout_bytes=len(result.stdout),
        stderr_bytes=len(result.stderr), assistant=assistant, tool_requests=requests, tool_responses=responses,
        codes=codes, tags=tags, provider=p.provider_error(result.stderr, state))), flush=True)
    return result

with tempfile.TemporaryDirectory() as temp:
    call = p.Goose(Path(temp))
    for light in (False,):
        scope = {"README.rst": evidence["README.rst"]} if light else evidence
        handoffs = {} if light else {key: {"status":"ok","points":["Update Localization only; preserve seeding."],"paths":["README.rst"]} for key in p.PLAN_STAGES}
        packet = dict(task=task, evidence=scope, edit_scope=settings["edit"], focused=settings["focused"],
            full=settings["full"], handoffs=handoffs, editable=p.editing_evidence(tree, settings, scope, ["README.rst"],{},terms),
            diff="", failed_checks={}, review=[])
        print(f"Goose check: shape={'light' if light else 'representative'} packet_bytes={len(json.dumps(packet,ensure_ascii=False).encode())}", flush=True)
        try:
            with patch("pipeline.subprocess.run", side_effect=observed):
                reply = call("edit", packet)
            status, changes = p.edit_result(reply, {}, tree, settings)
            print(f"Goose outcome: valid={bool(changes)} allowed_paths={len(changes)}", flush=True)
            if changes:
                break
        except p.TransientError:
            print("Goose outcome: classified_transient_stop", flush=True)
            break
        except (p.InvalidAnswer,p.Refusal):
            print("Goose outcome: no_validated_edit", flush=True)
