"""Small phase receipts. Never used to authorize a GitHub write."""

import io
import json
import os
import re
import zipfile

from pathlib import Path

from goose.runner import progress

SHA = r"[0-9a-f]{40}"
DIGEST = r"[0-9a-f]{64}"
NUMBER = r"[1-9][0-9]{0,19}"
ACTIONS = {"answer", "verify", "implement", "partial", "decline", "clarify"}
LIMIT = 32000
publish_deadline = None


def require(condition):
    if not condition:
        raise ValueError("Invalid Goose evidence")


def identity(repo, workflow, run, attempt, controller):
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo))
    require(re.fullmatch(r"\.github/workflows/[\w.-]+\.yml", workflow))
    require(re.fullmatch(NUMBER, str(run)) and type(attempt) is int and attempt > 0)
    require(re.fullmatch(SHA, controller))
    return dict(version=1, repo=repo, workflow=workflow, run=str(run), attempt=attempt, controller=controller)


def current():
    env = os.environ
    repo = env["GITHUB_REPOSITORY"]
    workflow = env["GITHUB_WORKFLOW_REF"].removeprefix(repo + "/").split("@")[0]
    return identity(repo, workflow, env["GITHUB_RUN_ID"], int(env["GITHUB_RUN_ATTEMPT"]), env["GITHUB_SHA"])


def read_artifact(fetch, repo, artifact, filename, limit=LIMIT):
    require(artifact["expired"] is False and 0 < artifact["size_in_bytes"] <= limit + 4096)
    require(re.fullmatch(NUMBER, str(artifact["id"])))
    raw = fetch(f"repos/{repo}/actions/artifacts/{artifact['id']}/zip")
    require(len(raw) <= limit + 4096)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(len(entries) == 1 and entries[0].filename == filename and 0 < entries[0].file_size <= limit)
        return archive.read(entries[0])


def describe(payload, pr):
    if not pr:
        return {key: {} for key in ("commit", "branch", "draft")}
    expected = {"commit": {}, "branch": {}} if payload["candidate"] else {}
    for item in payload["review"]["items"]:
        key = item["key"]
        expected[key] = dict(
            root=item["root"], kind=item["kind"], pending=key in payload["outstanding"], action=payload["actions"][key]
        )
    return expected


def work_record(base, mode, reason, verification="unknown", payload=None, digest="", checkpoint="", accounting=None):
    pr = os.getenv("GOOSE_PR", "")
    return dict(
        **({"accounting": accounting} if accounting else {}),
        identity=current(),
        phase="work",
        base=base,
        mode=mode,
        pr=pr,
        reason=reason,
        verification=verification,
        digest=digest,
        checkpoint=checkpoint,
        expected=describe(payload, pr) if payload else {},
        stage=progress.last_stage,
        role=progress.last_role,
    )


def delivery_record(work):
    return dict(
        identity=work["identity"],
        phase="publish",
        base=work["base"],
        digest=work["digest"],
        effects={k: {"state": "unattempted"} for k in work["expected"]},
        complete=False,
        observed_base="",
        error="",
    )


def validate_work(w, source):
    require(
        w.keys() - {"accounting"}
        == {
            "identity",
            "phase",
            "mode",
            "base",
            "pr",
            "reason",
            "verification",
            "digest",
            "checkpoint",
            "expected",
            "stage",
            "role",
        }
    )
    if "accounting" in w:
        a = w["accounting"]
        require(isinstance(a, dict))
        if "parent_run" in a or "parent_attempt" in a:
            require(all(type(a.get(k)) is int and 0 < a[k] < 10**20 for k in ("parent_run", "parent_attempt")))
        require(
            set(a) - {"parent_run", "parent_attempt"}
            == {
                "sessions",
                "units",
                "measured",
                "priced",
                "tokens",
                "estimated",
                "reported",
                "reports",
                "overshoot",
                "unknown",
            }
        )
        require(all(type(x) is int and 0 <= x < 10**18 for k, x in a.items() if not k.startswith("parent_")))
        require(
            max(a["measured"], a["priced"], a["unknown"]) <= a["units"]
            and a["reports"] <= a["priced"]
            and a["overshoot"] <= 1
        )
    require(type(w["identity"]["version"]) is int and type(w["identity"]["attempt"]) is int)
    require(w["identity"] == source and w["phase"] == "work" and re.fullmatch(SHA, w["base"]))
    require(w["mode"] in ("single", "swarm") and re.fullmatch(f"(?:{NUMBER})?", w["pr"]))
    for key in ("stage", "role"):
        require(re.fullmatch(r"[a-z0-9/-]{0,64}", w[key]))
    require(
        w["reason"]
        in (
            "ready",
            "empty",
            "clarification",
            "verification_failed",
            "incomplete",
            "refused",
            "interrupted",
            "failed",
            "no_change",
            "budget",
            "usage_unknown",
            "cancelled",
        )
    )
    require(w["verification"] in ("passed", "failed", "unknown", "not_required"))
    require(w["checkpoint"] in ("", "withheld", "save_failed") or re.fullmatch(DIGEST, w["checkpoint"]))
    items = w["expected"]
    require(isinstance(items, dict) and len(items) <= 14)
    if not items:
        require(w["digest"] == "" and w["reason"] != "ready")
        if w["reason"] == "empty":
            require(w["pr"] and w["verification"] == "not_required")
        return w
    require(re.fullmatch(DIGEST, w["digest"]) and not w["checkpoint"])
    if w["pr"]:
        require(w["reason"] in ("ready", "incomplete", "clarification"))
        keys = set(items) - {"commit", "branch"}
        require(1 <= len(keys) <= 12 and (("commit" in items) == ("branch" in items)))
        for key in keys:
            item = items[key]
            require(re.fullmatch(DIGEST, key) and item.keys() == {"pending", "kind", "root", "action"})
            require(type(item["pending"]) is bool and re.fullmatch(NUMBER, str(item["root"])))
            require(item["kind"] in ("discussion_r", "issuecomment", "pullrequestreview"))
            require(item["action"] in ACTIONS)
        if w["reason"] != "ready":
            require(any(items[k]["pending"] for k in keys))
        if "commit" in items:
            require(w["verification"] == "passed" and w["reason"] == "ready")
        if w["reason"] == "ready":
            require(not any(items[k]["pending"] or items[k]["action"] == "clarify" for k in keys))
            require(w["verification"] in ("passed", "not_required"))
            for k in keys:
                if items[k]["action"] in ("implement", "partial"):
                    require("commit" in items)
                if items[k]["action"] == "verify":
                    require(w["verification"] == "passed")
    else:
        require(set(items) == {"commit", "branch", "draft"})
        require((w["reason"], w["verification"]) in (("ready", "passed"), ("verification_failed", "failed")))
    for key in ("commit", "branch", "draft"):
        require(items.get(key, {}) == {})
    return w


def validate_delivery(d, work):
    require(d.keys() == {"identity", "phase", "base", "digest", "effects", "complete", "observed_base", "error"})
    require(d["error"] in ("", "remote state changed", "write unconfirmed", "validation or API failure"))
    require(not d["complete"] or not d["error"])
    require(d["phase"] == "publish" and type(d["complete"]) is bool and work["expected"])
    require(all(d[k] == work[k] for k in ("identity", "base", "digest")))
    require(re.fullmatch(f"(?:{SHA})?", d["observed_base"]))
    effects = d["effects"]
    require(effects.keys() == work["expected"].keys())
    for key, effect in effects.items():
        require(effect.keys() <= {"state", "id", "existing", "ref"})
        require(effect["state"] in ("confirmed", "blocked", "unknown", "unattempted"))
        require(type(effect.get("existing", False)) is bool)
        if "ref" in effect:
            require(key == "branch" and not progress.text_error(effect["ref"], 255))
        if effect["state"] == "confirmed" or "id" in effect:
            require(re.fullmatch(SHA if key in ("commit", "branch") else NUMBER, effect["id"]))
        if d["complete"]:
            require(effect["state"] == "confirmed")
    if d["complete"] and work["pr"]:
        require(d["observed_base"] == (effects["commit"]["id"] if "commit" in effects else work["base"]))
        comments = [e["id"] for k, e in effects.items() if k not in ("commit", "branch")]
        require(len(comments) == len(set(comments)))
    if d["complete"] and "commit" in effects:
        require(effects["commit"]["id"] == effects["branch"]["id"] and effects["branch"].get("ref"))
        if not work["pr"]:
            require(effects["branch"]["ref"] == "goose/run-" + work["identity"]["run"])
            require(d["observed_base"] == work["base"])
    return d


def resolve(
    status, conclusion, work=None, delivery=None, *, recovery=None, observation=None, retrying=False, skipped=False
):
    """Project validated evidence. A terminal job may still lack a delivery receipt."""
    terminal = status == "completed"
    recovery = recovery or dict(state="unknown", reason="No validated checkpoint")
    observation = observation or dict(coverage="unknown")
    reason = work["reason"] if work else "unknown"
    verification = work["verification"] if work else "unknown"
    expected = work["expected"] if work else {}
    effects = delivery["effects"] if delivery else {}
    landed = any(e["state"] == "confirmed" for e in effects.values())
    pending = any(e.get("pending") for e in expected.values())
    if not work:
        state = "unknown"
    elif not expected:
        state = "not expected"
    elif skipped and not delivery:
        state = "blocked"
    elif delivery and delivery["complete"]:
        state = "confirmed"
    elif landed:
        state = "partial"
    elif delivery and all(e["state"] in ("unattempted", "blocked") for e in effects.values()):
        state = "blocked"
    else:
        state = "unconfirmed"
    success = False
    action = "Inspect the Actions run and reconcile remote effects before retrying."
    if not terminal:
        title = "Retrying" if retrying else "Queued" if status == "queued" else "Running"
        action = "Waiting for publication." if expected else "Follow the GitHub job."
    elif state == "partial":
        title = "Partially delivered"
    elif conclusion == "cancelled":
        title = "Cancelled"
    elif reason == "clarification":
        title = "User input required"
    elif verification == "failed":
        title = "Verification failed"
    elif state == "blocked":
        title = "Delivery blocked"
    elif state == "unconfirmed" or (not work and conclusion == "success"):
        title = "Delivery unconfirmed"
    elif conclusion != "success":
        title = "Execution failed"
    elif reason == "empty":
        title, success, action = "No eligible feedback", True, "No action required."
    elif reason == "ready" and state == "confirmed" and not pending:
        title, success = "Delivery verified", True
        action = "Review the existing PR." if work["pr"] else "Draft awaits human review."
    else:
        title = "Incomplete"
    if terminal and not work:
        action = "Inspect the GitHub job and any remote effects. No validated work summary is available."
    if terminal and work and not expected and not success:
        action = {
            "budget": "Run admission limit reached. Check the allowance before authorizing a fresh task.",
            "usage_unknown": "Budget admission withheld because required usage is unavailable. Inspect provider records.",
            "refused": "Check the failed step and policy before starting a fresh task.",
            "no_change": "No change submitted. Check the task and existing behavior.",
            "clarification": "Check the question and recovery evidence before submitting new guidance.",
        }.get(reason, "Check the failed step and checkpoint status before starting fresh.")
    if terminal and work and expected and not success and not work["pr"]:
        action = f"Inspect goose/run-{work['identity']['run']} and the publish job before any new submission."
    if terminal and work and work["pr"] and not success:
        action = (
            action + " " if reason in ("budget", "usage_unknown") else ""
        ) + f"Inspect PR #{work['pr']} and receipts before starting a fresh review round."
    if work and (expected or work["pr"] or reason in ("refused", "usage_unknown", "budget", "no_change")):
        recovery = dict(
            state="unavailable",
            reason=(
                "Review rounds reload current GitHub state."
                if work["pr"]
                else "Publication requested. Check the remote objects." if expected else "No resumable stop."
            ),
        )
    if terminal and work and work["checkpoint"] == "save_failed":
        recovery = dict(state="unavailable", reason="Checkpoint save failed. Inspect the original stop.")
    if recovery["state"] == "available" and (
        not terminal or not work or expected or work["pr"] or delivery or not work["checkpoint"]
    ):
        recovery = dict(state="unavailable", reason="Inspect delivery before any new work.")
    if recovery["state"] == "available":
        action = recovery["command"]
    return dict(
        title=title,
        success=success,
        execution=conclusion if terminal else status,
        reason=reason,
        verification=verification,
        delivery=state,
        attempted=True if delivery else False if skipped or (work and not expected) else None,
        expected=expected,
        effects=effects,
        pending=pending,
        recovery=recovery,
        observation=observation,
        next=action,
        work=work,
        delivery_error=delivery["error"] if delivery else "",
        observed_base=delivery["observed_base"] if delivery else "",
    )


def lines(result):
    w = result["work"]
    yield f"Goose outcome: {result['title']} · execution {result['execution']} · {result['reason']}"
    if result["observation"].get("delayed"):
        yield "Observation delayed. Check Actions for the latest state."
    yield f"Verification {result['verification']} · delivery {result['delivery']}"
    if result["delivery_error"]:
        yield "Publisher: " + result["delivery_error"]
    if w:
        if a := w.get("accounting"):
            if "parent_run" in a:
                yield f"New allowance after run {a['parent_run']} attempt {a['parent_attempt']}. Earlier usage excluded. Unknown amounts remain unknown."
            tokens = str(a["tokens"]) if a["measured"] else "unknown"
            costs = []
            if a["priced"] > a["reports"]:
                costs.append(f"estimated USD {a['estimated']/1e9:.6f}")
            if a["reports"]:
                costs.append(f"CLI reported USD {a['reported']/1e9:.6f}")
            cost = " · ".join(costs) or "unpriced"
            yield f"Attempt usage · {a['sessions']} sessions · {tokens} known tokens · {a['unknown']} incomplete observations · {cost} · {a['priced']}/{a['units']} priced"
            if a["overshoot"]:
                yield "An admitted operation exceeded its allowance. Admission thresholds are not hard billing caps."
        url = "https://github.com/" + w["identity"]["repo"]
        yield f"Project base {w['base']} · last stage {w['stage'] or 'setup'} · role {w['role'] or 'controller'}"
        if result["observed_base"]:
            yield ("Observed PR head " if w["pr"] else "Observed base ") + result["observed_base"]
        for key, spec in result["expected"].items():
            effect = result["effects"].get(key, {"state": "unattempted" if result["attempted"] is False else "unknown"})
            label = key
            link = ""
            if spec:
                label = f"{spec['action']} on {spec['kind']} {spec['root']}" + (" (pending)" if spec["pending"] else "")
            if "id" in effect:
                oid = effect["id"]
                if key == "draft":
                    link = f"{url}/pull/{oid}"
                elif key == "commit":
                    link = f"{url}/commit/{oid}"
                elif key == "branch":
                    link = f"{effect.get('ref', '')} {oid}"
                else:
                    anchor = "discussion_r" if spec["kind"] == "discussion_r" else "issuecomment-"
                    link = f"{url}/pull/{w['pr']}#{anchor}{oid}"
            prior = " (existing)" if effect.get("existing") else ""
            yield f"{label}: {effect['state']}{prior} {link}".rstrip()
    yield "Recovery " + result["recovery"]["state"] + " · " + result["recovery"]["reason"]
    if result["pending"]:
        yield "Pending feedback remains unresolved."
    if result["recovery"].get("question"):
        yield "Question from " + result["recovery"]["origin"] + ": " + result["recovery"]["question"]
        yield "Put your answer in answer.md before running the command."
    yield result["next"]


def save(record, work, failed=False):
    phase = record["phase"]
    w = validate_work(work, current())
    d = validate_delivery(record, w) if phase == "publish" else None
    raw = json.dumps(record, sort_keys=True).encode()
    require(len(raw) <= LIMIT)
    path = Path(os.environ["RUNNER_TEMP"]) / f"goose-{phase}.json"
    path.write_bytes(raw)
    waiting = phase == "work" and w["expected"] and not failed
    result = resolve("in_progress" if waiting else "completed", "failure" if failed else "success", w, d)
    report = list(lines(result))
    print("\n".join(report), flush=True)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as stream:
            stream.write("\n".join("    " + line for line in report) + "\n")


def run_work(main):
    """Even a caught stop must produce a work record. Preserve the original exception."""
    progress.last_stage = progress.last_role = ""
    report = dict(base=os.environ["GOOSE_TESTED_BASE"], mode=os.environ.get("GOOSE_MODE") or "single", reason="failed")
    try:
        progress.account = {}
        try:
            main(report)
        finally:
            if progress.account and "sessions" in progress.account:
                report["accounting"] = progress.account
            progress.account = None
    except BaseException as error:
        if getattr(error, "admission", False):
            report["reason"] = "usage_unknown" if "unavailable" in str(error) else "budget"
        if report["reason"] == "failed":
            if isinstance(error, progress.TransientError):
                report["reason"] = "interrupted"
            elif isinstance(error, KeyboardInterrupt):
                report["reason"] = "cancelled"
        try:
            w = work_record(**report)
            save(w, w, failed=True)
        except Exception:
            print("Goose error: work summary unavailable.")
        raise
    w = work_record(**report)
    save(w, w)


def run_identity(repo, run, metadata):
    require(metadata["repository"]["full_name"].lower() == repo.lower() and str(metadata["id"]) == run)
    require(metadata["event"] == "workflow_dispatch")
    require(metadata["path"] == os.environ.get("GOOSE_EXPECTED_WORKFLOW", ".github/workflows/goose.yml"))
    return identity(repo, metadata["path"], run, metadata["run_attempt"], metadata["head_sha"])


def artifact_for(artifacts, source, phase):
    name = f"goose-{phase}-{source['attempt']}"
    matches = [a for a in artifacts if a["name"] == name]
    require(len(matches) <= 1)
    return matches[0] if matches else None


def phase_record(fetch, artifacts, source, phase, work=None):
    artifact = artifact_for(artifacts, source, phase)
    if not artifact:
        return None
    record = json.loads(read_artifact(fetch, source["repo"], artifact, f"goose-{phase}.json"))
    return validate_work(record, source) if phase == "work" else validate_delivery(record, work)
