"""Workspace tools for the implement and repair agent sessions, served over MCP stdio.

The agent can browse files, edit within scope and delete files created during this run.
Targeted and focused checks use the same container isolation as verification.

Run by a harness as: python3 -B goose/runner/tools.py '<json settings>'
"""

import difflib
import fnmatch
import json
import uuid
import os
import re
import sys
import time

from pathlib import Path

if __name__ == "__main__":
    # Started by path from a harness: make the goose package importable from the runner checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from goose.runner.pipeline import MalformedObservations, run_check, syntax_check  # noqa: E402
from goose.runner.progress import SECRET, emit, readable_path, safe_text  # noqa: E402
from goose.runner.publish import MAX_FILE, MAX_FILES, allowed_path, config, matches  # noqa: E402

NAMES = ("list_files", "search", "read_file", "replace_in_file", "create_file", "delete_file", "run_tests")
READ_TOOLS = ("list_files", "search", "read_file")
MAX_TEST_RUNS = 6
# ponytail: a fixed gap between tool replies keeps one agent session under free-tier request limits (about 15/min).
PACE_SECONDS = 4
TOOLS = [
    {
        "name": "list_files",
        "description": "List repository files matching a glob such as 'src/**/*.py'. At most 200 paths.",
        "inputSchema": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]},
    },
    {
        "name": "search",
        "description": "Find lines containing exact text. Optional glob limits the files. At most 60 matches.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}, "glob": {"type": "string"}},
            "required": ["text"],
        },
    },
    {
        "name": "read_file",
        "description": "Read a file with line numbers, up to 300 lines from start_line (default 1).",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "start_line": {"type": "integer"}},
            "required": ["path"],
        },
    },
    {
        "name": "replace_in_file",
        "description": (
            "Replace exact text that occurs once in a file. Copy old from read_file output without the line-number "
            "prefixes, keeping indentation. Returns the edited region and a syntax check for Python files."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}},
            "required": ["path", "old", "new"],
        },
    },
    {
        "name": "create_file",
        "description": "Create a new file inside the edit scope, or rewrite a file you created earlier in this run.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    {
        "name": "delete_file",
        "description": "Remove a file created earlier in this run within your current write grant.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
    },
    {
        "name": "run_tests",
        "description": (
            "Run tests on the current files in an isolated container. With paths (test files, optionally "
            "'file::test_name'), runs just those; without paths, runs the project's focused checks. "
            f"At most {MAX_TEST_RUNS} runs per session."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"paths": {"type": "array", "items": {"type": "string"}, "maxItems": 10}},
        },
    },
]


class ToolError(Exception):
    """A refused or failed tool call. The message goes back to the model."""


def numbered(lines, start):
    return "".join(f"{number}: {line[:400]}" for number, line in enumerate(lines, start))


class Workspace:
    def __init__(self, settings):
        self.root = Path(settings["root"]).resolve()
        self.state = Path(settings["state"])
        self.stage = settings["stage"]
        self.actor = settings.get("actor") or settings.get("owner") or self.stage
        self.image = settings["image"]
        self.read_only = settings.get("read_only", False)
        self.permitted = set(settings.get("tools", READ_TOOLS if self.read_only else NAMES))
        self.project = config()
        self.scope = self.project.get("read")
        self.owner = settings.get("owner")
        self.readable = set(settings.get("read", []))
        self.restricted = "write" in settings
        self.assigned = set(settings.get("write", []))
        if self.owner:
            from goose.runner.swarm import configuration

            self.test_paths = configuration()["test_paths"]
        saved = json.loads(self.state.read_text()) if self.state.exists() else {}
        self.opened = saved.get("opened", [])
        self.changed = saved.get("changed", [])
        self.created = saved.get("created", [])
        self.actions = saved.get("actions", [])[-200:]
        self.test_runs = 0

    def resolve(self, path):
        if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
            raise ToolError("Use a repository-relative path such as src/module.py.")
        parts = path.split("/")
        if any(part in ("", ".", "..") or part.startswith(".") for part in parts):
            raise ToolError(f"{path} is not available: hidden or relative path parts are not allowed.")
        if not readable_path(path) or (self.scope and not matches(path, self.scope)):
            raise ToolError("Protected path is not available.")
        if self.owner and path not in self.readable | self.assigned:
            raise ToolError("Outside the assigned read set.")
        target = self.root / path
        if target.resolve() != target:
            raise ToolError(f"{path} is outside the repository.")
        return target

    def text(self, path):
        target = self.resolve(path)
        if not target.is_file():
            raise ToolError(f"{path} does not exist. Use list_files or search to find the right path.")
        if target.stat().st_size > MAX_FILE:
            raise ToolError(f"{path} is too large to read.")
        try:
            text = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ToolError(f"{path} is not a UTF-8 text file.") from None
        if "\0" in text:
            raise ToolError("Binary files cannot be read.")
        if SECRET.search(text):
            raise ToolError(f"{path} appears to contain credentials and is not shown.")
        return text

    def files(self):
        for path in sorted(self.root.rglob("*")):
            relative = path.relative_to(self.root).as_posix()
            if (
                path.is_file()
                and not path.is_symlink()
                and readable_path(relative)
                and (not self.scope or matches(relative, self.scope))
            ):
                if not self.owner or relative in self.readable | self.assigned:
                    yield relative

    def writable(self, path):
        if self.read_only:
            raise ToolError("Read-only stage.")
        if not allowed_path(path) or not matches(path, self.project["edit"]):
            raise ToolError(f"{path} is outside the edit scope {self.project['edit']} or is a protected file.")
        if self.owner:
            from goose.runner.swarm import owner

            if path not in self.assigned or owner(path, self.test_paths) != self.owner:
                raise ToolError(
                    "Another specialist owns this path. Do not retry. Finish only your assignment and return."
                )
        if self.restricted and path not in self.assigned:
            raise ToolError("Outside the approved work plan. Request clarification if a different file is needed.")
        if path not in self.changed and len(self.changed) >= MAX_FILES:
            raise ToolError(f"A candidate may change at most {MAX_FILES} files: {', '.join(self.changed)}.")

    def save(self, path, text):
        if len(text.encode()) > MAX_FILE or SECRET.search(text) or "\0" in text:
            raise ToolError("The new content is too large, binary or contains apparent credentials.")
        target = self.resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        if path not in self.changed:
            self.changed.append(path)
        self.persist()
        try:
            syntax_check({path: text})
        except MalformedObservations as error:
            return f"Syntax check FAILED: {error}"
        return "Syntax check passed." if path.endswith(".py") else ""

    def persist(self):
        state = {
            "opened": self.opened,
            "changed": self.changed,
            "created": self.created,
            "actions": self.actions[-200:],
        }
        self.state.write_text(json.dumps(state))

    def list_files(self, pattern):
        found = [path for path in self.files() if matches(path, [pattern]) or fnmatch.fnmatchcase(path, pattern)]
        more = f"\n... {len(found) - 200} more" if len(found) > 200 else ""
        return "\n".join(found[:200]) + more or f"No files match {pattern}."

    def search(self, text, glob="*"):
        if not text:
            raise ToolError("Give the exact text to search for.")
        hits = []
        for path in self.files():
            if glob not in ("*", "") and not (matches(path, [glob]) or fnmatch.fnmatchcase(path, glob)):
                continue
            try:
                lines = self.text(path).splitlines()
            except ToolError:
                continue
            hits += [f"{path}:{number}: {line.strip()[:200]}" for number, line in enumerate(lines, 1) if text in line]
            if len(hits) >= 60:
                break
        return "\n".join(hits[:60]) or f"No line contains {text!r}."

    def read_file(self, path, start_line=1):
        lines = self.text(path).splitlines(keepends=True)
        if path not in self.opened:
            self.opened.append(path)
        start = max(1, int(start_line))
        chunk = lines[start - 1 : start - 1 + 300]
        tail = (
            f"\n[{path} has {len(lines)} lines; continue with start_line={start + 300}]"
            if len(lines) > start + 299
            else ""
        )
        return numbered(chunk, start) + tail if chunk else f"{path} has {len(lines)} lines."

    def replace_in_file(self, path, old, new):
        self.writable(path)
        text = self.text(path)
        if not old or old == new:
            raise ToolError("old must be non-empty text that differs from new.")
        count = text.count(old)
        if count != 1:
            hint = ""
            if count == 0:
                first = old.strip().splitlines()[0].strip() if old.strip() else ""
                lines = text.splitlines()
                close = difflib.get_close_matches(first, [line.strip() for line in lines], n=1, cutoff=0.6)
                if close:
                    number = next(i for i, line in enumerate(lines, 1) if line.strip() == close[0])
                    hint = (
                        f" The closest line is {number}: {lines[number - 1]!r}. Read that region and copy it exactly."
                    )
            raise ToolError(f"old occurs {count} times in {path}; it must occur exactly once.{hint}")
        updated = text.replace(old, new, 1)
        check = self.save(path, updated)
        first = text[: text.index(old)].count("\n") + 1
        last = first + new.count("\n")
        lines = updated.splitlines(keepends=True)
        region = numbered(lines[max(0, first - 4) : last + 3], max(1, first - 3))
        return f"Replaced lines {first}-{last} of {path}.\n{region}\n{check}".strip()

    def create_file(self, path, content):
        self.writable(path)
        if self.resolve(path).exists() and path not in self.created:
            raise ToolError(f"{path} already exists. Use replace_in_file to change it.")
        if path not in self.created:
            self.created.append(path)
        return f"Wrote {path}. " + self.save(path, content)

    def delete_file(self, path):
        if path not in self.created or not self.resolve(path).is_file():
            raise ToolError(f"Only files created in this run can be deleted: {', '.join(self.created) or 'none'}.")
        self.writable(path)
        self.resolve(path).unlink()
        self.created.remove(path)
        self.changed.remove(path)
        self.persist()
        return f"Deleted {path}."

    def run_tests(self, paths=None):
        if self.read_only:
            raise ToolError("Read-only stage.")
        if self.owner:
            raise ToolError("Only the runner can execute checks on integrated work.")
        if self.test_runs >= MAX_TEST_RUNS:
            raise ToolError("The test budget for this session is used up. Finish with your summary.")
        commands = self.project["focused"]
        if paths:
            if not self.project.get("targeted"):
                raise ToolError("This project only has focused checks. Call run_tests without paths.")
            if not isinstance(paths, list) or len(paths) > 10:
                raise ToolError("paths must be a list of at most 10 test files.")
            for item in paths:
                file, _, node = str(item).partition("::")
                if file.startswith(("-", "@")) or node and not re.fullmatch(r"[\w\[\].:-]{1,200}", node):
                    raise ToolError(f"{item} is not a test file or file::test_name.")
                self.text(file)  # must be a readable file in the workspace
            commands = [self.project["targeted"] + list(paths)]
        self.test_runs += 1
        report = []
        for index, command in enumerate(commands, 1):
            label = "targeted" if paths else f"focused {index}"
            verdict, details = run_check(self.image, self.root, command, label, echo=False)
            report.append(f"{label} ({' '.join(command)[-200:]}): {verdict.upper()}")
            if verdict == "failed":
                report.append("\n".join(details.splitlines()[-60:]))
        report.append(f"Test calls remaining in this session: {MAX_TEST_RUNS - self.test_runs}.")
        return "\n".join(report)

    def call(self, name, arguments):
        if not isinstance(name, str) or name not in self.permitted:
            raise ToolError("Tool not granted to this stage.")
        if self.read_only and name not in READ_TOOLS:
            raise ToolError("Read-only stage.")
        if name not in NAMES:
            raise ToolError(f"Unknown tool {name}.")
        if not isinstance(arguments, dict):
            raise ToolError("Arguments must be an object.")
        try:
            shape = next(tool["inputSchema"] for tool in TOOLS if tool["name"] == name)
            for key, value in arguments.items():
                kind = shape["properties"][key]["type"]
                if type(value) is not {"integer": int, "string": str, "array": list}[kind]:
                    raise ToolError("Invalid tool argument type.")
                if isinstance(value, list) and not all(isinstance(x, str) for x in value):
                    raise ToolError("Invalid path list.")
            if arguments.get("start_line", 1) < 1:
                raise ToolError("Line numbers start at one.")
            if name in ("list_files", "search") and any(len(value) > 1000 for value in arguments.values()):
                raise ToolError("Search arguments exceed the supported length.")
            return getattr(self, name)(**arguments)
        except (TypeError, KeyError):
            raise ToolError(f"Invalid arguments for {name}. See its input schema.") from None


def refusal_reason(message):
    """Only fixed labels cross into events. Tool errors can include excerpts or arguments."""
    for prefix, reason in (
        ("old occurs 0 times in ", "text not found"),
        ("old occurs ", "multiple matches"),
        ("old must be ", "empty or unchanged replacement"),
        ("Outside the assigned read set.", "read outside assignment"),
        ("Another specialist owns", "write outside assignment"),
        ("The test budget", "test budget exhausted"),
        ("Only the runner can execute", "tests reserved for integration"),
        ("A candidate may change", "file limit reached"),
        ("Invalid arguments", "invalid tool arguments"),
    ):
        if message.startswith(prefix):
            return "refused · " + reason
    return "refused"


def summary(name, arguments, result, failed):
    if failed:
        verb = name if name in NAMES else "tool"
        return f"{verb} : {refusal_reason(result)}"
    target = arguments.get("path") or ""
    if name in READ_TOOLS:
        location = arguments.get("path") if name == "read_file" else ""
        location = location if readable_path(location) else ""
        return safe_text(f"{name} {location}: {'refused' if failed else 'ok'}", 250)
    outcome = result.splitlines()[0][:160] if result else "done"
    if name == "run_tests" and not failed:
        outcome = ", ".join(
            line.split(" (")[0] + ": " + line.rsplit(": ", 1)[-1]
            for line in result.splitlines()
            if line.startswith(("focused ", "targeted "))
        )[:200]
    return safe_text(f"{name} {str(target)[:80]}: {outcome}", 400)


def serve(workspace, stdin, stdout):
    last = 0.0
    for line in stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict) or "id" not in message:
            continue  # notifications need no reply
        method, params = message.get("method"), message.get("params") or {}
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        if not isinstance(params, dict):
            reply["error"] = {"code": -32602, "message": "Expected an object."}
        elif method == "initialize":
            reply["result"] = {
                "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "goose-workspace", "version": "1"},
            }
        elif method == "tools/list":
            reply["result"] = {
                "tools": [
                    t
                    for t in TOOLS
                    if t["name"] in workspace.permitted
                    and (not workspace.read_only or t["name"] in READ_TOOLS)
                    and (not workspace.owner or t["name"] != "run_tests")
                ]
            }
        elif method == "ping":
            reply["result"] = {}
        elif method == "tools/call":
            name, arguments = params.get("name"), params.get("arguments", {})
            if not isinstance(name, str) or name not in NAMES:
                name = "unknown"
            time.sleep(max(0.0, last + PACE_SECONDS - time.monotonic()))
            try:
                state = "success"
                operation = name
                if name == "create_file" and isinstance(arguments, dict) and arguments.get("path") in workspace.created:
                    operation = "replace_in_file"
                result, failed = workspace.call(name, arguments), False
            except ToolError as error:
                state = "failed" if str(error).startswith("old occurs") else "refused"
                result, failed = str(error), True
            except Exception as error:  # a tool bug or check failure must not kill the session
                state = "failed"
                result, failed = f"{name} failed: {safe_text(error, 300)}", True
            last = time.monotonic()
            note = summary(name, arguments if isinstance(arguments, dict) else {}, result, failed)
            workspace.actions.append(note)
            workspace.persist()
            emit(
                workspace.stage,
                "active",
                note,
                activity=dict(
                    id=uuid.uuid4().hex, actor=workspace.actor, operation=operation if not failed else name, state=state
                ),
            )
            reply["result"] = {"content": [{"type": "text", "text": safe_text(result, 60_000)}], "isError": failed}
        else:
            reply["error"] = {"code": -32601, "message": f"Unknown method {method}"}
        stdout.write(json.dumps(reply) + "\n")
        stdout.flush()


def main():
    settings = json.loads(sys.argv[1])
    if settings.get("events"):
        os.environ["GOOSE_EVENTS"] = settings["events"]
    # The protocol owns the real stdout. Anything else printed (check logs) goes to stderr.
    protocol = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    serve(Workspace(settings), sys.stdin, protocol)


if __name__ == "__main__":
    main()
