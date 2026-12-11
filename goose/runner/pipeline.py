"""Run bounded Goose calls and test data-validated edits in fresh containers."""

import ast
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import uuid
import warnings

from pathlib import Path

from goose.runner.agents import EDIT_CONTRACT, HANDOFF_CONTRACT, InvalidAnswer, MalformedObservations, make_agent
from goose.runner.progress import (
    FLOW,
    GOOSE,
    MAX_ANSWER,
    PLAN_STAGES,
    TransientError,
    bounded,
    emit,
    log,
    safe_text,
    text_error,
)
from goose.runner.publish import (
    MAX_FILES,
    MAX_NOTES,
    SECRET,
    BaseTree,
    Refusal,
    allowed_path,
    config,
    git,
    matches,
    result_manifest,
)

CHECKPOINT_VERSION = 1


def context(tree, task, settings):
    terms = sorted(set(re.findall(r"[a-zA-Z][a-zA-Z_0-9]{3,}", task.lower())), key=lambda t: ("_" not in t, -len(t), t))
    terms = [word for word in terms if word not in {"should", "using", "example", "change", "without", "existing"}][:7]
    scores = {}
    for term in terms:
        for pattern in settings["search"]:
            result = subprocess.run(
                ["git", "-C", str(tree.repo), "grep", "-zilF", "-e", term, tree.sha, "--", f":(glob){pattern}"],
                capture_output=True,
                check=False,
            )
            if result.returncode not in (0, 1):
                raise Refusal("Git could not search project context.")
            for match in result.stdout.split(b"\0")[:-1]:
                path = match.decode().split(":", 1)[1]
                scores[path] = scores.get(path, 0) + (8 if "_" in term else 1) + int(term in path.lower())
    paths = list(dict.fromkeys(settings["context"] + sorted(scores, key=lambda path: (-scores[path], path))[:9]))
    evidence = {}
    for path in paths[:16]:
        try:
            text = tree.text(path)
        except Refusal:
            continue
        if not text or SECRET.search(text):
            continue
        lines = text.splitlines()
        indexes = [i for i, line in enumerate(lines) if any(term in line.lower() for term in terms)]
        indexes.sort(key=lambda i: not any("_" in term and term in lines[i].lower() for term in terms))
        selected = set(range(min(10, len(lines))))
        for match in indexes[:5]:
            selected.update(range(max(0, match - 3), min(len(lines), match + 10)))
        evidence[path] = "\n".join(f"{i + 1}: {lines[i][:240]}" for i in sorted(selected))[:4500]
    if not evidence:
        raise Refusal("No usable tracked project context. Set context/search in project.yml.")
    return evidence, terms


def observations_error(points):
    if not isinstance(points, list):
        return "Stage points must be an array."
    if not 1 <= len(points) <= 4:
        return "Stage points must contain one to four items."
    for point in points:
        if not isinstance(point, str):
            return "Each stage point must be a string."
        if not point.strip():
            return "Stage points must not be empty."
        if not point.isprintable():
            return "Stage points must be single-line printable strings."
        if len(point) > 280:
            return "Each stage point must be at most 280 characters."
    return None


def handoff(result, evidence):
    if not isinstance(result, dict) or result.keys() != {"status", "points", "paths"}:
        raise InvalidAnswer("Invalid stage handoff keys.")
    if result["status"] not in ("ok", "needs_clarification", "revise", "unsafe"):
        raise InvalidAnswer("Invalid stage status.")
    points, paths = result["points"], result["paths"]
    if SECRET.search(json.dumps(result, ensure_ascii=False)):
        raise InvalidAnswer("Stage handoff contains apparent credentials.")
    if (
        not isinstance(paths, list)
        or len(paths) > 6
        or any(not isinstance(path, str) or path not in evidence for path in paths)
        or len(set(paths)) != len(paths)
    ):
        raise InvalidAnswer("Stage cited a path outside its packet.")
    if error := observations_error(points):
        if result["status"] == "ok":
            raise MalformedObservations(error)
        raise InvalidAnswer(error)
    return result


def edit_result(result, current, tree, settings):
    if not isinstance(result, dict) or result.keys() != {"status", "edits"} or not isinstance(result["edits"], list):
        raise Refusal("Invalid edit response envelope.")
    if SECRET.search(json.dumps(result, ensure_ascii=False)):
        raise Refusal("Edit response contains apparent credentials.")
    status = result["status"]
    if status in ("needs_clarification", "no_change") and not result["edits"]:
        return status, current
    if status != "ok":
        raise Refusal("Invalid edit status.")
    for edit in result["edits"]:
        if (
            not isinstance(edit, dict)
            or not allowed_path(edit.get("path"))
            or not matches(edit["path"], settings["edit"])
        ):
            raise Refusal("Goose proposed a protected or out-of-scope path.")
    if not 1 <= len(result["edits"]) <= MAX_FILES:
        raise MalformedObservations("An OK edit must include one to six replacements.")
    files = current.copy()
    for edit in result["edits"]:
        if edit.keys() != {"path", "old", "new"}:
            raise MalformedObservations("Each edit must provide path, old, and new fields.")
        path, old, new = edit["path"], edit["old"], edit["new"]
        if (
            any(value is not None and (not isinstance(value, str) or len(value) > 5000) for value in (old, new))
            or old == new
        ):
            raise MalformedObservations("Edit fields must describe a real replacement using bounded strings or null.")
        original = tree.text(path)
        text = files.get(path, original)
        if old is None and text is None:
            updated = new
        elif new is None and old == text:
            updated = None
        elif old and new is not None and text is not None and text.count(old) == 1:
            updated = text.replace(old, new, 1)
        elif isinstance(old, str) and text is not None:
            raise MalformedObservations(
                f"The old anchor for {path} occurs {text.count(old)} times in its current text; it must occur exactly"
                " once. Copy it character for character from editable, including indentation."
            )
        else:
            raise MalformedObservations(f"Use old=null only for a new file and new=null only to delete {path}.")
        if updated == original:
            files.pop(path, None)
        else:
            files[path] = updated
    if files:
        tree.validate(files, settings)
        syntax_check(files)
    return status, files


def syntax_check(files):
    """Parse changed Python files without running them, so a broken candidate never costs a review and test round."""
    for path, text in files.items():
        if text is None or not path.endswith(".py"):
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ast.parse(text, filename=path)
        except SyntaxError as error:
            raise MalformedObservations(
                f"{path} line {error.lineno}: {error.msg}. Fix the syntax or indentation of your new text."
            ) from None
        except (ValueError, RecursionError, MemoryError):
            raise MalformedObservations(f"{path} could not be parsed as Python.") from None


def candidate_diff(tree, files):
    chunks = []
    for path, text in sorted(files.items()):
        before = tree.text(path) or ""
        chunks.extend(
            difflib.unified_diff(
                before.splitlines(keepends=True), (text or "").splitlines(keepends=True), f"a/{path}", f"b/{path}"
            )
        )
    diff = "".join(chunks)
    if not diff.strip() or len(diff) > 18_000:
        raise Refusal("Candidate diff is empty or exceeds the review limit.")
    return diff


def changed_lines(before, after):
    """Line indexes in `after` that differ from `before`."""
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    return [j1 for tag, _, _, j1, _ in matcher.get_opcodes() if tag != "equal"]


def editing_evidence(tree, settings, evidence, chosen, files, terms):
    paths = list(dict.fromkeys([*files, *chosen, *evidence]))
    excerpts = {}
    for path in paths:
        if len(excerpts) >= 7 or not allowed_path(path) or not matches(path, settings["edit"]):
            continue
        text = files[path] if path in files else tree.text(path)
        if not text or SECRET.search(text):
            continue
        if len(text) <= 6500:
            excerpts[path] = [text]
        else:
            lines = text.splitlines(keepends=True)
            hits = [i for i, line in enumerate(lines) if any(term in line.lower() for term in terms)]
            hits.sort(key=lambda i: not any("_" in term and term in lines[i].lower() for term in terms))
            # A repair must see the candidate's changed lines to anchor on them, before any keyword match.
            base = tree.text(path) if path in files else None
            changed = changed_lines(base.splitlines(keepends=True), lines)[:3] if base else []
            starts = list(dict.fromkeys(changed + hits[:3] + [0]))[:5]
            excerpts[path] = ["".join(lines[max(0, i - 8) : i + 24])[:2500] for i in starts]
    return excerpts


def snapshot(tree, destination):
    if any(mode not in ("100644", "100755") for mode, _ in tree.entries.values()):
        raise Refusal("Test snapshots require a regular-file Git tree without symlinks or submodules.")
    # git archive attributes can omit or substitute bytes. Refuse them so checks cover the exact base.
    for path in tree.entries:
        if Path(path).name == ".gitattributes":
            oid = tree.entries[path][1]
            if re.search(rb"\bexport-(ignore|subst)\b", git(tree.repo, "cat-file", "blob", oid)):
                raise Refusal("The repository uses export attributes that can alter a Git test snapshot.")
    destination.mkdir()
    process = subprocess.Popen(["git", "-C", str(tree.repo), "archive", tree.sha], stdout=subprocess.PIPE)
    with process.stdout, tarfile.open(fileobj=process.stdout, mode="r|*") as archive:
        archive.extractall(destination, filter="data")
    if process.wait():
        raise Refusal("Git could not produce a clean test snapshot.")


def docker(*args, timeout=180):
    try:
        return subprocess.run(
            ["docker", *args], check=True, timeout=timeout, capture_output=True, text=True
        ).stdout.strip()
    except subprocess.TimeoutExpired:
        raise TransientError(f"Docker {args[0]} timed out") from None
    except subprocess.CalledProcessError as exc:
        if re.search(r"connection reset|TLS handshake timeout|temporary failure|\b50[0234]\b", exc.stderr or "", re.I):
            raise TransientError(f"Docker {args[0]} had a transport error") from None
        raise Refusal(f"Docker infrastructure or dependency setup failed ({args[0]}).") from exc


class Checks:
    def __init__(self, tree, settings, temp):
        self.tree = tree
        self.settings = settings
        self.temp = temp
        self.image = settings["image"]
        self.local_image = ""
        self.container = ""
        self.ready = False

    def prepare(self):
        if not self.settings["setup"]:
            docker("pull", self.image)
            self.ready = True
            return
        source = self.temp / f"setup-source-{uuid.uuid4().hex}"
        snapshot(self.tree, source)
        self.container = docker(
            "create",
            "--mount",
            f"type=bind,source={source},target=/repo,readonly",
            "--workdir",
            "/repo",
            "--entrypoint",
            "/bin/sh",
            self.image,
            "-c",
            "sleep 600",
        )
        docker("start", self.container)
        for index, command in enumerate(self.settings["setup"], 1):
            docker("exec", self.container, *command, timeout=300)
            log("check", f"dependency setup {index} passed")
        self.local_image = f"goose-checks:{uuid.uuid4().hex}"
        docker("commit", self.container, self.local_image)
        self.image = self.local_image
        self.ready = True

    def close(self):
        for args in (("rm", "-f", self.container), ("image", "rm", "-f", self.local_image)):
            if args[-1]:
                subprocess.run(["docker", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)

    def __call__(self, files, attempt):
        source = self.temp / f"attempt-{attempt}-{uuid.uuid4().hex}"
        snapshot(self.tree, source)
        for path, value in files.items():
            target = source / path
            if value is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(value.encode())
        results, diagnostics = {}, {}
        for kind in ("focused", "full"):
            for index, command in enumerate(self.settings[kind], 1):
                label = f"{kind} {index}"
                status, tail = self.check(source, command, label)
                results[label] = status
                if status == "failed":
                    diagnostics[label] = tail[-2200:]
        for path, value in files.items():
            target = source / path
            actual = target.read_bytes() if target.exists() else None
            if actual != (value.encode() if value is not None else None):
                raise Refusal("Candidate bytes changed during verification.")
        return results, diagnostics

    def check(self, source, command, label):
        name = f"goose-check-{uuid.uuid4().hex}"
        tail = bytearray()
        start = [
            "docker",
            "run",
            "--rm",
            "--name",
            name,
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=512m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "200",
            "--memory",
            "3g",
            "--cpus",
            "2",
            "--user",
            "65534:65534",
            "--mount",
            f"type=bind,source={source},target=/repo,readonly",
            "--workdir",
            "/repo",
            "--env",
            "HOME=/tmp",
            "--env",
            "PYTHONDONTWRITEBYTECODE=1",
            "--log-driver",
            "none",
            "--entrypoint",
            "/usr/bin/env",
            self.image,
            *command,
        ]
        # Only the read-only candidate snapshot enters the container. It receives zero Actions or model credentials.
        log("check", f"{label} started")
        with subprocess.Popen(start, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:

            def collect():
                while chunk := process.stdout.read(4096):
                    tail.extend(chunk)
                    del tail[:-18_000]

            reader = threading.Thread(target=collect)
            reader.start()
            try:
                status = process.wait(timeout=220)
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=20)
                process.kill()
                process.wait()
                raise TransientError(f"{label} timed out in its test container") from None
            finally:
                reader.join()
        if status in (125, 137, 143) or status < 0:
            raise TransientError(f"{label} was interrupted by its container (exit {status})")
        if status >= 126:
            raise Refusal(f"{label} could not run its configured command (exit {status}).")
        details = safe_text(tail.decode(errors="replace"), 18_000)
        details = "".join(char if char.isprintable() or char == "\n" else " " for char in details)
        for line in details.splitlines()[-18:]:
            print(f"  | {line[:400]}", flush=True)
        verdict = "failed" if status else "passed"
        log("check", f"{label} {verdict}")
        return verdict, details


def model_stage(display, stage, packet, ask, validate):
    instructions = (GOOSE / "prompts" / f"{stage}.md").read_text(encoding="utf-8")
    contract = EDIT_CONTRACT if stage in ("edit", "repair") else HANDOFF_CONTRACT
    request = packet["task"] + "".join(f"\n\nClarification: {text}" for text in packet.get("clarifications", []))
    details = [("Task and stage instructions", request + "\n\n" + instructions + "\n\n" + contract)]
    if stage == PLAN_STAGES[0]:
        excerpts = "\n\n".join(f"{path}\n{text}" for path, text in packet["evidence"].items())
        details.append(("Public repository excerpts", excerpts))
    else:
        details.append(("Context paths", "\n".join(packet["evidence"])))
        if packet["handoffs"]:
            details.append(("Validated handoffs sent as context", json.dumps(packet["handoffs"], indent=2)))
    if "editable" in packet or "diff" in packet:
        evidence = packet.get("editable", {})
        changes = [line for line in packet.get("diff", "").splitlines() if line.startswith(("--- ", "+++ ", "@@ "))]
        changed_paths = {line.removeprefix("+++ b/") for line in changes if line.startswith("+++ b/")}
        public = {
            path: ["Previously edited candidate excerpt omitted."] if path in changed_paths else excerpts
            for path, excerpts in evidence.items()
        }
        feedback = {
            "changed locations": changes,
            "test feedback": packet.get("failed_checks", {}),
            "review feedback": packet.get("review", []),
        }
        description = (
            json.dumps(feedback, indent=2) + "\n\nSelected editable evidence:\n" + json.dumps(public, indent=2)
        )
        details.append(("Edit evidence and feedback", description))
    emit(display, "active", "Preparing the model request", details)

    def invoke(correction):
        request = dict(packet, schema_repair=correction) if correction else packet
        return validate(ask(stage, request))

    try:
        return bounded(display, invoke)
    except (Refusal, InvalidAnswer, TransientError) as error:
        emit(display, "failed", str(error))
        raise


def finish_handoff(stage, result):
    status = {"ok": "succeeded", "needs_clarification": "clarification", "revise": "stopped", "unsafe": "stopped"}
    message = result["status"].replace("_", " ")
    if result["status"] == "needs_clarification":
        # The question is the point of this stop: surface it in the terminal and dashboard summary.
        message += ": " + " ".join(result["points"])
        for point in result["points"]:
            log("question", point)
    emit(
        stage,
        status[result["status"]],
        message,
        [("Validated model response", json.dumps(result, indent=2))] if result["status"] != "unsafe" else (),
    )


def restore(saved, evidence):
    """Return the still-valid planning prefix and earlier edit feedback from a checkpoint.

    Checkpoints never hold candidate files (they are public artifacts), so a resumed run edits from its own base.
    A handoff that no longer validates against this run's evidence ends the restored prefix.
    """
    handoffs = {}
    saved_handoffs = saved.get("handoffs")
    for stage in PLAN_STAGES:
        result = saved_handoffs.get(stage) if isinstance(saved_handoffs, dict) else None
        if not isinstance(result, dict) or result.get("status") != "ok":
            break
        try:
            handoffs[stage] = handoff(result, evidence)
        except InvalidAnswer:
            break
    if len(handoffs) < len(PLAN_STAGES):
        return handoffs, [], {}
    feedback, failures = saved.get("feedback"), saved.get("failures")
    if feedback != [] and (observations_error(feedback) or SECRET.search(json.dumps(feedback))):
        feedback = []
    if not (
        isinstance(failures, dict)
        and len(failures) <= 16
        and all(
            re.fullmatch(r"(?:focused|full) [1-8]", str(label))
            and isinstance(text, str)
            and len(text) <= 2200
            and not SECRET.search(text)
            for label, text in failures.items()
        )
    ):
        failures = {}
    return handoffs, feedback, failures


def pipeline(tree, settings, task, ask, checks, saved=None, state=None):
    """Plan, edit, review and verify. `saved` is a validated checkpoint; `state` collects the next checkpoint."""
    saved = saved or {}
    state = {} if state is None else state
    emit(PLAN_STAGES[0], "active", "Collecting public repository context")
    try:
        evidence, terms = context(tree, task, settings)
    except (OSError, Refusal) as error:
        emit(PLAN_STAGES[0], "failed", str(error))
        raise
    handoffs, feedback, failures = restore(saved, evidence)
    state.update(handoffs=handoffs, feedback=feedback, failures=failures)
    packet = {
        "task": task,
        "evidence": evidence,
        "edit_scope": settings["edit"],
        "focused": settings["focused"],
        "full": settings["full"],
        "handoffs": handoffs,
    }
    if saved.get("clarifications"):
        packet["clarifications"] = saved["clarifications"]
    for stage in PLAN_STAGES:
        if stage in handoffs:
            emit(
                stage,
                "succeeded",
                "Restored from the resumed run",
                [("Validated model response", json.dumps(handoffs[stage], indent=2))],
            )
            log("stage", f"{stage} restored")
            continue
        result = model_stage(stage, stage, packet, ask, lambda reply: handoff(reply, evidence))
        finish_handoff(stage, result)
        log("stage", f"{stage} {result['status']}")
        if result["status"] != "ok":
            state["unsafe"] = result["status"] == "unsafe"
            return None, f"plan {result['status']}"
        handoffs[stage] = result
    chosen = handoffs[FLOW["files_from"]]["paths"]
    history, files = [], {}
    for attempt in range(1, 4):
        log("attempt", f"{attempt} of 3")
        edit = "edit" if attempt == 1 else "repair"
        edit_step = edit if attempt == 1 else f"repair-{attempt - 1}"
        review_step = "change-review" if attempt == 1 else f"change-review-{attempt}"
        verify_step = "verification" if attempt == 1 else f"verification-{attempt}"
        editable = editing_evidence(tree, settings, evidence, chosen, files, terms)
        intended = {*chosen, *files} & editable.keys()
        if intended:
            editable = {path: excerpt for path, excerpt in editable.items() if path in intended}
        edit_packet = dict(
            packet,
            evidence={path: excerpt for path, excerpt in evidence.items() if path in chosen and path not in editable},
            handoffs={stage: handoffs[stage] for stage in FLOW["edit_handoffs"]},
            editable=editable,
            diff=candidate_diff(tree, files) if files else "",
            failed_checks=failures,
            review=feedback,
        )
        try:
            status, proposed = model_stage(
                edit_step, edit, edit_packet, ask, lambda reply: edit_result(reply, files, tree, settings)
            )
        except InvalidAnswer as exc:
            # Includes a format or syntax problem left after the stage's one correction: it spends this attempt.
            feedback = [str(exc)[:280]]
            state["feedback"] = feedback
            history.append({"attempt": attempt, "review": "invalid", "checks": {}})
            emit(review_step, "skipped", "No valid candidate to review")
            emit(verify_step, "skipped", "No valid candidate to verify")
            log("attempt", f"{attempt} invalid: {exc}")
            continue
        if status == "needs_clarification":
            emit(edit_step, "clarification", "The model asked for clarification")
            log("question", "The edit stage needs more detail. Resume with the missing decision or constraint.")
            return None, "edit needs clarification"
        if not proposed:
            emit(edit_step, "stopped", "No change proposed")
            return None, "no change"
        files = proposed
        response = {}
        for path, replacement in sorted(files.items()):
            original = tree.text(path)
            response[path] = {
                "operation": "delete" if replacement is None else "add" if original is None else "modify",
                "previous lines": len((original or "").splitlines()),
                "proposed lines": len((replacement or "").splitlines()),
            }
        emit(
            edit_step,
            "succeeded",
            "Candidate passed scope validation",
            [("Validated model edit summary", json.dumps(response, indent=2))],
        )
        diff = candidate_diff(tree, files)
        review = model_stage(
            review_step,
            "change-review",
            dict(packet, diff=diff),
            ask,
            lambda reply: handoff(reply, {*evidence, *files}),
        )
        finish_handoff(review_step, review)
        log("stage", f"change-review {review['status']}")
        if review["status"] in ("unsafe", "needs_clarification"):
            state["unsafe"] = review["status"] == "unsafe"
            return None, f"change review {review['status']}"
        feedback = review["points"]
        try:
            results, failures = bounded(verify_step, lambda _: checks(files, attempt))
        except (Refusal, OSError, TransientError) as error:
            emit(verify_step, "failed", str(error))
            raise
        state.update(feedback=feedback, failures=failures)
        verification = [("Check results", json.dumps(results, indent=2))]
        if failures:
            verification.append(("Redacted failed checks", json.dumps(failures, indent=2)))
        emit(
            verify_step,
            "failed" if failures else "succeeded",
            "Project checks failed" if failures else "Project checks passed",
            verification,
        )
        history.append({"attempt": attempt, "review": review["status"], "checks": results})
        if review["status"] == "ok" and (not failures or attempt == 3):
            outcome = "tests_failing" if failures else "passed"
            notes = [point for stage in FLOW["pr_notes"] for point in handoffs[stage]["points"]]
            result = {
                "base": tree.sha,
                "files": files,
                "history": history,
                "outcome": outcome,
                "task": task,
                "summary": (notes + review["points"])[:MAX_NOTES],
            }
            return result, outcome
    return None, "no reviewed candidate after three attempts"


def load_checkpoint(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.stat().st_size <= 1_000_000 else None
    except (OSError, ValueError):
        data = None
    clarifications = data.get("clarifications") if isinstance(data, dict) else None
    if (
        not isinstance(data, dict)
        or data.get("version") != CHECKPOINT_VERSION
        or text_error(data.get("task"))
        or not isinstance(clarifications, list)
        or any(text_error(text, MAX_ANSWER) for text in clarifications)
    ):
        raise Refusal("The resumed run has no valid Goose checkpoint.")
    return data


def save_checkpoint(path, task, clarifications, state, outcome):
    """Write what a later run may resume from. Only data already shown on the public dashboard is kept."""
    checkpoint = {
        "version": CHECKPOINT_VERSION,
        "task": task,
        "clarifications": clarifications,
        "handoffs": state.get("handoffs", {}),
        "feedback": state.get("feedback", []),
        "failures": state.get("failures", {}),
        "outcome": safe_text(outcome, 200),
    }
    Path(path).write_text(json.dumps(checkpoint, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def main():
    settings = config()
    if sys.argv[1:] == ["config"]:
        print("Goose project configuration is valid.")
        return
    if sys.argv[1:] == ["harness"]:
        print(settings["agent"]["harness"])
        return
    base, artifact, checkpoint = sys.argv[1:]
    task = os.environ.pop("GOOSE_TASK", "")
    reply = os.environ.pop("GOOSE_ANSWER", "")
    resume = os.environ.pop("GOOSE_RESUME", "")
    saved = {}
    if resume:
        saved = load_checkpoint(Path(resume))
        task = saved["task"]
        log("stage", f"resuming after: {safe_text(saved.get('outcome', 'an earlier stop'), 200)}")
    elif reply:
        raise Refusal("An answer can only be sent when resuming a run.")
    if error := text_error(task):
        raise Refusal(error)
    if reply and (error := text_error(reply, MAX_ANSWER)):
        raise Refusal(error.replace("task text", "answer"))
    clarifications = saved.get("clarifications", [])[-4:] + ([reply] if reply else [])
    saved["clarifications"] = clarifications
    tree = BaseTree(base)
    state, result, outcome = {}, None, "stopped by an error"
    try:
        with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"], prefix="goose-") as directory:
            temp = Path(directory)
            checks = Checks(tree, settings, temp)

            def run_checks(files, attempt):
                if not checks.ready:
                    if checks.container or checks.local_image:
                        checks.close()
                    checks.prepare()
                return checks(files, attempt)

            try:
                result, outcome = pipeline(
                    tree, settings, task, make_agent(temp, settings["agent"]), run_checks, saved, state
                )
            finally:
                checks.close()
    finally:
        # Unsafe stops are not resumable; passed runs need no resume.
        if outcome != "passed" and not state.get("unsafe"):
            save_checkpoint(checkpoint, task, clarifications, state, outcome)
    digest = ""
    if result is not None:
        result_manifest(result, tree, settings)
        payload = json.dumps(result, ensure_ascii=False, sort_keys=True).encode()
        Path(artifact).write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as outputs:
        print(f"candidate_sha256={digest}", file=outputs)
        print(f"publish={'true' if result else 'false'}", file=outputs)
        print(f"tests_failing={'true' if outcome == 'tests_failing' else 'false'}", file=outputs)
    if result is None:
        emit("publish", "skipped", outcome)
    log("outcome", outcome)


if __name__ == "__main__":
    try:
        main()
    except (InvalidAnswer, Refusal, TransientError, OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Goose error: {error}") from None
