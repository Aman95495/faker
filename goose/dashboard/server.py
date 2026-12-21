"""Serve one capability-protected, loopback dashboard for a single GitHub run."""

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


def records(payload):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        entries = archive.infolist()
        if len(entries) != 1 or entries[0].filename != "events.ndjson" or entries[0].file_size > LIMIT:
            raise ValueError("Invalid dashboard artifact")
        data = archive.read(entries[0])
    for line in data.splitlines():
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
        self.seen = set()
        self.attempt = 0
        self.lock = threading.Lock()
        self.finished = None

    def poll(self):
        run = json.loads(gh(self.root))
        attempt = run["run_attempt"]
        root = f"repos/{self.repo}/actions/runs/{self.run}/attempts/{attempt}"
        jobs = json.loads(gh(f"{root}/jobs?per_page=30"))["jobs"]
        with self.lock:
            if attempt != self.attempt:
                self.attempt = attempt
                self.state["events"] = []
                self.state.pop("usage", None)
                self.state["retries"] = 0
                self.state["draft"] = None
                self.state.pop("change", None)
                self.commit = None
                self.fetched.clear()
                self.seen.clear()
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
        for page in json.loads(artifact_pages):
            for artifact in page["artifacts"]:
                batch = BATCH.fullmatch(artifact["name"])
                if (
                    batch
                    and int(batch[1]) == attempt
                    and artifact["id"] not in self.fetched
                    and not artifact.get("expired")
                    and 0 < artifact["size_in_bytes"] <= LIMIT
                ):
                    batches.append((0 if batch[2] == "work" else 1, int(batch[3]), artifact["id"]))
        for _, _, identifier in sorted(batches)[:20]:
            try:
                payload = gh(f"repos/{self.repo}/actions/artifacts/{identifier}/zip")
                if len(payload) > LIMIT:
                    raise ValueError("Oversized artifact")
                entries = list(records(payload))
            except (ValueError, TypeError, KeyError, zipfile.BadZipFile):
                self.fetched.add(identifier)
                continue
            with self.lock:
                for entry in entries:
                    identity = json.dumps(entry, sort_keys=True)
                    if identity not in self.seen:
                        self.seen.add(identity)
                        if entry["message"] == TITLE:
                            accumulate(self.state, entry)
                            continue
                        if entry["status"] == "retrying":
                            self.state["retries"] += 1
                        self.state["events"].append(entry)
                self.state["events"].sort(key=lambda entry: entry["time"])
                self.state["events"] = self.state["events"][-400:]
                self.fetched.add(identifier)
        if self.state["review"]:
            self.review_change()
            if not self.history_loaded:
                self.previous_rounds()
        with self.lock:
            if len(batches) <= 20:
                self.state["status"] = run["status"]
            self.state["notice"] = "Loading remaining progress batches." if len(batches) > 20 else ""
            if not self.state["events"]:
                self.state["notice"] = (
                    "The run finished before any stage progress was published. See the GitHub job for details."
                    if run["status"] == "completed"
                    else "Redacted progress has not reached the dashboard yet."
                )
        if run["status"] == "completed" and len(batches) <= 20:
            if self.finished is None:
                self.finished = time.monotonic()
            if not self.state["review"]:
                self.final_draft()
        else:
            self.finished = None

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
            return json.dumps(
                {**self.state, "task": self.task, "run_url": f"https://github.com/{self.repo}/actions/runs/{self.run}"}
            ).encode()

    def watch(self):
        while self.finished is None or time.monotonic() < self.finished + 35:
            try:
                self.poll()
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
                with self.lock:
                    self.state["notice"] = "GitHub progress is temporarily unavailable. Retrying."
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
        "A separate model call reviews the diff against the task and plan using the supplied evidence.",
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
            [sys.executable, "-B", "-m", "goose.dashboard.server", "serve", repo, run, task, str(handshake)],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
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
    """Print progress. Exit 0 with a draft, 3 when the run finished without one, 1 on failure, 2 if unavailable."""
    if not LOCAL_URL.fullmatch(url):
        return 2
    labels = dict(STAGES)
    seen = set()
    last_job = None
    done = None
    errors = 0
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
        if not data["events"] and data["status"] != last_job:
            last_job = data["status"]
            print(f"Goose run: {last_job.replace('_', ' ')}", flush=True)
        for event in data["events"]:
            key = (event["stage"], event["status"], event["message"], event["time"])
            if key not in seen:
                seen.add(key)
                label = labels[event["stage"]]
                print(f"Goose stage: {label} · {event['status']} · {event['message']}", flush=True)
        if data["status"] == "completed":
            if done is None:
                done = time.monotonic()
            if data.get("review") or data["draft"] or time.monotonic() > done + 15:
                if data.get("review"):
                    print(f"Goose PR: https://github.com/{data['repo']}/pull/{data['review']}", flush=True)
                if data["draft"]:
                    print(f"Goose draft: {data['draft']}", flush=True)
                reason = next(
                    (
                        e["message"]
                        for e in reversed(data["events"])
                        if e["stage"] == "publish" and e["status"] == "skipped"
                    ),
                    None,
                )
                if usage := data.get("usage"):
                    cost = f"${usage['nano_usd']/1e9:.5f}" if usage["priced"] else "unavailable"
                    if usage["priced"] and usage["priced"] < usage["units"]:
                        cost += " (partial)"
                    print(
                        f"Goose usage: {usage['model']} · {usage['tokens']:,} known tokens · {usage['measured']}/{usage['units']} measured · estimated model cost {cost}",
                        flush=True,
                    )
                print(f"Goose outcome: {reason or data['conclusion']}", flush=True)
                if reason == "no reviewed candidate after three attempts":
                    return 1
                if data["conclusion"] != "success":
                    return 1
                return 0 if data["draft"] else 3
        time.sleep(3)


if __name__ == "__main__":
    verb = sys.argv[1]
    if verb == "validate":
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
        if not REPO.fullmatch(repo) or not re.fullmatch(r"[1-9][0-9]*", run):
            raise SystemExit("Invalid dashboard run.")
        if verb == "start":
            start(repo, run, task)
        elif verb == "serve":
            serve(repo, run, task, sys.argv[5])
