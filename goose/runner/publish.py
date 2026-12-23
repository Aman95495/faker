"""Validate data artifacts and publish a draft from a tested base tree."""

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import time

from goose.runner import outcome

from pathlib import Path
from urllib.parse import quote

from goose.runner.progress import SECRET, TransientError, emit, text_error

GOOSE = Path(__file__).resolve().parents[1]
MAX_FILE = 256_000
MAX_FILES = 6
MAX_NOTES = 12
SHA = re.compile(r"[0-9a-f]{40}")
PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+/-]{0,239}")
PROTECTED = {
    "goose",
    "scripts",
    "tools",
    "bin",
    "ci",
    "node_modules",
    "gitmodules",
    "makefile",
    "dockerfile",
    "jenkinsfile",
    "codeowners",
    "security.md",
    "manifest.in",
    "pyproject.toml",
    "tox.ini",
    "setup.py",
    "setup.cfg",
    "conftest.py",
    "package.json",
    "package-lock.json",
    "cargo.toml",
    "cargo.lock",
    "go.mod",
    "go.sum",
    "gemfile",
    "gemfile.lock",
    "composer.json",
    "composer.lock",
    "pytest.ini",
}


class Refusal(Exception):
    """A candidate or configuration violates a trusted runner constraint."""


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def allowed_path(path):
    from goose.runner.progress import readable_path

    if not readable_path(path) or not PATH.fullmatch(path):
        return False
    parts = path.lower().split("/")
    return all(
        part
        and part[0] != "."
        and part not in PROTECTED
        and not part.startswith(("requirements", "dockerfile", "secret", "credential"))
        and not part.endswith((".pem", ".key", ".p12", ".pfx", ".lock", ".sh", ".ps1", ".bat", ".cmd"))
        for part in parts
    )


def matches(path, patterns):
    # Only an entire ** segment may consume directory separators.
    from functools import lru_cache

    parts = path.split("/")

    @lru_cache(None)
    def match(i, pattern):
        if not pattern:
            return i == len(parts)
        first, *rest = pattern
        if first == "**":
            return match(i, tuple(rest)) or (i < len(parts) and match(i + 1, pattern))
        return i < len(parts) and fnmatch.fnmatchcase(parts[i], first) and match(i + 1, tuple(rest))

    return any(match(0, tuple(p.split("/"))) for p in patterns)


def agent_identity(agent):
    return "/".join(agent[field] for field in ("harness", "provider", "model", "key_env"))


def check_visibility(private, agent):
    if not private:
        return
    identity = agent_identity(agent)
    if os.environ.get("GOOSE_PRIVATE_ENABLED") != "true" or os.environ.get("GOOSE_PRIVATE_AGENT") != identity:
        raise Refusal("Private execution requires opt-in and a matching approved model configuration.")
    if os.environ.get("GITHUB_REF") != "refs/heads/" + os.environ.get("GOOSE_DEFAULT_BRANCH", ""):
        raise Refusal("Private execution requires the trusted default branch.")


def config():
    try:
        value = json.loads((GOOSE / "project.yml").read_text(encoding="utf-8"))
        alternatives = value.pop("private_agents", [])
        if not isinstance(alternatives, list) or len(alternatives) > 10:
            raise ValueError
        if value.keys() - {"targeted", "controls", "read"} != {
            "context",
            "search",
            "edit",
            "image",
            "setup",
            "focused",
            "full",
            "agent",
        }:
            raise ValueError
        targeted = value.get("targeted", [])
        if (
            not isinstance(targeted, list)
            or len(targeted) > 30
            or targeted
            and (not targeted[0] or targeted[0][0] == "-")
        ):
            raise ValueError
        if any(not isinstance(arg, str) or not arg.isprintable() or len(arg) > 300 for arg in targeted):
            raise ValueError
        profiles = [value["agent"], *alternatives]
        identities = set()
        for agent in profiles:
            if (
                not isinstance(agent, dict)
                or agent.keys() != {"harness", "provider", "model", "key_env", "pace_seconds"}
                or (
                    agent["provider"] == "vertex-express"
                    and (
                        agent["harness"] != "goose"
                        or agent["key_env"] != "GOOGLE_API_KEY"
                        or not re.fullmatch(r"gemini-[a-z0-9.-]{1,80}", str(agent["model"]))
                    )
                )
                or agent["harness"] not in ("goose", "claude-code")
                or not re.fullmatch(r"[a-z0-9_-]{1,40}", str(agent["provider"]))
                or not re.fullmatch(r"[A-Za-z0-9._:/@-]{1,100}", str(agent["model"]))
                or not re.fullmatch(r"[A-Z][A-Z0-9_]{1,60}", str(agent["key_env"]))
                or agent["key_env"] in ("PATH", "HOME")
                or type(agent["pace_seconds"]) is not int
                or not 0 <= agent["pace_seconds"] <= 300
            ):
                raise ValueError
            identity = agent_identity(agent)
            if identity in identities:
                raise ValueError
            identities.add(identity)
            if os.environ.get("GOOSE_PRIVATE") == "true" and os.environ.get("GOOSE_PRIVATE_AGENT") == identity:
                value["agent"] = agent
        for key in ("context", "search", "edit", *(["read"] if "read" in value else [])):
            if not isinstance(value[key], list) or not 1 <= len(value[key]) <= 30:
                raise ValueError
            for path in value[key]:
                if not isinstance(path, str) or not re.fullmatch(r"[a-zA-Z0-9_.+/*?\[\]-]{1,240}", path):
                    raise ValueError
                parts = path.split("/")
                if any(not part or part.startswith(".") for part in parts):
                    raise ValueError
                if key == "edit" and not allowed_path(re.sub(r"[?*\[\]]", "x", path)):
                    raise ValueError
                if key == "context" and any(symbol in path for symbol in "*?["):
                    raise ValueError
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/:-]*(?:@sha256:[0-9a-f]{64})?", value["image"]):
            raise ValueError
        for key in ("setup", "focused", "full", *(["controls"] if "controls" in value else [])):
            if not isinstance(value[key], list) or not (int(key != "setup") <= len(value[key]) <= 8):
                raise ValueError
            for command in value[key]:
                if not isinstance(command, list) or not 1 <= len(command) <= 30:
                    raise ValueError
                if any(not isinstance(arg, str) or not arg.isprintable() or len(arg) > 300 for arg in command):
                    raise ValueError
                if not command[0] or command[0].startswith("-"):
                    raise ValueError
    except (AttributeError, OSError, TypeError, ValueError) as exc:
        raise Refusal("Invalid goose/project.yml. See the configuration schema in goose/README.md.") from exc
    check_visibility(os.environ.get("GOOSE_PRIVATE") == "true", value["agent"])
    return value


class BaseTree:
    def __init__(self, repo):
        self.repo = repo
        self.sha = git(repo, "rev-parse", "HEAD").decode().strip()
        if not SHA.fullmatch(self.sha):
            raise Refusal("Expected a GitHub-compatible SHA-1 base commit.")
        self.entries = {}
        listing = git(repo, "ls-tree", "-rz", "--full-tree", self.sha)
        for entry in listing.split(b"\0")[:-1]:
            metadata, path = entry.split(b"\t", 1)
            mode, _, oid = metadata.decode().split()
            self.entries[path.decode()] = (mode, oid)

    def text(self, path):
        entry = self.entries.get(path)
        if entry is None:
            return None
        mode, oid = entry
        if mode != "100644" or int(git(self.repo, "cat-file", "-s", oid)) > MAX_FILE:
            raise Refusal(f"Path is not a supported regular text file: {path}")
        data = git(self.repo, "cat-file", "blob", oid)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise Refusal(f"Path is not valid UTF-8: {path}") from exc
        if "\0" in text:
            raise Refusal(f"Path is binary: {path}")
        return text

    def validate(self, candidate, settings):
        if not isinstance(candidate, dict) or not 1 <= len(candidate) <= MAX_FILES:
            raise Refusal("Candidate must change between one and six files.")
        for path, content in candidate.items():
            if (
                not allowed_path(path)
                or not matches(path, settings["edit"])
                or (settings.get("read") and not matches(path, settings["read"]))
            ):
                raise Refusal("Candidate includes a protected or out-of-scope path.")
            parts = path.split("/")
            if any(
                "/".join(parts[:i]) in self.entries or "/".join(parts[:i]) in candidate for i in range(1, len(parts))
            ) or any(existing.startswith(path + "/") for existing in self.entries):
                raise Refusal("Candidate conflicts with a tracked path.")
            if content is not None and (
                not isinstance(content, str)
                or len(content.encode()) > MAX_FILE
                or any(ord(char) < 32 and char not in "\t\n\r" for char in content)
                or SECRET.search(content)
            ):
                raise Refusal("Candidate includes unsupported text or apparent credentials.")
            if self.text(path) == content:
                raise Refusal("Candidate includes a no-op.")


def api(path, method="GET", data=None):
    timeout = 30
    if outcome.publish_deadline is not None:
        timeout = min(timeout, outcome.publish_deadline - time.monotonic())
        if timeout <= 0:
            raise Refusal("Publication deadline reached. Inspect the recorded effects.")
    command = ["gh", "api", "--hostname", "github.com", "--method", method, path]
    if data is not None:
        command += ["--input", "-"]
    try:
        process = subprocess.run(
            command,
            input=json.dumps(data) if data is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise TransientError("GitHub API request timed out") from None
    if process.returncode:
        if re.search(r"HTTP (?:429|50[0234])\b|connection reset|connection timed out", process.stderr, re.I):
            raise TransientError("GitHub API unavailable or rate limited", delay=20)
        raise Refusal(f"GitHub {method} request failed for {path} (exit {process.returncode}).")
    return json.loads(process.stdout)


def candidate_id(base, files):
    return hashlib.sha256(json.dumps([base, files], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check_names(settings):
    return {f"{key} {i}" for key in ("focused", "full", "controls") for i in range(1, len(settings.get(key, [])) + 1)}


def result_manifest(data, tree, settings):
    if not isinstance(data, dict) or data.keys() != {"base", "files", "outcome", "history", "task", "summary"}:
        raise Refusal("Invalid candidate artifact.")
    if data["base"] != tree.sha or data["outcome"] not in ("passed", "tests_failing"):
        raise Refusal("Candidate result or tested base mismatch.")
    if text_error(data["task"]):
        raise Refusal("Invalid task text in the candidate artifact.")
    summary = data["summary"]
    if (
        not isinstance(summary, list)
        or len(summary) > MAX_NOTES
        or any(
            not isinstance(note, str)
            or not note.strip()
            or not note.isprintable()
            or len(note) > 280
            or SECRET.search(note)
            for note in summary
        )
    ):
        raise Refusal("Invalid plan summary in the candidate artifact.")
    tree.validate(data["files"], settings)
    names = check_names(settings)
    history = data["history"]
    if not isinstance(history, list) or not 1 <= len(history) <= 3:
        raise Refusal("Invalid attempt history.")
    for number, entry in enumerate(history, 1):
        if not isinstance(entry, dict) or entry.keys() - {"digest", "contrast"} != {"attempt", "review", "checks"}:
            raise Refusal("Invalid attempt record.")
        if entry["attempt"] != number or entry["review"] not in ("ok", "revise", "invalid"):
            raise Refusal("Invalid attempt status.")
        checks = entry["checks"]
        if (
            not isinstance(checks, dict)
            or not checks.keys() <= names
            or any(status not in ("passed", "failed") for status in checks.values())
        ):
            raise Refusal("Invalid check history.")
        if entry["review"] != "invalid" and checks.keys() != names:
            raise Refusal("An attempt is missing project checks.")
    final = history[-1]
    if "digest" in final and final["digest"] != candidate_id(tree.sha, data["files"]):
        raise Refusal("Verification belongs to a different candidate.")
    failed = [name for name, result in final["checks"].items() if result == "failed"]
    if final["review"] != "ok" or bool(failed) != (data["outcome"] == "tests_failing"):
        raise Refusal("Final candidate was not reviewed and tested for its reported outcome.")
    if failed and len(history) != 3:
        raise Refusal("Failing candidates require all three attempts.")
    return failed


def headline(task):
    """The task's first line, as a bounded single-line PR title."""
    line = next((line for line in task.splitlines() if line.strip()), "")
    line = " ".join(line.lstrip("#>*- ").split()) or "maintenance task"
    return line if len(line) <= 72 else line[:71].rstrip() + "…"


def quoted(text):
    # An indented block renders literally: no mentions, links or HTML, and nothing can close it early.
    return "\n".join("    " + line for line in text.splitlines())


def publish(tree, data, failed, delivery=None):
    effects = delivery["effects"] if delivery else {k: {} for k in ("commit", "branch", "draft")}
    repository = os.environ["GITHUB_REPOSITORY"]
    run = os.environ["GITHUB_RUN_ID"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) or not run.isdecimal():
        raise Refusal("Invalid GitHub run identity.")
    root = f"repos/{repository}"
    repo = api(root)
    if repo["private"]:
        check_visibility(True, config()["agent"])
    if repo["full_name"].lower() != repository.lower():
        raise Refusal("Publishing is restricted to the dispatched repository.")
    default = repo["default_branch"]
    branch = f"goose/run-{run}"
    if default.startswith("goose/run-"):
        raise Refusal("The bot branch namespace cannot be the default branch.")
    owner = repository.split("/")[0]
    head_filter = quote(f"{owner}:{branch}", safe="")

    def matching_prs():
        return api(f"{root}/pulls?state=all&head={head_filter}&per_page=2")

    existing = matching_prs()
    if len(existing) > 1:
        raise Refusal("Unexpected pull requests for this run branch.")

    def current_base():
        sha = api(f"{root}/git/ref/heads/{quote(default, safe='/')}")["object"]["sha"]
        if delivery:
            delivery["observed_base"] = sha
        return sha

    if current_base() != tree.sha:
        raise Refusal("The default branch moved. Dispatch a new run to test its current base.")
    run_link = f"https://github.com/{repository}/actions/runs/{run}"
    candidate_digest = hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    history = [
        f"- Attempt {record['attempt']}: review {record['review']}. "
        + ", ".join(f"{name} {result}" for name, result in record["checks"].items())
        for record in data["history"]
    ]
    summary = f"Failing checks: {', '.join(failed)}." if failed else "All configured project checks passed."
    title = f"{'Tests failing' if failed else 'Goose'}: {headline(data['task'])}"
    body = "\n".join(
        [
            summary,
            "",
            "## Task",
            "",
            quoted(data["task"][:4000] + (" [truncated]" if len(data["task"]) > 4000 else "")),
            "",
            "Project checks and independent code review cover the tested commit. "
            "Acceptance and compatibility beyond those checks require human review.",
            "",
            "## Plan and review notes",
            "",
            quoted("\n".join(f"- {note}" for note in data["summary"]) or "No notes were recorded."),
            "",
            "## Verification",
            "",
            f"Tested base: `{tree.sha}`.",
            f"Tested candidate: `{candidate_digest}`.",
            f"[Task and run logs]({run_link})",
            "",
            *history,
            "",
            "Generated by Goose. Review the change and its exact tested base before merging.",
        ]
    )

    expected = tree.entries.copy()
    for path, value in data["files"].items():
        if value is None:
            del expected[path]
        else:
            content = value.encode()
            blob = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
            expected[path] = ("100644", blob)

    def verify_tree(sha):
        result = api(f"{root}/git/trees/{sha}?recursive=1")
        if result["truncated"]:
            raise Refusal("GitHub did not return a complete candidate tree for verification.")
        actual = {item["path"]: (item["mode"], item["sha"]) for item in result["tree"] if item["type"] != "tree"}
        if expected != actual:
            raise Refusal("GitHub's candidate tree differs from the tested bytes.")

    message = f"Goose maintenance task (run {run})"

    def read_ref():
        refs = api(f"{root}/git/matching-refs/heads/{branch}")
        return next((i["object"]["sha"] for i in refs if i["ref"] == f"refs/heads/{branch}"), None)

    def confirm_commit(sha):
        if not SHA.fullmatch(sha):
            raise Refusal("Unrecognized commit identity.")
        commit = api(f"{root}/git/commits/{sha}")
        if commit["message"] != message or [item["sha"] for item in commit["parents"]] != [tree.sha]:
            raise Refusal("The existing run branch does not contain this tested candidate.")
        verify_tree(commit["tree"]["sha"])
        effects["commit"].update(state="confirmed", id=sha)

    commit_sha = read_ref()
    existed = bool(commit_sha)
    if existed:
        confirm_commit(commit_sha)
        effects["commit"]["existing"] = True
    elif existing:
        raise Refusal("The existing pull request has no matching run branch.")
    else:
        parent = api(f"{root}/git/commits/{tree.sha}")
        entries = [
            (
                {"path": path, "mode": "100644", "type": "blob", "sha": None}
                if value is None
                else {"path": path, "mode": "100644", "type": "blob", "content": value}
            )
            for path, value in sorted(data["files"].items())
        ]
        target = api(f"{root}/git/trees", "POST", {"base_tree": parent["tree"]["sha"], "tree": entries})["sha"]
        if target == parent["tree"]["sha"]:
            raise Refusal("The candidate tree is empty.")
        verify_tree(target)
        if current_base() != tree.sha:
            raise Refusal("The default branch moved before publication. Dispatch a new run.")
        effects["commit"]["state"] = "unknown"
        try:
            commit = api(f"{root}/git/commits", "POST", {"message": message, "tree": target, "parents": [tree.sha]})
            commit_sha = commit["sha"]
        except (TransientError, Refusal, ValueError, KeyError, TypeError):
            # An unattached commit cannot be located reliably by message.
            commit_sha = read_ref()
            if not commit_sha:
                raise Refusal("Commit delivery unknown. No additional writes attempted.") from None
            existed = True
        confirm_commit(commit_sha)
        if not existed:
            effects["branch"]["state"] = "unknown"
            try:
                api(f"{root}/git/refs", "POST", {"ref": f"refs/heads/{branch}", "sha": commit_sha})
            except (TransientError, Refusal, ValueError):
                pass  # The read below is the authority.

    if read_ref() != commit_sha:
        raise Refusal("Branch delivery unknown or different from the verified commit.")
    effects["branch"].update(state="confirmed", id=commit_sha, ref=branch, existing=existed)
    if current_base() != tree.sha:
        raise Refusal("The default branch moved before PR creation. Dispatch a new run.")
    if not existing:
        existing = matching_prs()
    effects["draft"]["state"] = "unknown"
    if not existing:
        try:
            api(f"{root}/pulls", "POST", {"head": branch, "base": default, "title": title, "body": body, "draft": True})
        except (TransientError, Refusal, ValueError):
            pass
    matches = matching_prs()
    if len(matches) != 1:
        raise Refusal("Draft delivery unknown. Inspect the run branch before retrying.")
    pr = matches[0]
    match = re.fullmatch(re.escape(f"https://github.com/{repository}/pull/") + r"([1-9][0-9]*)", pr["html_url"])
    if not match:
        raise Refusal("Unexpected draft link.")
    effects["draft"].update(id=match[1], existing=bool(existing), state="blocked")
    if (
        pr["draft"] is not True
        or pr["state"] != "open"
        or pr["head"]["repo"]["full_name"].lower() != repository.lower()
        or pr["head"]["ref"] != branch
        or pr["head"]["sha"] != commit_sha
        or pr["base"]["repo"]["full_name"].lower() != repository.lower()
        or pr["base"]["ref"] != default
        or pr["title"] != title
        or pr["body"] != body
    ):
        raise Refusal("GitHub pull request does not match the run, candidate, or test verdict.")
    if delivery:
        delivery["observed_base"] = pr["base"]["sha"]
    if pr["base"]["sha"] != tree.sha or current_base() != tree.sha or read_ref() != commit_sha:
        raise Refusal("The base or head moved during PR creation. Inspect the recorded draft.")
    effects["draft"]["state"] = "confirmed"
    print(f"Goose draft: {pr['html_url']}")


def main():
    outcome.publish_deadline = time.monotonic() + 200
    base, artifact, expected = sys.argv[1:]
    source = Path(artifact).with_name("goose-work.json")
    if source.stat().st_size > outcome.LIMIT:
        raise Refusal("Oversized work evidence.")
    work = outcome.validate_work(json.loads(source.read_bytes()), outcome.current())
    if not work["expected"] or work["digest"] != expected or work["pr"] != os.getenv("GOOSE_PR", ""):
        raise Refusal("Publication does not match work evidence.")
    delivery = outcome.delivery_record(work)
    try:
        if Path(artifact).stat().st_size > MAX_FILE * (MAX_FILES + 4):
            raise Refusal("Candidate artifact exceeds its size limit.")
        payload = Path(artifact).read_bytes()
        if hashlib.sha256(payload).hexdigest() != expected:
            raise Refusal("Candidate digest differs from the tested artifact.")
        tree = BaseTree(base)
        data = json.loads(payload)
        candidate = data.get("candidate") if os.environ.get("GOOSE_PR") else data
        if candidate and candidate["history"][-1].get("digest") != candidate_id(tree.sha, candidate["files"]):
            raise Refusal("Missing or stale candidate verification.")
        if work["base"] != tree.sha or work["expected"] != outcome.describe(data, work["pr"]):
            raise Refusal("Publication target mismatch.")
        if work["pr"]:
            from goose.runner.update import publish_review

            publish_review(tree, data, delivery)
            failed = bool(data["outstanding"])
        else:
            failed = bool(result_manifest(data, tree, config()))
            if failed != (work["verification"] == "failed"):
                raise Refusal("Inconsistent verification status.")
            publish(tree, data, failed, delivery)
            emit(
                "publish",
                "failed" if failed else "succeeded",
                "Tests failing draft published" if failed else "Reviewed draft published",
                [("Test verdict", data["outcome"].replace("_", " "))],
            )
        delivery["complete"] = True
    except BaseException as error:
        if any(e["state"] == "unknown" for e in delivery["effects"].values()):
            delivery["error"] = "write unconfirmed"
        elif "changed" in str(error) or "moved" in str(error):
            delivery["error"] = "remote state changed"
        else:
            delivery["error"] = "validation or API failure"
        try:
            outcome.save(delivery, work, failed=True)
            emit("publish", "failed", "Publication incomplete. Inspect receipts before retrying.")
        except Exception:
            print("Goose error: delivery summary unavailable.")
        raise
    outcome.save(delivery, work, failed=failed)
    if work["pr"] and failed:
        raise Refusal("Outstanding review requests require human input or repair.")


if __name__ == "__main__":
    try:
        main()
    except (Refusal, TransientError, OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Goose error: {error}") from None
