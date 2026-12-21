"""Plan a review round against the PR head. The write token lives in another job."""

import hashlib
import json
import os
import tempfile

from pathlib import Path

from goose.runner import contracts
from goose.runner.agents import MalformedObservations, make_agent
from goose.runner.pipeline import Checks, candidate_diff, context, finish_handoff, handoff, implement, model_stage
from goose.runner.progress import PLAN_STAGES, bounded, emit, log, safe_text, text_error
from goose.runner.publish import BaseTree, Refusal, config, result_manifest


def review_round(tree, settings, info, guidance, ask, checks):
    if info["head"] != tree.sha:
        raise Refusal("Reviewed head differs from the checked out commit.")
    items = info["items"]
    if not items:
        emit("publish", "skipped", "No new authorized feedback")
        return None
    task = f"Address review feedback on PR #{info['number']} ({info['title']})."
    if guidance:
        task += "\nDeveloper guidance: " + guidance
    if len(items) > 12 or len(json.dumps(items)) > 18000 or text_error(task):
        raise Refusal("Review exceeds the supported round size or contains unsupported guidance.")
    evidence, _ = context(tree, task + " " + json.dumps(items), settings)
    for path, patch in info.get("diff", {}).items():
        evidence[path] = "PR diff excerpt before this review round:\n" + patch
    excerpts = {}
    for item in items:
        if item.get("path") in tree.entries and item["path"] in info.get("diff", {}):
            text = tree.text(item["path"])
            if text:
                lines = text.splitlines()
                start = max(0, (item["line"] or 1) - 12)
                excerpt = safe_text("\n".join(lines[start : start + 25]), 1800)
                excerpts[item["key"]] = f"Current file starting at line {start+1}:\n" + excerpt
    answers, changes, verify, outstanding = {}, [], [], []
    answered_paths = {}
    base = dict(
        task=task,
        evidence=evidence,
        handoffs={},
        edit_scope=settings["edit"],
        focused=settings["focused"],
        full=settings["full"],
    )

    def classify(reply):
        if not isinstance(reply, dict) or reply.get("status") in ("unsafe", "needs_clarification"):
            return handoff(reply, evidence)
        data = reply.copy()
        intents = data.pop("intents", None)
        verdict = handoff(data, evidence)
        choices = ("question", "verify", "change", "suggestion", "disagree")
        if (
            not isinstance(intents, list)
            or not 1 <= len(intents) <= 5
            or any(i not in choices for i in intents)
            or len(set(intents)) != len(intents)
            or ("change" in intents) != (verdict["status"] == "revise")
            or ("disagree" in intents and "change" in intents)
        ):
            raise MalformedObservations("Give distinct intents. Use revise exactly when change is present.")
        if verdict["status"] == "ok" and not verdict["paths"] and "verify" not in intents:
            raise MalformedObservations("Cite evidence for your answer or request clarification.")
        return dict(verdict, intents=intents)

    for item in items:
        packet = dict(base, feedback=item, current_excerpt=excerpts.get(item["key"], ""))
        decision = model_stage(PLAN_STAGES[0], "review/triage", packet, ask, classify)
        if decision["status"] == "unsafe":
            raise Refusal("Unsafe review request.")
        latest = item["messages"][-1]
        display = dict(
            kind=item.get("kind"),
            root=item.get("root"),
            path=item.get("path"),
            line=item.get("line"),
            author=latest.get("author"),
            body=safe_text(latest["body"], 600),
        )
        emit(PLAN_STAGES[0], "active", "Reviewed feedback", [("Feedback", json.dumps(display, ensure_ascii=False))])
        classification = dict(kind=item.get("kind"), root=item.get("root"), decision=decision["status"])
        emit(PLAN_STAGES[0], "active", "Feedback assessed", [("Triage", json.dumps(classification))])
        if decision["status"] == "revise":
            changes.append(dict(item, request_id=f"C{len(changes)+1}", assessment=decision["points"]))
        elif "verify" in decision.get("intents", []):
            verify.append(item)
        else:
            answered_paths[item["key"]] = decision["paths"]
            answers[item["key"]] = " ".join(decision["points"])
            if decision["status"] == "needs_clarification":
                outstanding.append(item["key"])

    def blocked(reason):
        for item in items:
            if item["key"] not in answers:
                outstanding.append(item["key"])
                answers[item["key"]] = reason
        return dict(
            review=info,
            answers=answers,
            candidate=None,
            outstanding=outstanding,
            tests_failing=outcome == "tests_failing",
        )

    candidate, outcome = None, "answers_only"
    if outstanding:
        return blocked("Waiting for clarification before changing the branch.")
    finish_handoff(PLAN_STAGES[0], dict(status="ok", points=[f"Assessed {len(items)} conversations."], paths=[]))
    diff = ""
    results = {}
    if changes:
        ids = [item["request_id"] for item in changes]
        packet = dict(
            base,
            requests=changes,
            request_excerpts={item["request_id"]: excerpts[item["key"]] for item in changes if item["key"] in excerpts},
        )
        plan = model_stage(
            "edit", "review/group", packet, ask, lambda r: contracts.planned(r, evidence, settings["edit"], tree, ids)
        )
        if plan["status"] == "unsafe":
            raise Refusal("Unsafe review plan.")
        if plan["status"] != "ok":
            return blocked(" ".join(plan["points"]))
        packet["handoffs"] = {"review-plan": plan}
        team = None
        if os.environ.get("GOOSE_MODE") == "swarm":
            from goose.runner.swarm import Team

            team = Team(checks, settings)
        state = {}
        candidate, outcome = implement(tree, settings, packet, ask, checks, state, team, review_round=True)
        if state.get("unsafe"):
            raise Refusal("Unsafe review change.")
        if state.get("question"):
            return blocked(safe_text(state["question"], 900))
        if outcome != "passed":
            return blocked("I could not publish a verified change in this round. Outcome: " + safe_text(outcome, 200))
        result_manifest(candidate, tree, settings)
        results = candidate["history"][-1]["checks"]
        diff = candidate_diff(tree, candidate["files"])
    elif verify:
        results, failures = bounded("verification", lambda _: checks({}, 1))
        emit(
            "verification",
            "failed" if failures else "succeeded",
            "Checked the current PR head",
            [("Check results", json.dumps(results))],
        )
        if failures:
            outcome = "tests_failing"
            return blocked("Checks failed on the current PR head: " + ", ".join(failures))
    # Only publish answers about a candidate if the entire batch can actually be committed.
    if candidate:
        for item in items:
            if set(answered_paths.get(item["key"], [])) & candidate["files"].keys():
                verify.append(item)
    tested_answers = {}
    for item in changes + verify:
        packet = dict(base, feedback=item, diff=diff, checks=results, current_excerpt=excerpts.get(item["key"], ""))
        if item in changes:
            packet["requested_work"] = [w for w in plan["work"] if item["request_id"] in w["requests"]]
        if candidate:
            packet["changed_paths"] = sorted(candidate["files"])
        stage = "review/answer" if item in changes else "review/verify"
        reply = model_stage(
            "publish", stage, packet, ask, lambda r: handoff(r, {*evidence, *(candidate or {}).get("files", {})})
        )
        if reply["status"] == "unsafe":
            raise Refusal("Unsafe review response.")
        if (
            reply["status"] != "ok"
            or not reply["paths"]
            or not {w["path"] for w in packet.get("requested_work", [])} <= set(reply["paths"])
        ):
            return blocked("The available evidence did not confirm every request. No change published.")
        tested_answers[item["key"]] = " ".join(reply["points"]) + " Evidence: " + ", ".join(reply["paths"])
    answers.update(tested_answers)
    return dict(review=info, answers=answers, candidate=candidate, tests_failing=False, outstanding=[])


def main():
    settings = config()
    temp = Path(os.environ["RUNNER_TEMP"])
    info = json.loads((temp / "goose-review.json").read_text())
    tree = BaseTree("project-base")
    with tempfile.TemporaryDirectory(dir=temp) as directory:
        checks = Checks(tree, settings, Path(directory))
        checks.setup_tree = BaseTree(".")
        try:
            result = review_round(
                tree,
                settings,
                info,
                os.environ.pop("GOOSE_TASK", ""),
                make_agent(Path(directory), settings["agent"]),
                checks,
            )
        finally:
            checks.close()
    if result is None:
        log("outcome", "No new feedback from repository writers.")
        return
    payload = json.dumps(result, sort_keys=True, ensure_ascii=False).encode()
    (temp / "goose-candidate.json").write_bytes(payload)
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        print("candidate_sha256=" + hashlib.sha256(payload).hexdigest(), file=stream)
        print("publish=true", file=stream)
        if result.get("tests_failing"):
            print("tests_failing=true", file=stream)


if __name__ == "__main__":
    main()
