"""Serve one capability-protected, loopback dashboard for a single GitHub run."""

import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from goose.runner import outcome
from goose.runner.progress import FLOW, MAX_ANSWER, MAX_TASK, STAGES, STATUS, safe_text, text_error
from goose.runner.usage import TITLE, accumulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
BATCH = re.compile(r"goose-progress-([1-9]\d*)-(work|publish)-([1-9]\d*)")
LIMIT = 512 * 1024
LOCAL_URL = re.compile(r"http://127\.0\.0\.1:[0-9]+/[A-Za-z0-9_-]+/")


def gh(endpoint, *args):
    process = subprocess.run(
        ["gh", "api", "--hostname", "github.com", endpoint, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=12,
        check=True,
    )
    return process.stdout


def records(payload, header=None):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        entries = archive.infolist()
        if len(entries) != 1 or entries[0].filename != "events.ndjson" or entries[0].file_size > LIMIT:
            raise ValueError("Invalid dashboard artifact")
        data = archive.read(entries[0])
    lines = data.splitlines()
    if lines and header is not None:
        meta = json.loads(lines[0])
        if isinstance(meta, dict) and set(meta) == {"first", "count", "final"}:
            if (
                type(meta["first"]) is not int
                or not 1 <= meta["first"] <= 1000000
                or type(meta["count"]) is not int
                or meta["count"] != len(lines) - 1
                or type(meta["final"]) is not bool
            ):
                raise ValueError("Invalid progress range")
            header.update(meta)
            lines.pop(0)
    for line in lines:
        entry = json.loads(line)
        if (
            not isinstance(entry, dict)
            or entry.get("stage") not in dict(STAGES)
            or entry.get("status") not in STATUS
            or type(entry.get("time")) is not int
            or not isinstance(entry.get("details"), list)
            or len(entry["details"]) > 4
        ):
            raise ValueError("Invalid dashboard event")
        entry["message"] = safe_text(entry.get("message", ""), 400)
        entry["details"] = [
            {"title": safe_text(field["title"], 100), "text": safe_text(field["text"], 18000)}
            for field in entry["details"]
            if isinstance(field, dict) and field.keys() == {"title", "text"}
        ]
        if "retry" in entry:
            retry = entry["retry"]
            if (
                not isinstance(retry, dict)
                or set(retry) != {"state", "attempt"}
                or type(retry["attempt"]) is not int
                or not 1 <= retry["attempt"] <= 10
                or retry["state"]
                not in ("considered", "scheduled", "admitted", "started", "completed", "suppressed", "failed")
            ):
                raise ValueError("Invalid retry event")
        if "activity" in entry:
            a = entry["activity"]
            if (
                not isinstance(a, dict)
                or set(a) != {"id", "actor", "operation", "state"}
                or not re.fullmatch("[a-f0-9]{32}", a["id"])
                or not re.fullmatch("[a-z0-9/-]{1,64}", a["actor"])
                or a["operation"]
                not in (
                    "list_files",
                    "search",
                    "read_file",
                    "replace_in_file",
                    "create_file",
                    "delete_file",
                    "run_tests",
                    "unknown",
                )
                or a["state"] not in ("success", "refused", "failed")
            ):
                raise ValueError("Invalid operation")
        yield entry


class Watcher:
    def __init__(self, repo, run, task):
        self.repo = repo
        self.run = run
        self.task = safe_text(task, MAX_TASK + 100)
        self.root = f"repos/{repo}/actions/runs/{run}"
        pr = os.environ.get("GOOSE_PR", "")
        self.state = {
            "mode": "swarm" if os.environ.get("GOOSE_MODE") == "swarm" else "single",
            "repo": repo,
            "run": run,
            "review": int(pr) if pr.isdecimal() else None,
            "status": "queued",
            "conclusion": "",
            "jobs": [],
            "draft": None,
            "events": [],
            "notice": "Waiting for the first cloud progress batch.",
            "started": "",
        }
        self.commit = None
        self.history_loaded = False
        self.fetched = set()
        self.download_failures = {}
        self.seen = {}
        self.ends = {}
        self.positions = {}
        self.attempt = 0
        self.work = self.delivery = self.recovery = None
        self.last_seen = None
        self.terminal = False
        self.errors = 0
        self.lock = threading.Lock()
        self.finished = None

    def poll(self):
        run = json.loads(gh(self.root))
        attempt = run["run_attempt"]
        if attempt < self.attempt or (attempt == self.attempt and self.terminal and run["status"] != "completed"):
            return
        root = f"repos/{self.repo}/actions/runs/{self.run}/attempts/{attempt}"
        jobs = json.loads(gh(f"{root}/jobs?per_page=30"))["jobs"]
        with self.lock:
            if attempt != self.attempt:
                self.attempt = attempt
                self.work = self.delivery = self.recovery = self.finished = self.last_seen = None
                self.terminal = False
                self.errors = 0
                self.history_loaded = False
                self.state.pop("previous", None)
                self.state.update(attempt=attempt, status="queued", notice="", mode=os.getenv("GOOSE_MODE", "single"))
                self.state.pop("observer_errors", None)
                self.state.pop("result", None)
                self.state.pop("report", None)
                self.state["events"] = []
                self.state.pop("usage", None)
                self.state["retries"] = 0
                self.state["draft"] = None
                self.state.pop("change", None)
                self.commit = None
                self.state["incomplete"] = False
                self.fetched.clear()
                self.download_failures.clear()
                self.seen.clear()
                self.ends.clear()
                self.positions.clear()
                for key in (
                    "history",
                    "activity",
                    "feedback",
                    "net",
                    "last_event",
                    "legacy",
                    "usage_ids",
                    "candidate_attempt",
                    "lineage",
                    "team_log",
                    "recent_errors",
                ):
                    self.state.pop(key, None)
            self.terminal = run["status"] == "completed"
            # Keep the terminal watcher alive until all available progress batches have drained.
            if run["status"] != "completed":
                self.state["status"] = run["status"]
            self.state["ended"] = run.get("updated_at") if run["status"] == "completed" else None
            self.state["started"] = run.get("run_started_at") or run.get("created_at") or ""
            self.state["conclusion"] = run.get("conclusion") or ""
            self.state["jobs"] = [
                {
                    "name": safe_text(job["name"], 100),
                    "status": job["status"],
                    "conclusion": job["conclusion"],
                    "url": f"https://github.com/{self.repo}/actions/runs/{self.run}/job/{int(job['id'])}",
                }
                for job in jobs
            ]
        artifact_pages = gh(f"{self.root}/artifacts?per_page=100", "--paginate", "--slurp")
        batches = []
        sequences = {"work": set(), "publish": set()}
        pages = json.loads(artifact_pages)
        artifacts = [a for page in pages for a in page["artifacts"]]
        self.read_evidence(run, artifacts)
        for page in pages:
            for artifact in page["artifacts"]:
                batch = BATCH.fullmatch(artifact["name"])
                if batch and int(batch[1]) == attempt:
                    sequences[batch[2]].add(int(batch[3]))
                    if artifact.get("expired") or not 0 < artifact["size_in_bytes"] <= LIMIT:
                        self.state["incomplete"] = True
                if (
                    batch
                    and int(batch[1]) == attempt
                    and artifact["id"] not in self.fetched
                    and not artifact.get("expired")
                    and 0 < artifact["size_in_bytes"] <= LIMIT
                ):
                    batches.append((0 if batch[2] == "work" else 1, int(batch[3]), artifact["id"]))
        unavailable = 0
        for phase, _, identifier in sorted(batches)[:20]:
            try:
                payload = gh(f"repos/{self.repo}/actions/artifacts/{identifier}/zip")
                if len(payload) > LIMIT:
                    raise ValueError("Oversized artifact")
                header = {}
                entries = list(records(payload, header))
            except (OSError, subprocess.SubprocessError):
                count = self.download_failures.get(identifier, 0) + 1
                self.download_failures[identifier] = count
                if count >= 3:
                    self.state["incomplete"] = True
                    self.fetched.add(identifier)
                else:
                    unavailable += 1
                continue
            except (ValueError, TypeError, KeyError, zipfile.BadZipFile, RecursionError):
                self.state["incomplete"] = True
                self.fetched.add(identifier)
                continue
            with self.lock:
                self.ingest(phase, header, entries)
                self.state["events"].sort(key=lambda e: (e["_phase"], e["_seq"]))
                self.state["events"] = self.state["events"][-400:]
                self.fetched.add(identifier)
        if self.state["review"]:
            self.review_change()
            if not self.history_loaded:
                self.previous_rounds()
        with self.lock:
            self.errors = 0
            self.last_seen = int(time.time())
            if len(batches) <= 20:
                self.state["status"] = run["status"]
            self.state["notice"] = "Loading remaining progress batches." if len(batches) > 20 else ""
            expected = {0}
            if sequences["publish"] or self.delivery or (self.work and self.work["expected"]):
                expected.add(1)
            self.coverage(expected, max(0, len(batches) - 20) + unavailable)
            if not self.state["events"] and not self.state.get("usage"):
                self.state["notice"] = (
                    "The run finished before any stage progress was observed. See the GitHub job for details."
                    if run["status"] == "completed"
                    else "Redacted progress has not reached the dashboard yet."
                )
            self.project()
        if run["status"] == "completed" and len(batches) <= 20:
            if self.finished is None:
                self.finished = time.monotonic()
            if not self.state["review"]:
                try:
                    self.final_draft()
                except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
                    # Optional patch discovery cannot invalidate independent receipts.
                    with self.lock:
                        self.state["notice"] += " Draft preview unavailable. Check the delivery evidence."
        else:
            self.finished = None

    def ingest(self, phase, header, entries):
        data = self.state
        if not header:
            data["legacy"] = True
        if header.get("final"):
            end = header["first"] + len(entries) - 1
            if self.ends.setdefault(phase, end) != end:
                data["incomplete"] = True
        for i, e in enumerate(entries):
            digest = hashlib.sha256(json.dumps(e, sort_keys=True).encode()).digest()
            seq = header["first"] + i if header else e["time"]
            key = (phase, seq if header else digest)
            if header:
                self.positions.setdefault(phase, set()).add(seq)
            if key in self.seen:
                if self.seen[key] != digest:
                    data["incomplete"] = True
                continue
            self.seen[key] = digest
            e.update(_phase=phase, _seq=seq)
            data["last_event"] = max(data.get("last_event", 0), e["time"])
            if e["message"] == TITLE:
                accumulate(data, e)
                continue
            if a := e.get("activity"):
                if a["id"] in self.seen:
                    if self.seen[a["id"]] != digest:
                        data["incomplete"] = True
                    continue
                self.seen[a["id"]] = digest
                counts = data.setdefault("activity", {}).setdefault(a["actor"], {})
                code = a["operation"] + "." + a["state"]
                counts[code] = counts.get(code, 0) + 1
            if re.fullmatch(r"Candidate attempt [123] of 3", e["message"]):
                data["candidate_attempt"] = max(data.get("candidate_attempt", 0), int(e["message"].split()[2]))
            if e["message"].startswith("Resume from "):
                data["lineage"] = e["message"]
            if re.fullmatch(r"Net candidate files: [0-9]+", e["message"]) and seq >= data.get("net", {}).get("seq", 0):
                data["net"] = dict(seq=seq, files=int(e["message"].split()[-1]))
            if any(d["title"] == "Team message" for d in e["details"]):
                data.setdefault("team_log", []).append(e)
                data["team_log"].sort(key=lambda row: (row["_phase"], row["_seq"]))
                data["team_log"] = data["team_log"][-100:]
            if e["status"] in ("failed", "clarification") or e.get("retry", {}).get("state") == "suppressed":
                data.setdefault("recent_errors", []).append(e["message"])
                data["recent_errors"] = data["recent_errors"][-12:]
            if any(d["title"] in ("Feedback", "Triage", "Reply") for d in e["details"]):
                data.setdefault("feedback", []).append(e)
                data["feedback"].sort(key=lambda row: (row["_phase"], row["_seq"]))
                data["feedback"] = data["feedback"][-48:]
            if e.get("retry", {}).get("state") == "started" or ("retry" not in e and e["status"] == "retrying"):
                data["retries"] += 1
            data["events"].append(e)

    def coverage(self, expected, pending):
        data = self.state
        gaps = any(
            len(v) != max(v, default=0) or max(v, default=0) > self.ends.get(k, float("inf"))
            for k, v in self.positions.items()
        )
        missing = any(self.ends.get(k) != len(self.positions.get(k, ())) for k in expected)
        ledger = (self.work or {}).get("accounting")
        u = data.get("usage", {})
        mismatch = bool(
            ledger
            and (
                any(ledger[k] != u.get(k, 0) for k in ("units", "measured", "tokens", "priced"))
                or ledger["estimated"] != u.get("estimated_nano", 0)
                or ledger["reported"] != u.get("reported_nano", 0)
            )
        )
        state = "current"
        if mismatch or gaps or data.get("incomplete") or data.get("legacy") or pending:
            state = "incomplete"
        elif not self.positions and not self.ends:
            state = "unavailable"
        elif self.terminal:
            state = "incomplete" if missing else "complete"
        elif data.get("last_event", 0) < (time.time() - 90) * 1000:
            state = "stale"
        data["history"] = dict(
            state=state,
            usage_mismatch=mismatch,
            pending=pending,
            observed={k: len(v) for k, v in self.positions.items()},
            final=self.ends.copy(),
        )
        if state in ("incomplete", "stale", "unavailable"):
            data["notice"] = (
                f"Activity history {state}. {pending} batches queued. Counts cover observed events only. Check Actions for execution status."
            )

    def read_evidence(self, run, artifacts):
        try:
            source = outcome.run_identity(self.repo, self.run, run)
            if self.work is None:
                record = outcome.phase_record(gh, artifacts, source, "work")
                if record and record["pr"] != str(self.state.get("review") or ""):
                    raise ValueError("Unexpected review identity")
                self.work = record
                if self.work:
                    self.state["mode"] = self.work["mode"]
            if not self.work:
                return
            if self.work["expected"] and self.delivery is None:
                self.delivery = outcome.phase_record(gh, artifacts, source, "publish", self.work)
            if self.terminal:
                from goose.runner.recovery import advice

                self.recovery = advice(gh, run, artifacts, self.work)
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            zipfile.BadZipFile,
        ):
            self.recovery = dict(state="unknown", reason="Evidence unavailable or invalid")

    def project(self):
        data = self.state
        last = data["events"][-1] if data["events"] else {}
        observation = dict(
            last_success=self.last_seen,
            delayed=bool(self.errors or (not self.terminal and self.last_seen and time.time() - self.last_seen > 18)),
            coverage=data.get("history", {}).get("state", "unconfirmed"),
        )
        result = outcome.resolve(
            data["status"],
            data["conclusion"],
            self.work,
            self.delivery,
            recovery=self.recovery,
            observation=observation,
            retrying=last.get("status") == "retrying",
            skipped=any(
                job["name"] == "Publish tested draft" and job["conclusion"] == "skipped" for job in data["jobs"]
            ),
        )
        data.update(result=result, report=list(outcome.lines(result)), observer_errors=self.errors)

    def previous_rounds(self):
        """Discover recent review runs from GitHub Actions bot receipts on this PR only."""
        number = self.state["review"]
        runs = set()
        pattern = re.compile(re.escape(f"https://github.com/{self.repo}/actions/runs/") + r"([1-9][0-9]{0,19})\)")
        try:
            for channel in ("issues", "pulls"):
                path = f"repos/{self.repo}/{channel}/{number}/comments?per_page=100&sort=created&direction=desc"
                for comment in json.loads(gh(path)):
                    user = comment.get("user") or {}
                    if user.get("login") != "github-actions[bot]" or user.get("type") != "Bot":
                        continue
                    body = comment.get("body") or ""
                    if not re.search(r"<!-- goose-review:[0-9a-f]{64} -->$", body):
                        continue
                    matches = pattern.findall(body)
                    if matches and int(matches[-1]) < int(self.run):
                        runs.add(int(matches[-1]))
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
            return
        with self.lock:
            self.state["previous"] = [str(run) for run in sorted(runs, reverse=True)[:10]]
            self.history_loaded = True

    def review_change(self):
        """Fetch only the published review commit locally. Never upload patches as progress."""
        for event in reversed(self.state["events"]):
            if event["stage"] != "publish":
                continue
            for field in event["details"]:
                sha = field["text"]
                if field["title"] != "Verified commit" or not re.fullmatch("[a-f0-9]{40}", sha):
                    continue
                if self.commit == sha:
                    return
                try:
                    record = json.loads(gh(f"repos/{self.repo}/commits/{sha}"))
                    message = f"Address review on PR #{self.state['review']} (Goose run {self.run})"
                    if record["sha"] != sha or record["commit"]["message"].strip() != message:
                        return
                    files = [
                        dict(path=safe_text(item["filename"], 200), patch=safe_text(item.get("patch", ""), 4000))
                        for item in record["files"][:6]
                    ]
                except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
                    return
                with self.lock:
                    self.state["change"] = dict(sha=sha, files=files)
                    self.commit = sha
                return

    def final_draft(self):
        current = json.loads(
            gh(f"repos/{self.repo}/pulls?state=all&per_page=10&head={self.repo.split('/')[0]}:goose/run-{self.run}")
        )
        if not isinstance(current, list) or not all(isinstance(item, dict) for item in current):
            raise ValueError("Invalid draft preview response")
        for draft in current:
            if (
                draft.get("head", {}).get("ref") == f"goose/run-{self.run}"
                and draft.get("draft") is True
                and draft.get("state") == "open"
            ):
                head = draft["head"]
                sha = head.get("sha", "")
                if (
                    self.commit == sha
                    or not re.fullmatch("[0-9a-f]{40}", sha)
                    or (head.get("repo") or {}).get("full_name") != self.repo
                ):
                    return
                record = json.loads(gh(f"repos/{self.repo}/commits/{sha}"))
                if (
                    record["sha"] != sha
                    or record["commit"]["message"].strip() != f"Goose maintenance task (run {self.run})"
                ):
                    return
                with self.lock:
                    self.state["draft"] = f"https://github.com/{self.repo}/pull/{int(draft['number'])}"
                files = [
                    dict(path=safe_text(item["filename"], 200), patch=safe_text(item.get("patch", ""), 4000))
                    for item in record["files"][:6]
                ]
                with self.lock:
                    self.state["change"] = dict(sha=sha, files=files)
                    self.commit = sha
                break

    def snapshot(self):
        with self.lock:
            if not self.terminal and self.last_seen and time.time() - self.last_seen > 18:
                self.state["notice"] = "Actions observation delayed. Showing the last snapshot."
                self.state["history"] = dict(self.state.get("history", {}), state="stale")
                self.project()
            return json.dumps(
                {
                    **{k: v for k, v in self.state.items() if k != "usage_ids"},
                    "task": self.task,
                    "run_url": f"https://github.com/{self.repo}/actions/runs/{self.run}",
                }
            ).encode()

    def watch(self):
        while self.finished is None or time.monotonic() < self.finished + 35:
            try:
                self.poll()
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
                with self.lock:
                    self.errors += 1
                    self.recovery = dict(state="unknown", reason="Cannot recheck checkpoint access.")
                    if self.terminal:
                        self.state["status"] = "completed"
                        self.finished = self.finished or time.monotonic()
                    self.state["notice"] = "GitHub progress is temporarily unavailable. Retrying."
                    self.project()
            time.sleep(6)


FIXED_ABOUT = {
    "edit": (
        "agent",
        "build",
        "An agent works in a sandboxed copy of the repository with editor tools: it reads code, writes a failing "
        "test, fixes the cause and runs tests until they pass. No shell, no network.",
    ),
    "change-review": (
        "model",
        "prove",
        "A separate read-only model call inspects the candidate, requirements and any recorded checks.",
    ),
    "verification": (
        "runner",
        "prove",
        "The runner itself runs every configured test and lint check on a clean copy, in an isolated container.",
    ),
    "repair": (
        "agent",
        "repair",
        "The agent uses available validation errors, review findings and check results to repair the same workspace.",
    ),
    "publish": (
        "runner",
        "ship",
        "A separate job re-verifies the tested files byte for byte and opens a draft pull request for a person "
        "to review.",
    ),
}


def manifest():
    """Stage facts the page needs to explain itself: kind (who acts), zone (map colour) and one plain sentence."""
    stages = []
    plan = {stage["id"]: stage for stage in FLOW["plan"]}
    for stage, label in STAGES:
        if stage in plan:
            kind, zone = "model", "plan"
            about = plan[stage].get(
                "about", "A planning step: the model reads the evidence and returns a checked handoff."
            )
        else:
            key = "repair" if stage.startswith("repair") else stage.rsplit("-", 1)[0] if stage[-1].isdigit() else stage
            kind, zone, about = FIXED_ABOUT[key]
            if stage[-1].isdigit():
                zone = "repair"
                about = (
                    about
                    if key == "repair"
                    else about.replace("The runner", "After a repair, the runner").replace(
                        "An independent", "After a repair, an independent"
                    )
                )
        stages.append({"id": stage, "label": label, "kind": kind, "zone": zone, "about": about})
    if (
        FLOW.get("execution", {}).get("order", ["review"])[0] == "verify"
        and os.environ.get("GOOSE_MODE") != "swarm"
        and not os.environ.get("GOOSE_PR")
    ):
        for i in range(len(stages) - 1):
            if stages[i]["id"].startswith("change-review") and stages[i + 1]["id"].startswith("verification"):
                stages[i], stages[i + 1] = stages[i + 1], stages[i]
    return stages


def page():
    roles = {}  # Actual assignments arrive in run events.
    data = json.dumps({"stages": manifest(), "plan": [stage["id"] for stage in FLOW["plan"]], "roles": roles})
    # A JSON data block is never executed, so the strict script-src policy holds. Escaping < keeps text inside it.
    safe = data.replace("<", "\\u003c")
    block = f'<script type="application/json" id="manifest">{safe}</script>'
    return (HERE / "index.html").read_text(encoding="utf-8").replace("<!-- manifest -->", block).encode()


def serve(repo, run, task, handshake):
    viewer = Watcher(repo, run, task)
    token = secrets.token_urlsafe(24)
    prefix = f"/{token}/"
    resources = {
        prefix: ("text/html; charset=utf-8", page()),
        prefix + "agents.png": ("image/png", (HERE / "agents.png").read_bytes()),
        prefix + "style.css": ("text/css; charset=utf-8", (HERE / "style.css").read_bytes()),
        prefix + "mascots.js": ("text/javascript; charset=utf-8", (HERE / "mascots.js").read_bytes()),
        prefix + "app.js": ("text/javascript; charset=utf-8", (HERE / "app.js").read_bytes()),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(404)
                return
            if self.path == prefix + "events":
                kind, payload = "application/json; charset=utf-8", viewer.snapshot()
            elif self.path in resources:
                kind, payload = resources[self.path]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self'; img-src 'self'; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Path(handshake).write_text(f"http://127.0.0.1:{server.server_port}{prefix}", encoding="ascii")
        threading.Thread(target=viewer.watch, daemon=True).start()
        server.timeout = 1
        started = time.monotonic()
        while time.monotonic() < (viewer.finished + 1800 if viewer.finished is not None else started + 7200):
            server.handle_request()


def start(repo, run, task):
    with tempfile.TemporaryDirectory(prefix="goose-dashboard-") as directory:
        handshake = Path(directory) / "url"
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "goose.dashboard.server", "serve", repo, run, "-", str(handshake)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        process.stdin.write(task.encode())
        process.stdin.close()
        for _ in range(50):
            if handshake.exists():
                url = handshake.read_text(encoding="ascii")
                if LOCAL_URL.fullmatch(url):
                    print(url)
                    return
            if process.poll() is not None:
                break
            time.sleep(0.1)
        raise SystemExit("Could not start the local Goose dashboard.")


def follow(url):
    """Exit zero only for confirmed success, two to request the shell fallback."""
    if not LOCAL_URL.fullmatch(url):
        return 2
    labels = dict(STAGES)
    seen = set()
    last_job = None
    done = None
    errors = 0
    attempt = None
    while True:
        try:
            with urlopen(url + "events", timeout=4) as response:
                data = json.load(response)
        except (OSError, ValueError):
            errors += 1
            if errors == 5:
                return 2
            time.sleep(2)
            continue
        errors = 0
        if data.get("attempt") != attempt:
            seen.clear()
            done = last_job = None
            attempt = data.get("attempt")
        if data.get("observer_errors", 0) == 1:
            print("Goose observation delayed. Check the GitHub run before retrying.", flush=True)
        if data.get("observer_errors", 0) >= 5 and data["status"] != "completed":
            return 2
        if not data["events"] and data["status"] != last_job:
            last_job = data["status"]
            print(f"Goose run: {last_job.replace('_', ' ')}", flush=True)
        for event in data["events"]:
            key = (
                data.get("attempt"),
                event.get("_seq"),
                event["stage"],
                event["status"],
                event["message"],
                event["time"],
            )
            if key not in seen:
                seen.add(key)
                label = labels[event["stage"]]
                print(f"Goose stage: {label} · {event['status']} · {event['message']}", flush=True)
        if data["status"] == "completed":
            if done is None:
                done = time.monotonic()
            if settled(data) or time.monotonic() >= done + 15:
                return finish(data)
        time.sleep(3)


def settled(data):
    result = data.get("result")
    return (
        result
        and result["work"]
        and data.get("history", {}).get("state", "complete") == "complete"
        and (result["effects"] or not result["expected"])
        and (not result["work"]["checkpoint"] or result["recovery"]["state"] == "available")
    )


def finish(data):
    if data.get("review"):
        print(f"Goose PR: https://github.com/{data['repo']}/pull/{data['review']}")
    if usage := data.get("usage"):
        cost = (
            " · ".join(
                f"{kind} USD {usage[kind+'_nano']/1e9:.6f}" for kind in ("estimated", "reported") if usage.get(kind)
            )
            or "unavailable"
        )
        tokens = f"{usage['tokens']:,}" if usage["measured"] else "unknown"
        partial = " (partial)" if usage["priced"] < usage["units"] else ""
        print(
            f"Goose usage: {usage['model']} · {tokens} known tokens · {usage['measured']}/{usage['units']} measured · observed model cost {cost}{partial}"
        )
    if data.get("lineage"):
        print(data["lineage"])
    for owner, counts in data.get("activity", {}).items():
        print("Observed operations", owner, counts)
    if data.get("net"):
        print("Last collected net candidate files", data["net"]["files"])
    if history := data.get("history"):
        print("Activity history", history["state"], "· observed", history["observed"], "· final", history["final"])
    if data.get("notice"):
        print(data["notice"])
    result = data.get("result") or outcome.resolve(data["status"], data["conclusion"])
    print(*outcome.lines(result), sep="\n")
    if result["success"]:
        return 0
    return 3 if result["work"] and result["delivery"] == "unconfirmed" else 1


def final(repo, run):
    viewer = Watcher(repo, run, "")
    end = time.monotonic() + 30
    while True:
        try:
            viewer.poll()
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            viewer.state["notice"] = "Observation delayed. Inspect the run link."
        if (viewer.terminal and settled(viewer.state)) or time.monotonic() >= end:
            return finish(viewer.state)
        time.sleep(3)


def correlate(repo, token):
    env = os.environ
    path = env["GOOSE_EXPECTED_WORKFLOW"]
    for delay in (0, 2, 4):
        time.sleep(delay)
        try:
            runs = json.loads(
                gh(f"repos/{repo}/actions/workflows/{path.split('/')[-1]}/runs?event=workflow_dispatch&per_page=100")
            )
            matches = [
                r
                for r in runs["workflow_runs"]
                if r["display_title"] == "Goose task " + token
                and r["repository"]["full_name"].lower() == repo.lower()
                and r["event"] == "workflow_dispatch"
                and r["path"] == path
                and r["head_branch"] == env["GOOSE_EXPECTED_REF"]
                and r["head_sha"] == env["GOOSE_EXPECTED_SHA"]
            ]
            if len(matches) > 1:
                return ""
            if matches and re.fullmatch(outcome.NUMBER, str(matches[0]["id"])):
                return str(matches[0]["id"])
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            continue
    return ""


if __name__ == "__main__":
    verb = sys.argv[1]
    if verb == "correlate":
        print(correlate(*sys.argv[2:]))
    elif verb == "final":
        raise SystemExit(final(*sys.argv[2:]))
    elif verb == "validate":
        kind = sys.argv[2]
        try:
            text = sys.stdin.buffer.read().decode("utf-8")
        except UnicodeDecodeError:
            raise SystemExit("Task files must be UTF-8 text.") from None
        error = text_error(text, MAX_ANSWER if kind == "answer" else MAX_TASK)
        if error:
            raise SystemExit(f"{error.replace('task text', kind)} Send only public, non-sensitive text.")
    elif verb == "follow":
        raise SystemExit(follow(sys.argv[2]))
    else:
        repo, run, task = sys.argv[2:5]
        if task == "-":
            task = sys.stdin.buffer.read(96000).decode()
        if not REPO.fullmatch(repo) or not re.fullmatch(r"[1-9][0-9]*", run):
            raise SystemExit("Invalid dashboard run.")
        if verb == "start":
            start(repo, run, task)
        elif verb == "serve":
            serve(repo, run, task, sys.argv[5])
