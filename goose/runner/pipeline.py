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
import time
import uuid
import warnings

from pathlib import Path

from goose.runner import contracts, progress, outcome as reporting
from goose.runner.agents import (
    HANDOFF_CONTRACT,
    OUTPUT_LIMIT,
    SESSION_CONTRACT,
    Agent,
    InvalidAnswer,
    MalformedObservations,
    make_agent,
)
from goose.runner.progress import (
    FLOW,
    GOOSE,
    MAX_ANSWER,
    PLAN_STAGES,
    TransientError,
    bounded,
    emit,
    log,
    readable_path,
    safe_text,
    text_error,
)
from goose.runner.publish import (
    MAX_NOTES,
    SECRET,
    BaseTree,
    Refusal,
    candidate_id,
    check_names,
    config,
    git,
    matches,
    result_manifest,
)

CHECKPOINT_VERSION = 4


def policy_id():
    """Any control, prompt, model selection or configuration change invalidates prior decisions."""
    digest = hashlib.sha256(os.environ.get("GOOSE_PRIVATE_AGENT", "").encode())
    for pattern in ("*.yml", "prompts/*/*.md", "runner/*.py", "install/goose.yml"):
        for path in sorted(GOOSE.glob(pattern)):
            digest.update(str(path.relative_to(GOOSE)).encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def resume_input(saved, answer):
    answers = list(saved.get("clarifications", []))
    if answer:
        if len(answers) >= 5:
            raise Refusal("Five answers already recorded. Consolidate the constraints in a new task.")
        answers.append(answer)
    if saved and (answer or saved.get("version") == 2 or saved.get("policy") != policy_id()):
        log("stage", "Guidance or policy changed. Prior decisions require fresh investigation.")
        saved = {k: saved[k] for k in ("task", "mode", "base") if k in saved}
    return dict(saved, clarifications=answers)


def terminal(outcome):
    if "clarification" in outcome:
        return "requires_human_input"
    if outcome in ("tests_failing", "no reviewed candidate after three attempts"):
        return "needs_repair"
    if outcome == "passed":
        return "completed_with_limitations"
    if outcome in ("failed", "cancelled", "completed"):
        return outcome
    return "blocked"


def related_sources(tree, focused, ranked):
    """Prefer focused test counterparts and their direct sibling references within search hits."""
    stems = {re.sub(r"^test_|[._-](?:test|spec)$", "", Path(path).stem) for path in focused}
    targets = [path for path in ranked if path not in focused and Path(path).stem in stems][:3]
    referenced = set()
    for path in targets:
        try:
            text = tree.text(path)
        except Refusal:
            continue
        if text and not SECRET.search(text):
            names = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", text[:5000]))
            for other in ranked:
                if Path(other).parent == Path(path).parent and Path(other).stem in names and other not in targets:
                    referenced.add(other)
    return targets + [p for p in ranked if p in referenced][:3]


def context(tree, task, settings, *, on_demand=False):
    # Rank explicit API names, quoted symbols, acronyms and dotted identifiers above generic prose.
    tokens = re.findall(r"[A-Za-z][A-Za-z_0-9]{2,}", task)
    named = {token.lower() for token in tokens if "_" in token or any(c.isupper() for c in token[1:])}
    named.update(re.findall(r"[a-z][a-z_0-9]{2,}(?=[(=]|\.[a-z])", task.lower()))
    words = list(
        dict.fromkeys(
            t.lower()
            for t in tokens
            if t.lower()
            not in {
                "should",
                "using",
                "example",
                "change",
                "without",
                "existing",
                "the",
                "and",
                "with",
                "for",
                "fix",
                "from",
                "both",
                "new",
                "that",
                "this",
                "are",
                "add",
                "like",
                "have",
                "test",
                "tests",
            }
        )
    )
    terms = sorted(words, key=lambda word: word not in named)[:20]
    scores = {}
    for term in terms:
        hits = set()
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
                hits.add(path)
        for path in hits:
            weight = (3 if term in named else 1) / len(hits) ** 0.5
            scores[path] = (
                scores.get(path, 0) + weight + (4 if len(term) >= 4 and term in Path(path).stem.lower() else 0)
            )

    focused = [
        arg
        for cmd in settings.get("focused", [])
        for arg in cmd
        if arg in tree.entries and matches(arg, settings["search"])
    ]
    ranked = sorted(scores, key=lambda path: (-scores[path], path))
    paths = list(
        dict.fromkeys(settings["context"] + focused[:3] + related_sources(tree, focused[:3], ranked) + ranked[:13])
    )
    evidence = {}
    for path in paths[:16]:
        if not readable_path(path) or (settings.get("read") and not matches(path, settings["read"])):
            continue
        try:
            text = tree.text(path)
        except Refusal:
            continue
        if not text or SECRET.search(text):
            continue
        if on_demand and (path not in settings["context"] or Path(path).suffix.lower() not in (".md", ".rst", ".txt")):
            evidence[path] = ""
            continue
        lines = text.splitlines()
        indexes = [i for i, line in enumerate(lines) if any(term in line.lower() for term in terms)]
        indexes.sort(
            key=lambda i: (
                -int(
                    bool(re.search(r"\b(?:def|class|function|fn|func)\s+", lines[i]))
                    and any(term in lines[i].lower() for term in named)
                ),
                -sum(term in lines[i].lower() for term in named.intersection(terms)),
                -sum(term in lines[i].lower() for term in terms),
            )
        )
        selected = set(range(min(10, len(lines))))
        for match in indexes[:5]:
            selected.update(range(max(0, match - 3), min(len(lines), match + 10)))
        evidence[path] = "\n".join(f"{i + 1}: {lines[i][:240]}" for i in sorted(selected))[:4500]
    if not evidence and not on_demand:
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
    if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
        raise InvalidAnswer("Stage cited a path outside its packet (invalid citation type).")
    if any(path not in evidence for path in paths):
        raise InvalidAnswer("Stage cited a path outside its packet (unknown file).")
    if len(set(paths)) != len(paths):
        raise InvalidAnswer("Stage cited a path outside its packet (duplicate citation).")
    if len(paths) > 6:
        raise InvalidAnswer("Too many citations. Select at most six evidence files.")
    if error := observations_error(points):
        if result["status"] == "ok":
            raise MalformedObservations(error)
        raise InvalidAnswer(error)
    return result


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


def run_check(image, source, command, label, echo=True, contrast=False):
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
        image,
        *command,
    ]
    # Only the read-only candidate snapshot enters the container. It receives zero Actions or model credentials.
    if echo:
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
    for line in details.splitlines()[-18:] if echo else ():
        print(f"  | {line[:400]}", flush=True)
    if contrast and status not in (0, 1):
        return "inconclusive", details
    verdict = "failed" if status else "passed"
    if echo:
        log("check", f"{label} {verdict}")
    return verdict, details


class AgentWorkspace:
    """The writable checkout (base plus the current candidate) that agent sessions edit through runner/tools.py."""

    def __init__(self, tree, root, image):
        self.tree = tree
        self.root = root
        self.image = image
        self.state = root.with_name(root.name + "-state.json")
        snapshot(tree, root)

    def opened(self):
        return json.loads(self.state.read_text()).get("opened", []) if self.state.exists() else []

    def tool_server(self, stage, *, read_only=False):
        settings = {"root": str(self.root), "state": str(self.state), "stage": stage, "image": self.image}
        settings["actor"] = getattr(self, "owner", None) or progress.last_role or stage
        settings["events"] = os.environ.get("GOOSE_EVENTS", "")
        settings["read_only"] = read_only
        if read_only or hasattr(self, "tools"):
            settings["tools"] = getattr(self, "tools", ["list_files", "search", "read_file"])
        if hasattr(self, "write") and not hasattr(self, "owner"):
            settings["write"] = self.write
        if hasattr(self, "owner"):
            settings.update(owner=self.owner, read=self.read, write=self.write)
        return [sys.executable, "-B", str(GOOSE / "runner" / "tools.py"), json.dumps(settings)]

    def summary(self):
        saved = json.loads(self.state.read_text(encoding="utf-8")) if self.state.exists() else {}
        return {
            "changed_files": saved.get("changed", []),
            "created_files": saved.get("created", []),
            "recent_actions": saved.get("actions", [])[-15:],
        }

    def collect(self):
        """The candidate is whatever the session left in the files, plus the redacted tool actions it took."""
        saved = json.loads(self.state.read_text(encoding="utf-8")) if self.state.exists() else {}
        files = {}
        for path in saved.get("changed", []):
            text = (self.root / path).read_text(encoding="utf-8")
            if text != self.tree.text(path):
                files[path] = text
        return files, saved.get("actions", [])


FAILURE_CHARS = 2200


def failure_excerpt(output):
    """Keep the first available error and final summary within the checkpoint budget."""
    text = safe_text(output, 18_000)
    if len(text) <= FAILURE_CHARS:
        return text

    # Some runners print progress before the failure. Retain the preceding source line too.
    error = re.search(r"(?im)^(?:E {2,}|(?:error|failure|failed)[: ]|[^\n]{1,180}: error:)", text)
    marker = "\n[… output omitted …]\n"
    first_size = 1000
    last_size = FAILURE_CHARS - first_size - len(marker)
    start = max(0, error.start() - 250) if error else 0
    if start + first_size >= len(text) - last_size:
        return text[-FAILURE_CHARS:]
    return text[start : start + first_size] + marker + text[-last_size:]


class Checks:
    def __init__(self, tree, settings, temp):
        self.tree = tree
        self.settings = settings
        self.setup_tree = tree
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
        snapshot(self.setup_tree, source)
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
            "sleep 2700",
        )
        docker("start", self.container)
        for index, command in enumerate(self.settings["setup"], 1):
            docker("exec", self.container, *command, timeout=300)
            log("check", f"dependency setup {index} passed")
        self.local_image = f"goose-checks:{uuid.uuid4().hex}"
        docker("commit", self.container, self.local_image)
        self.image = self.local_image
        self.ready = True

    def ensure(self):
        if not self.ready:
            if self.container or self.local_image:
                self.close()
            self.prepare()

    def reader(self, files=None):
        # A candidate snapshot, never the writer's mutable checkout or its action history.
        space = AgentWorkspace(self.tree, self.temp / f"reader-{uuid.uuid4().hex}", "")
        for path, value in (files or {}).items():
            target = space.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if value is None:
                target.unlink()
            else:
                target.write_bytes(value.encode())
        return space

    def operator(self):
        """The autonomous manager gets project-scoped tools, never publication credentials."""
        return self.workspace()

    def workspace(self):
        self.ensure()
        return AgentWorkspace(self.tree, self.temp / f"workspace-{uuid.uuid4().hex}", self.image)

    def close(self):
        for args in (("rm", "-f", self.container), ("image", "rm", "-f", self.local_image)):
            if args[-1]:
                subprocess.run(["docker", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)

    def candidate_tree(self, files, attempt):
        self.ensure()
        source = self.temp / f"attempt-{attempt}-{uuid.uuid4().hex}"
        snapshot(self.tree, source)
        for path, value in files.items():
            target = source / path
            if value is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(value.encode())
        return source

    def contrast(self, files, tests):
        """Use identical changed tests against the pinned base and candidate, never model-supplied commands."""
        command = [*self.settings["targeted"], *sorted(tests)]
        statuses = []
        for label, changes in (("base", {p: files[p] for p in tests}), ("candidate", files)):
            source = self.candidate_tree(changes, label)
            verdict, _ = run_check(self.image, source, command, "changed tests on " + label, contrast=True)
            statuses.append(verdict)
        return tuple(statuses)

    def __call__(self, files, attempt):
        source = self.candidate_tree(files, attempt)
        results, diagnostics = {}, {}
        for kind in ("focused", "full"):
            for index, command in enumerate(self.settings[kind], 1):
                label = f"{kind} {index}"
                status, tail = self.check(source, command, label)
                results[label] = status
                if status == "failed":
                    diagnostics[label] = failure_excerpt(tail)
        if self.settings.get("controls"):
            from goose.runner.swarm import configuration, owner

            patterns = configuration()["test_paths"]
            production = {p: v for p, v in files.items() if owner(p, patterns) != "tester"}
            preserved = self.candidate_tree(production, "controls")
            for i, command in enumerate(self.settings["controls"], 1):
                label = f"controls {i}"
                status, tail = self.check(preserved, command, label)
                results[label] = status
                if status == "failed":
                    diagnostics[label] = failure_excerpt(tail)
        for path, value in files.items():
            target = source / path
            actual = target.read_bytes() if target.exists() else None
            if actual != (value.encode() if value is not None else None):
                raise Refusal("Candidate bytes changed during verification.")
        return results, diagnostics

    def check(self, source, command, label):
        return run_check(self.image, source, command, label)


def model_stage(display, stage, packet, ask, validate, workspace=None, *, reader=None):
    progress.last_role = stage
    limits = next((s for s in FLOW["plan"] if s["id"] == stage), {})
    limits = FLOW.get("execution", {}).get(stage, limits)
    if workspace and "tools" in limits:
        workspace.tools = limits["tools"]
    elif isinstance(workspace, AgentWorkspace) and hasattr(workspace, "tools"):
        del workspace.tools
    deadline = time.monotonic() + limits.get("timeout", 1100 if workspace else 480)
    if isinstance(ask, Agent):
        deadline = min(deadline, ask.run_deadline)
        ask.deadline = deadline
        ask.limits = limits
    if reader is not None and "tools" in limits:
        if not limits["tools"]:
            reader = None
        else:
            reader.tools = limits["tools"]
    instructions = contracts.prompt(stage).read_text(encoding="utf-8")
    contract = SESSION_CONTRACT if workspace and stage != "swarm/manager" else HANDOFF_CONTRACT
    request = packet["task"] + "".join(f"\n\nClarification: {text}" for text in packet.get("clarifications", []))
    guidance = instructions + "\n" + contracts.rule(stage, packet["handoffs"])
    contract += contracts.shape(stage, packet["handoffs"], packet.get("available", ()))
    if packet.get("unchanged_plan_paths"):
        contract += contracts.OMISSION_RULE
    if workspace and stage.startswith("swarm/"):
        contract = contract.replace(" and the focused checks pass", "")
    details = [
        ("Task", request),
        ("Stage instructions", guidance + "\n" + contract),
        ("Context paths", "\n".join(packet["evidence"])),
    ]
    if stage == PLAN_STAGES[0]:
        details.append(
            ("Repository excerpts", "\n\n".join(f"{path}\n{text}" for path, text in packet["evidence"].items() if text))
        )
    if packet.get("pending"):
        details.append(("Pending files", "\n".join(packet["pending"])))
    if packet["handoffs"] or "requests" in packet or "feedback" in packet:
        used = {key: packet[key] for key in ("handoffs", "requirements", "requests", "feedback") if packet.get(key)}
        emit(display, "active", "Reading prior decisions", [("Stage context", json.dumps(used, ensure_ascii=False))])
    if "diff" in packet:
        feedback = {
            "changed locations": [
                line for line in packet["diff"].splitlines() if line.startswith(("--- ", "+++ ", "@@ "))
            ],
            "test feedback": packet.get("failed_checks", {}),
            "review feedback": packet.get("review", []),
        }
        emit(
            display,
            "active",
            "Inspecting prior changes",
            [("Earlier candidate feedback", json.dumps(feedback, indent=2))],
        )
    emit(display, "active", "Starting the agent session" if workspace else "Preparing the model request", details)

    def invoke(correction):
        if isinstance(ask, Agent):
            ask.display = display
        paths = dict.fromkeys([*packet["evidence"], *packet.get("changed_paths", [])])
        refs = {f"@{i}": p for i, p in enumerate(paths, 1)}
        request = dict(packet, citation_paths=refs)
        if correction:
            request["schema_repair"] = correction
        if workspace:
            # A retried or repair session starts fresh: tell it what earlier sessions left in the files.
            request = dict(request, workspace_state=workspace.summary())
            request["revision"] = str(getattr(getattr(workspace, "tree", None), "sha", ""))
            result = ask(stage, request, workspace=workspace.tool_server(display))
            if stage == "swarm/manager":
                for path in workspace.opened():
                    packet["evidence"].setdefault(path, "")
        elif reader is not None:
            request["revision"] = str(reader.tree.sha)
            result = ask(stage, request, workspace=reader.tool_server(display, read_only=True))
            if isinstance(reader, AgentWorkspace):
                for path in reader.opened():
                    if readable_path(path):
                        packet["evidence"].setdefault(path, "")
        else:
            result = ask(stage, request)
        if time.monotonic() >= deadline:
            raise TransientError("Stage response arrived after deadline.")
        return validate(contracts.resolve_refs(result, refs))

    try:
        # The free tier often answers 503 or 429 for a minute or two; model calls get two waits.
        result = bounded(
            display,
            invoke,
            transient=limits.get("retries", 2),
            deadline=deadline,
            agent=ask if isinstance(ask, Agent) else None,
        )
        if stage.startswith("swarm/"):
            state = "interrupted" if result.get("error") else result.get("status", "unknown")
            emit(display, "active", f"{stage} returned {state} · awaiting independent checks")
        return result
    except (Refusal, InvalidAnswer, TransientError) as error:
        emit(display, "failed", f"{stage}: {error}")
        raise


def session_result(result):
    """An agent session's final message. The files it left are the candidate, so only the status matters here."""
    if isinstance(result, dict) and (
        result.get("status") == "unsafe" or SECRET.search(json.dumps(result, ensure_ascii=False))
    ):
        raise Refusal("Unsafe editing session response.")
    if not isinstance(result, dict) or result.get("status") not in ("ok", "needs_clarification", "no_change"):
        raise InvalidAnswer("The session must finish with status ok, needs_clarification or no_change.")
    points = result.get("points")
    reply = {"status": result["status"], "points": points if points and not observations_error(points) else []}
    if isinstance(result.get("error"), str):
        reply["error"] = (
            OUTPUT_LIMIT if result["error"] == OUTPUT_LIMIT else "The session ended without a valid summary."
        )
    return reply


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


def planning_reply(stage, result, handoffs, evidence, edit, tree):
    data = contracts.planned(result, evidence, edit, tree) if stage == FLOW["files_from"] else handoff(result, evidence)
    return contracts.validate(stage, data, handoffs, evidence, edit)


def restore(saved, evidence, edit, tree=None, settings=None):
    """Return the still-valid planning prefix and earlier edit feedback from a checkpoint.

    Checkpoints never hold candidate files (artifacts are visible to repository readers), so a resumed run edits from its own base.
    A handoff that no longer validates against this run's evidence ends the restored prefix.
    """
    handoffs = {}
    saved_handoffs = saved.get("handoffs")
    for stage in PLAN_STAGES:
        spec = next((s for s in FLOW["plan"] if s["id"] == stage), {})
        if spec.get("when") and handoffs.get(FLOW["files_from"], {}).get("kind") != spec["when"]:
            continue
        result = saved_handoffs.get(stage) if isinstance(saved_handoffs, dict) else None
        if not isinstance(result, dict) or result.get("status") != "ok":
            break
        # Older checkpoints could retain numbers from evidence in a different order.
        if re.search(r"(?<![\w@])@\d+\b", json.dumps(result, ensure_ascii=False)):
            break
        try:
            handoffs[stage] = planning_reply(stage, result, handoffs, evidence, edit, tree)
        except InvalidAnswer:
            break
    else:
        return restored_feedback(saved, handoffs, settings)
    return handoffs, [], {}


def restored_feedback(saved, handoffs, settings=None):
    names = check_names(config() if settings is None else settings)
    feedback, failures = saved.get("feedback"), saved.get("failures")
    if feedback != [] and (observations_error(feedback) or SECRET.search(json.dumps(feedback))):
        log("stage", "Rejected invalid checkpoint feedback.")
        feedback = []
    if not (
        isinstance(failures, dict)
        and len(failures) <= len(names)
        and all(
            label in names
            and isinstance(text, str)
            and len(text) <= FAILURE_CHARS
            and safe_text(text, FAILURE_CHARS) == text
            for label, text in failures.items()
        )
    ):
        if failures:
            log("stage", "Rejected unsafe or unconfigured checkpoint diagnostics.")
        failures = {}
    return handoffs, feedback, failures


def pipeline(tree, settings, task, ask, checks, saved=None, state=None):
    """Plan, edit, review and verify. `saved` is a validated checkpoint; `state` collects the next checkpoint."""
    saved = saved or {}
    state = {} if state is None else state
    emit(PLAN_STAGES[0], "active", "Collecting repository context")
    try:
        clarifications = saved.get("clarifications", [])
        query = "\n".join([task, *clarifications])
        single = state.get("mode") != "swarm"
        evidence, terms = context(tree, query, settings, on_demand=True)
    except (OSError, Refusal) as error:
        emit(PLAN_STAGES[0], "failed", str(error))
        raise
    evidence.update(state.get("review_evidence", {}))
    if tree is not None:
        state["base"] = tree.sha
        if saved.get("base") != tree.sha and (saved.get("handoffs") or saved.get("attempts") or saved.get("messages")):
            log("stage", "Checkpoint base changed or is unknown. Rebuilding the plan.")
            saved = {"clarifications": saved.get("clarifications", [])}
    if saved.get("outcome") in ("edit needs clarification", "change review needs_clarification"):
        log("stage", "Implementation exposed an unresolved decision. Rebuilding the plan.")
        saved = {"clarifications": clarifications}
    if single and tree is not None and saved.get("base") == tree.sha:
        for record in saved.get("handoffs", {}).values() if isinstance(saved.get("handoffs"), dict) else ():
            if not isinstance(record, dict):
                continue
            paths = record.get("paths", [])
            work = record.get("work", [])
            for path in (paths[:6] if isinstance(paths, list) else []) + (
                [x.get("path") for x in work[:6] if isinstance(x, dict)] if isinstance(work, list) else []
            ):
                if (
                    readable_path(path)
                    and path in tree.entries
                    and (not settings.get("read") or matches(path, settings["read"]))
                ):
                    try:
                        value = tree.text(path)
                    except Refusal:
                        continue
                    if value is not None and not SECRET.search(value):
                        evidence.setdefault(path, "")
    handoffs, feedback, failures = restore(saved, evidence, settings["edit"], tree, settings)
    state.update(handoffs=handoffs, feedback=feedback, failures=failures)
    team = None
    if state.get("mode") == "swarm":
        from goose.runner.swarm import Team

        team = Team(checks, settings)
        state["messages"] = team.messages
    packet = {
        "task": task,
        "evidence": evidence,
        "edit_scope": settings["edit"],
        "focused": settings["focused"],
        "full": settings["full"],
        "handoffs": handoffs,
    }
    if saved.get("messages") and not single:
        packet["previous_investigations_untrusted"] = saved["messages"]
    if saved.get("base") == state.get("base") and saved.get("attempts"):
        packet["previous_attempts_on_discarded_files"] = saved["attempts"]
    if saved.get("clarifications"):
        packet["clarifications"] = saved["clarifications"]
    if team:
        handoffs.clear()
        decision = team.plan(packet, ask)
        finish_handoff(PLAN_STAGES[0], decision)
        if decision["status"] != "ok":
            if decision["status"] == "needs_clarification":
                state.update(question=" ".join(decision["points"]), origin=progress.last_role or "swarm/manager")
            state["unsafe"] = decision["status"] == "unsafe"
            return None, "manager " + decision["status"]
        return implement(tree, settings, packet, ask, checks, state, team)
    reader = checks.reader()
    for stage in PLAN_STAGES:
        spec = next((s for s in FLOW["plan"] if s["id"] == stage), {})
        if spec.get("when") and handoffs[FLOW["files_from"]]["kind"] != spec["when"]:
            emit(stage, "skipped", "Condition did not match task kind")
            continue
        if stage in handoffs:
            emit(
                stage,
                "succeeded",
                "Restored from the resumed run",
                [("Validated model response", json.dumps(handoffs[stage], indent=2))],
            )
            log("stage", f"{stage} restored")
            continue
        selected = {k: handoffs[k] for k in spec.get("inputs", handoffs) if k in handoffs}
        request = dict(packet, handoffs=selected, requirements=contracts.criteria(selected))
        reader.tools = spec.get("tools", ["list_files", "search", "read_file"])
        result = model_stage(
            stage,
            stage,
            request,
            ask,
            lambda reply: planning_reply(stage, reply, handoffs, evidence, settings["edit"], tree),
            reader=reader,
        )
        finish_handoff(stage, result)
        log("stage", f"{stage} {result['status']}")
        if result["status"] != "ok":
            if result["status"] == "needs_clarification":
                state["question"] = " ".join(result["points"])
            state["unsafe"] = result["status"] == "unsafe"
            return None, f"plan {result['status']}"
        handoffs[stage] = result
    packet["requirements"] = contracts.criteria(handoffs)
    return implement(tree, settings, packet, ask, checks, state, team)


def validate_checks(settings, results, failures):
    if (
        not isinstance(results, dict)
        or not isinstance(failures, dict)
        or not results
        or set(results) != check_names(settings)
        or any(value not in ("passed", "failed") for value in results.values())
        or {k for k, v in results.items() if v == "failed"} != set(failures)
    ):
        raise Refusal("Incomplete or inconsistent verification results.")


def contrast_paths(files, missing, kind, settings, review_round):
    """Only new behavior tasks with real test and non-test edits qualify for a smaller patch."""
    if not missing or review_round or kind not in ("bug", "feature") or not settings.get("targeted"):
        return []
    from goose.runner.swarm import configuration, owner

    patterns = configuration()["test_paths"]
    tests = [p for p in files if owner(p, patterns) == "tester"]
    if (
        any(p.startswith(("-", "@")) or not files[p] for p in tests)
        or not any(files[p] for p in files if p not in tests)
        or any(owner(p, patterns) == "tester" for p in missing)
    ):
        return []
    return tests


def single_review_packet(packet, missing):
    """Keep acceptance IDs, without priming the reviewer with an earlier verdict."""
    requirements = "goal-driven-execution"
    result = dict(
        packet, handoffs={requirements: packet["handoffs"][requirements]} if requirements in packet["handoffs"] else {}
    )
    result["work"] = [item for item in packet["work"] if item["path"] in missing]
    return result


def implement(tree, settings, packet, ask, checks, state, team=None, review_round=False):
    """Shared safety and test gates after a strategy has accepted a plan."""
    handoffs, evidence, task = packet["handoffs"], packet["evidence"], packet["task"]
    feedback, failures = state.get("feedback", []), state.get("failures", {})
    dedicated = review_round or team is not None
    plan = handoffs["review-plan" if review_round else "plan" if team else FLOW["files_from"]]
    work = {item["path"]: item for item in plan["work"]}
    chosen = list(evidence) if dedicated else set(plan["paths"]) | set(work)
    packet = dict(packet, kind=plan["kind"], work=plan["work"])
    emit(
        "edit",
        "active",
        "Approved work",
        [
            (
                "Planned changes",
                "\n".join(f"{path} — {item['action']} · Check: {item['check']}" for path, item in work.items()),
            )
        ],
    )
    prefix = "review/" if review_round else ""

    history, files, workspace = [], {}, None
    rejected = []
    for attempt in range(1, 4):
        log("attempt", f"{attempt} of 3")
        edit = "edit" if attempt == 1 else "repair"
        edit_step = edit if attempt == 1 else f"repair-{attempt - 1}"
        emit(edit_step, "active", f"Candidate attempt {attempt} of 3")
        review_step = "change-review" if attempt == 1 else f"change-review-{attempt}"
        verify_step = "verification" if attempt == 1 else f"verification-{attempt}"
        # One workspace for the whole run: each repair session continues from the files the last one left.
        workspace = workspace or team or checks.workspace()
        if not team:
            workspace.write = list(work)
        session_packet = dict(
            packet,
            pending=[path for path in work if path not in files],
            evidence={path: excerpt for path, excerpt in evidence.items() if path in chosen},
            handoffs=handoffs if dedicated else {stage: handoffs[stage] for stage in FLOW["edit_handoffs"]},
            diff=candidate_diff(tree, files) if files else "",
            failed_checks=failures,
            review=feedback,
        )
        try:
            if team:
                reply = team.execute(edit_step, session_packet, ask, attempt)
                if reply["status"] in ("revise", "unsafe"):
                    state["unsafe"] = reply["status"] == "unsafe"
                    finish_handoff(edit_step, reply)
                    return None, "coordinator " + reply["status"]
            else:
                reply = model_stage(edit_step, prefix + edit, session_packet, ask, session_result, workspace=workspace)
        except (InvalidAnswer, TransientError) as exc:
            # An unusable final message or a provider outage after the retries: the files the session left still
            # count below. With no files there is nothing to judge, so a provider outage still ends the run.
            if team:
                raise
            if isinstance(exc, TransientError):
                remaining = workspace.collect()[0]
                if not remaining or remaining == files or remaining in rejected:
                    raise
            reply = {"status": "ok", "points": [], "error": str(exc)[:280]}
        if reply["status"] == "needs_clarification":
            emit(edit_step, "clarification", "needs clarification: " + " ".join(reply["points"]))
            for point in reply["points"] or ["The agent needs more detail. Resume with the missing decision."]:
                log("question", point)
            state["question"] = " ".join(reply["points"])
            return None, "edit needs clarification"
        proposed, actions = workspace.collect()
        emit(edit_step, "active", f"Net candidate files: {len(proposed)}")
        if set(proposed) - set(work):
            raise Refusal("Candidate contains changes outside the approved work plan.")
        try:
            if proposed:
                tree.validate(proposed, settings)
                syntax_check(proposed)
        except MalformedObservations as exc:
            proposed, reply["error"] = {}, str(exc)[:280]
        if not proposed:
            first_candidate = not files
            files = {}
            if reply["status"] == "no_change" and first_candidate:
                emit(edit_step, "stopped", "No change needed", [("Agent actions", "\n".join(actions))])
                return None, "no change"
            feedback = [reply.get("error") or "The session left no valid change in the files."]
            state["feedback"] = feedback
            history.append({"attempt": attempt, "review": "invalid", "checks": {}})
            emit(edit_step, "failed", feedback[0], [("Agent actions", "\n".join(actions))])
            emit(review_step, "skipped", "No valid candidate to review")
            emit(verify_step, "skipped", "No valid candidate to verify")
            log("attempt", f"{attempt} invalid: {feedback[0]}")
            continue
        missing = [path for path in work if path not in proposed]
        state["remaining"] = missing
        contrast = contrast_paths(proposed, missing, plan["kind"], settings, review_round)
        if missing and not contrast:
            files = proposed
            reason = "Incomplete plan. Missing edits: " + ", ".join(missing)
            feedback = ["Complete the pending work. If the plan is invalid, request clarification.", *feedback[:3]]
            state["feedback"] = feedback
            history.append(dict(attempt=attempt, review="invalid", checks={}))
            emit(edit_step, "failed", reason, [("Agent actions", "\n".join(actions))])
            emit(review_step, "skipped", "Pending approved changes")
            emit(verify_step, "skipped", "Incomplete candidate")
            log("attempt", reason)
            continue
        if proposed in rejected:
            files = proposed  # The next repair must see the diff actually in the workspace.
            reason = "The repair repeats an already rejected candidate."
            if reply.get("error"):
                reason += " No valid session summary."
            emit(edit_step, "failed", reason)
            emit(review_step, "skipped", "Rejected files have not changed")
            emit(verify_step, "skipped", "No new candidate to verify")
            history.append(dict(attempt=attempt, review="invalid", checks={}))
            feedback = [reason + " Apply a correction with workspace tools before reporting success.", *feedback[:3]]
            state["feedback"] = feedback
            continue
        files = proposed
        response = {
            path: {
                "operation": "add" if tree.text(path) is None else "modify",
                "previous lines": len((tree.text(path) or "").splitlines()),
                "proposed lines": len(text.splitlines()),
            }
            for path, text in sorted(files.items())
        }
        emit(
            edit_step,
            "succeeded",
            "Candidate passed scope validation" + (" without a valid session summary" if reply.get("error") else ""),
            [
                ("Agent summary", "\n".join(reply["points"]) or "No summary."),
                ("Agent actions", "\n".join(actions) or "No tool actions."),
                ("Validated edit summary", json.dumps(response, indent=2)),
            ],
        )
        diff = candidate_diff(tree, files)

        def assess(reply):
            reasons = None
            if missing and isinstance(reply, dict) and reply.get("status") == "ok":
                reply = reply.copy()
                reasons = reply.pop("omissions", None)
                contracts.validate_omissions(missing, reasons)
            verdict = contracts.validate(
                "change-review", handoff(reply, {*evidence, *files}), handoffs, evidence, settings["edit"]
            )
            if verdict["status"] == "ok" and set(verdict["paths"]) != set(files):
                raise MalformedObservations("Approval must cite every changed file and only changed files.")
            if reasons:
                verdict["omissions"] = reasons
            return verdict

        digest = candidate_id(tree.sha, files)
        state.update(changed_paths=sorted(files), digest=digest)
        state.setdefault("attempts", []).append(dict(digest=digest, attempt=attempt, paths=sorted(files)))
        prechecked = None
        if not dedicated and FLOW.get("execution", {}).get("order", ["review"])[0] == "verify" and not contrast:
            emit(verify_step, "active", "Checking candidate before independent review")
            prechecked = bounded(verify_step, lambda _: checks(files, attempt))
            validate_checks(settings, *prechecked)
            state["attempts"][-1]["checks"] = prechecked[0]
            emit(verify_step, "failed" if prechecked[1] else "succeeded", "Candidate checks executed")
        review = model_stage(
            review_step,
            "swarm/reviewer" if team and not review_round else prefix + "change-review",
            dict(
                dict(packet, handoffs={} if team else handoffs) if dedicated else single_review_packet(packet, missing),
                diff=diff,
                changed_paths=sorted(files),
                unchanged_plan_paths=missing,
                candidate_digest=digest,
                executed_checks=prechecked[0] if prechecked else {},
                failed_checks=prechecked[1] if prechecked else {},
            ),
            ask,
            assess,
            reader=checks.reader(files),
        )
        state["attempts"][-1]["review"] = review
        if team and review["status"] != "unsafe":
            team.send(review_step, "reviewer", "orchestrator", review["points"], review["paths"], attempt)
        finish_handoff(review_step, review)
        log("stage", f"change-review {review['status']}")
        if review["status"] in ("unsafe", "needs_clarification"):
            if review["status"] == "needs_clarification":
                state["question"] = " ".join(review["points"])
            state["unsafe"] = review["status"] == "unsafe"
            return None, f"change review {review['status']}"
        if review["status"] == "revise":
            rejected.append(files.copy())
        feedback = review["points"]
        try:
            if not contrast and plan["kind"] in ("bug", "feature") and settings.get("targeted"):
                from goose.runner.swarm import configuration, owner

                patterns = configuration()["test_paths"]
                contrast = [p for p in files if owner(p, patterns) == "tester"]
            if contrast and review["status"] == "ok":
                before, after = bounded(verify_step, lambda _: checks.contrast(files, contrast))
                emit(verify_step, "active", f"Changed tests on base: {before}, on candidate: {after}")
                if (before, after) != ("failed", "passed"):
                    feedback = [
                        "The changed tests did not fail on the base and pass on the candidate. Recheck the behavior without weakening tests."
                    ]
                    state["feedback"] = feedback
                    history.append(dict(attempt=attempt, review="invalid", checks={}))
                    state["attempts"][-1].update(contrast=[before, after], review=review)
                    emit(verify_step, "failed", "Regression contrast inconclusive or failed")
                    continue
            results, failures = prechecked or bounded(verify_step, lambda _: checks(files, attempt))
            validate_checks(settings, results, failures)
            state["attempts"][-1].update(
                review=review,
                checks=results,
                contrast="passed" if contrast and review["status"] == "ok" else "unverified",
            )
        except (Refusal, OSError, TransientError) as error:
            emit(verify_step, "failed", str(error))
            raise
        state.update(feedback=feedback, failures=failures)
        state["remaining"] = missing + list(failures)
        verification = [
            ("Check results", json.dumps(results, indent=2)),
            (
                "Candidate evidence",
                json.dumps(
                    {
                        "digest": digest,
                        "revision": tree.sha,
                        "review": review["status"],
                        "acceptance": "independent human confirmation required",
                        "compatibility": "limited to executed controls" if settings.get("controls") else "unverified",
                    }
                ),
            ),
        ]
        if failures:
            verification.append(("Redacted failed checks", json.dumps(failures, indent=2)))
        emit(
            verify_step,
            "failed" if failures else "succeeded",
            "Project checks failed" if failures else "Project checks passed",
            verification,
        )
        history.append(
            {
                "attempt": attempt,
                "review": review["status"],
                "checks": results,
                "digest": digest,
                "contrast": state["attempts"][-1]["contrast"],
            }
        )
        if review["status"] == "ok" and (not failures or (attempt == 3 and not missing)):
            outcome = "tests_failing" if failures else "passed"
            notes = [
                point for stage in (handoffs if dedicated else FLOW["pr_notes"]) for point in handoffs[stage]["points"]
            ]
            if missing:
                notes.insert(
                    0, "Smaller patch approved. Changed tests failed on the original code and passed on this candidate."
                )
                notes[1:1] = [f"Unchanged {path}: {why}"[:280] for path, why in zip(missing, review["omissions"])]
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
        or data.get("version") not in (2, 3, CHECKPOINT_VERSION)
        or text_error(data.get("task"))
        or not isinstance(clarifications, list)
        or len(clarifications) > 5
        or any(text_error(text, MAX_ANSWER) for text in clarifications)
    ):
        raise Refusal("The resumed run has no valid Goose checkpoint.")
    return data


def save_checkpoint(path, task, clarifications, state, outcome):
    """Store decisions and candidate provenance. Never include candidate file contents."""
    if state.get("unsafe"):
        return
    checkpoint = {
        "version": CHECKPOINT_VERSION,
        "source": state.get("source"),
        "origin": state.get("origin") or progress.last_role or progress.last_stage,
        "policy": policy_id(),
        "attempts": state.get("attempts", []),
        "changed_paths": state.get("changed_paths", []),
        "question": state.get("question", ""),
        "remaining": state.get("remaining", []),
        "messages": state.get("messages", []),
        "terminal": terminal(outcome),
        "controller": os.getenv("GITHUB_SHA", ""),
        "base": state.get("base"),
        "mode": state.get("mode", "single"),
        "task": task,
        "clarifications": clarifications,
        "handoffs": state.get("handoffs", {}),
        "feedback": state.get("feedback", []),
        "failures": state.get("failures", {}),
        "outcome": safe_text(outcome, 200),
    }
    if "clarification" in outcome and text_error(checkpoint["question"], MAX_ANSWER):
        log("stage", "Checkpoint withheld because a safe question was unavailable.")
        return
    raw = json.dumps(checkpoint, ensure_ascii=False, sort_keys=True)
    if len(raw.encode()) > 1_000_000 or safe_text(raw, len(raw)) != raw:
        log("stage", "Checkpoint withheld by size or disclosure policy.")
        return
    path = Path(path)
    pending = path.with_suffix(".partial")
    pending.write_text(raw, encoding="utf-8")
    pending.replace(path)
    return hashlib.sha256(raw.encode()).hexdigest()


def preserve_stop(report, path, task, clarifications, state, outcome):
    try:
        state["source"] = reporting.current()
        report["checkpoint"] = save_checkpoint(path, task, clarifications, state, outcome) or "withheld"
    except Exception:
        report["checkpoint"] = "save_failed"
        log("stage", "Checkpoint save failed. The original stop still applies.")


def main(report=None):
    settings = config()
    if sys.argv[1:] == ["config"]:
        from goose.runner.swarm import configuration

        configuration()
        for stage in (
            *PLAN_STAGES,
            "edit",
            "repair",
            "change-review",
            "review/triage",
            "review/answer",
            "review/group",
            "review/edit",
            "review/repair",
            "review/change-review",
            "review/verify",
            "swarm/act",
            "swarm/manager",
            "swarm/researcher",
            "swarm/investigate",
            "swarm/architect",
            "swarm/gate",
            "swarm/reviewer",
            "swarm/coordinate",
            "swarm/tester",
            "swarm/implementer",
        ):
            prompt = contracts.prompt(stage)
            if not prompt.is_file() or not 0 < len(prompt.read_text(encoding="utf-8").strip()) <= 6000:
                raise Refusal(f"Missing, empty or oversized prompt for {stage}.")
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
        if task:
            raise Refusal("Use answer rather than a new task when resuming.")
        binding = os.environ.get("GOOSE_BINDING", "")
        if not re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*-[0-9a-f]{64}", binding) or (
            hashlib.sha256(Path(resume).read_bytes()).hexdigest() != binding.split("-")[-1]
        ):
            raise Refusal("Checkpoint changed after validation.")
        saved = load_checkpoint(Path(resume))
        from goose.runner.recovery import allowance

        parent = saved.get("source", {})
        if progress.account is not None and parent:
            progress.account.update(parent_run=int(parent["run"]), parent_attempt=parent["attempt"])
        emit(
            PLAN_STAGES[0], "active", f"Resume from {parent.get('run')} attempt {parent.get('attempt')}. " + allowance()
        )
        if saved.get("controller") != os.getenv("GITHUB_SHA"):
            saved["policy"] = ""
        task = saved["task"]
        log("stage", f"resuming after: {safe_text(saved.get('outcome', 'an earlier stop'), 200)}")
    elif reply:
        raise Refusal("An answer can only be sent when resuming a run.")
    if error := text_error(task):
        raise Refusal(error)
    if reply and (error := text_error(reply, MAX_ANSWER)):
        raise Refusal(error.replace("task text", "answer"))
    saved = resume_input(saved, reply)
    clarifications = saved["clarifications"]
    tree = BaseTree(base)
    mode = saved.get("mode", "single") if resume else os.environ.get("GOOSE_MODE") or "single"
    if mode not in ("single", "swarm"):
        raise Refusal("Unknown workflow mode.")
    report.update(mode=mode, base=tree.sha)
    emit(PLAN_STAGES[0], "active", "Preparing workflow", [("Execution mode", mode)])
    state, result, outcome = {"mode": mode}, None, "stopped by an error"
    try:
        with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"], prefix="goose-") as directory:
            temp = Path(directory)
            checks = Checks(tree, settings, temp)

            try:
                result, outcome = pipeline(
                    tree, settings, task, make_agent(temp, settings["agent"]), checks, saved, state
                )
            finally:
                checks.close()
    except Refusal as error:
        report["reason"] = "budget" if "budget" in str(error).lower() else "refused"
        state["unsafe"] = True
        log("outcome", "blocked")
        raise
    except KeyboardInterrupt:
        outcome = "cancelled"
        log("outcome", outcome)
        raise
    except Exception:
        outcome = "failed"
        log("outcome", outcome)
        raise
    finally:
        # Unsafe stops are not resumable; passed runs need no resume.
        if result is None and outcome != "passed" and not state.get("unsafe"):
            preserve_stop(report, checkpoint, task, clarifications, state, outcome)
    if not result:
        report["reason"] = (
            "refused"
            if state.get("unsafe")
            else (
                "clarification"
                if "clarification" in outcome
                else "no_change" if outcome == "no change" else "incomplete"
            )
        )
        if state.get("failures"):
            report["verification"] = "failed"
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
    if result:
        failed = outcome == "tests_failing"
        report.update(
            reason="verification_failed" if failed else "ready",
            digest=digest,
            payload=result,
            verification="failed" if failed else "passed",
        )
    if not result:
        raise Refusal(outcome)


if __name__ == "__main__":
    try:
        main() if len(sys.argv) == 2 else reporting.run_work(main)
    except (InvalidAnswer, Refusal, TransientError, OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Goose error: {error}") from None
