"""Plan a review round against the PR head. The write token lives in another job."""

import hashlib
import json
import os
import tempfile

from pathlib import Path

from goose.runner import contracts, outcome as reporting
from goose.runner.agents import MalformedObservations, make_agent
from goose.runner.pipeline import (
    Checks,
    candidate_diff,
    context,
    finish_handoff,
    handoff,
    implement,
    model_stage,
    validate_checks,
)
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
    evidence, _ = context(tree, task + " " + json.dumps(items), settings, on_demand=True)
    reader = checks.reader()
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
    decisions = {}
    base = dict(
        task=task,
        pull_request={k: info.get(k) for k in ("number", "title", "description", "base", "head", "target")},
        evidence=evidence,
        handoffs={},
        related_feedback=[
            {"key": i["key"], "path": i.get("path"), "latest": i["messages"][-1]["body"][:300]} for i in items
        ],
        edit_scope=settings["edit"],
        focused=settings["focused"],
        full=settings["full"],
    )

    def classify(reply):
        if not isinstance(reply, dict) or reply.get("status") in ("unsafe", "needs_clarification"):
            return handoff(reply, evidence)
        data = reply.copy()
        intents = data.pop("intents", None)
        action = data.pop("action", None)
        confidence = data.pop("confidence", "unknown")
        assessment = data.pop("assessment", "")
        if confidence not in ("low", "medium", "high", "unknown") or (assessment != "" and text_error(assessment, 500)):
            raise MalformedObservations("Give bounded assessment and low, medium or high confidence.")
        verdict = handoff(data, evidence)
        choices = ("question", "verify", "change", "suggestion", "disagree")
        if (
            not isinstance(intents, list)
            or not 1 <= len(intents) <= 5
            or any(i not in choices for i in intents)
            or len(set(intents)) != len(intents)
        ):
            raise MalformedObservations(
                "Give 1-5 distinct intents from question, verify, change, suggestion, disagree. "
                "Use change for a requested edit and verify for a check."
            )
        if action is not None and action not in ("answer", "verify", "implement", "partial", "decline", "clarify"):
            raise MalformedObservations("Choose action answer, verify, implement, partial, decline or clarify.")
        editing = "change" in intents if action is None else action in ("implement", "partial")
        if editing != (verdict["status"] == "revise"):
            raise MalformedObservations(
                "Set an explicit action. Use status revise for implement or partial and ok for non-edit actions."
            )
        if "suggestion" in intents and not assessment.strip():
            raise MalformedObservations(
                "A suggestion needs an assessment string comparing trade-offs, up to 500 characters."
            )
        if "verify" in intents and action in ("answer", "decline"):
            raise MalformedObservations(
                "A verification request cannot be answered or declined without checks. "
                "Use verify for checks alone, implement or partial for edits, or clarify for missing information."
            )
        if action is None:
            action = "implement" if verdict["status"] == "revise" else "verify" if "verify" in intents else "answer"
        if confidence == "low" or action == "clarify":
            return dict(
                status="needs_clarification",
                paths=verdict["paths"],
                intents=intents,
                confidence=confidence,
                action="clarify",
                assessment=assessment,
                rationale=verdict["points"],
                points=["Please clarify the expected behavior before I act on this feedback."],
            )
        if verdict["status"] == "ok" and not verdict["paths"] and action != "verify":
            raise MalformedObservations("Cite evidence for your answer or request clarification.")
        return dict(verdict, intents=intents, action=action, confidence=confidence, assessment=assessment)

    # Preserve eligible items even if a later triage invocation stops.
    for item in items:
        latest = item["messages"][-1]
        display = dict(
            key=item["key"],
            kind=item.get("kind"),
            root=item.get("root"),
            path=item.get("path"),
            line=item.get("line"),
            author=latest.get("author"),
            body=safe_text(latest["body"], 600),
        )
        emit(
            PLAN_STAGES[0],
            "active",
            "Feedback awaiting triage",
            [("Feedback", json.dumps(display, ensure_ascii=False))],
        )

    for item in items:
        packet = dict(base, feedback=item, current_excerpt=excerpts.get(item["key"], ""))
        decision = model_stage(PLAN_STAGES[0], "review/triage", packet, ask, classify, reader=reader)
        if decision["status"] == "unsafe":
            raise Refusal("Unsafe review request.")
        if decision["status"] == "needs_clarification":
            decision["action"] = "clarify"
        decisions[item["key"]] = decision
        classification = dict(
            kind=item.get("kind"),
            root=item.get("root"),
            key=item["key"],
            points=decision.get("rationale", decision.get("points", [])),
            decision=decision["status"],
            action=decision.get("action"),
            intents=decision.get("intents", []),
            confidence=decision.get("confidence", "unknown"),
            assessment=decision.get("assessment", ""),
            paths=decision.get("paths", []),
        )
        emit(PLAN_STAGES[0], "active", "Feedback assessed", [("Triage", json.dumps(classification))])
        if decision["status"] == "revise":
            changes.append(
                dict(
                    item,
                    request_id=f"C{len(changes)+1}",
                    assessment=decision["points"],
                    rationale=decision.get("assessment"),
                    action=decision["action"],
                )
            )
        elif decision.get("action") == "verify":
            verify.append(item)
        else:
            explanation = [*decision["points"]]
            if decision.get("assessment"):
                explanation.append(decision["assessment"])
            if decision["paths"]:
                explanation.append("Source: " + ", ".join(decision["paths"]))
            answers[item["key"]] = " ".join(explanation)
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
            actions={k: v["action"] for k, v in decisions.items()},
            needs_input=bool(state.get("question"))
            or any(v["status"] == "needs_clarification" for v in decisions.values()),
            outstanding=outstanding,
            tests_failing=outcome == "tests_failing",
        )

    state = {}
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
            "edit",
            "review/group",
            packet,
            ask,
            lambda r: contracts.planned(r, evidence, settings["edit"], tree, ids),
            reader=reader,
        )
        if plan["status"] == "unsafe":
            raise Refusal("Unsafe review plan.")
        if plan["status"] == "needs_clarification":
            state["question"] = " ".join(plan["points"])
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
        validate_checks(settings, results, failures)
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
            if item["key"] in answers:
                verify.append(item)
    if candidate:
        reader = checks.reader(candidate["files"])
    tested_answers = {}
    for item in changes + verify:
        packet = dict(
            base,
            feedback=item,
            assessment=decisions[item["key"]],
            diff=diff,
            checks=results,
            current_excerpt=excerpts.get(item["key"], ""),
        )
        if candidate:
            packet["current_excerpt"] = ""
            packet["evidence"] = evidence.copy()
            for path in candidate["files"]:
                packet["evidence"][path] = ""
        if item in changes:
            packet["requested_work"] = [w for w in plan["work"] if item["request_id"] in w["requests"]]
        if candidate:
            packet["changed_paths"] = sorted(candidate["files"])
        stage = "review/answer" if item in changes else "review/verify"
        reply = model_stage(
            "publish",
            stage,
            packet,
            ask,
            lambda r: handoff(r, {*packet["evidence"], *(candidate or {}).get("files", {})}),
            reader=reader,
        )
        if reply["status"] == "needs_clarification":
            state["question"] = " ".join(reply["points"])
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
    if any(text_error(answer, 1200) or safe_text(answer, 1200) != answer for answer in answers.values()):
        raise Refusal("Response is sensitive or too long for publication.")
    return dict(
        review=info,
        answers=answers,
        candidate=candidate,
        tests_failing=False,
        outstanding=[],
        actions={k: v["action"] for k, v in decisions.items()},
        checked=bool(results),
    )


def main(report):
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
        report.update(reason="empty", verification="not_required")
        return
    payload = json.dumps(result, sort_keys=True, ensure_ascii=False).encode()
    report.update(
        payload=result,
        digest=hashlib.sha256(payload).hexdigest(),
        reason="clarification" if result.get("needs_input") else "incomplete" if result["outstanding"] else "ready",
        verification=(
            "failed"
            if result["tests_failing"]
            else "passed" if result.get("checked") else "unknown" if result["outstanding"] else "not_required"
        ),
    )
    (temp / "goose-candidate.json").write_bytes(payload)
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        print("candidate_sha256=" + hashlib.sha256(payload).hexdigest(), file=stream)
        print("publish=true", file=stream)
        if result.get("tests_failing"):
            print("tests_failing=true", file=stream)


if __name__ == "__main__":
    reporting.run_work(main)
