"""One-off redacted probe. Print only predefined categories, HTTP codes, and counts."""

import json
import os
import re
import subprocess
import sys
import tempfile

from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pipeline import InvalidAnswer, answer, provider_error

MODEL = "gemini-3.1-flash-lite"
GOOGLE = "https://generativelanguage.googleapis.com"
PAYLOAD = {
    "contents": [{"role": "user", "parts": [{"text": "Reply with OK."}]}],
    "generationConfig": {"maxOutputTokens": 32},
}
STATUSES = {
    "INVALID_ARGUMENT",
    "FAILED_PRECONDITION",
    "UNAUTHENTICATED",
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "RESOURCE_EXHAUSTED",
    "INTERNAL",
    "UNAVAILABLE",
    "DEADLINE_EXCEEDED",
}
REASONS = {
    "API_KEY_INVALID",
    "API_KEY_EXPIRED",
    "API_KEY_SERVICE_BLOCKED",
    "SERVICE_DISABLED",
    "RATE_LIMIT_EXCEEDED",
    "QUOTA_EXCEEDED",
    "BILLING_DISABLED",
    "MODEL_NOT_FOUND",
    "MODEL_OVERLOADED",
    "BACKEND_ERROR",
    "CONSUMER_SUSPENDED",
    "CONSUMER_INVALID",
}
MESSAGES = (
    (r"high demand|overload|insufficient capacity", "model demand or capacity"),
    (r"quota|rate limit", "quota or rate limit"),
    (r"not available in your (country|region|location)|user location", "region availability"),
    (r"api key not valid|invalid api key", "invalid API key"),
    (r"billing", "billing prerequisite"),
    (r"input token|context length|too long", "input length"),
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, status, headers, newurl):
        return None


def redacted_error(raw):
    try:
        error = json.loads(raw).get("error", {})
        status = error.get("status")
        reason = next((d.get("reason") for d in error.get("details", []) if d.get("reason") in REASONS), None)
        message = error.get("message", "")
        category = next((label for pattern, label in MESSAGES if re.search(pattern, message, re.I)), "unspecified")
        return status if status in STATUSES else "unrecognized", reason or "unreported", category
    except (AttributeError, TypeError, ValueError):
        return "unrecognized", "unreported", "unspecified"


def direct(key):
    payload = json.dumps(PAYLOAD, separators=(",", ":")).encode()
    print(f"Goose check: direct probe model={MODEL} request_bytes={len(payload)} max_output_tokens=32", flush=True)
    request = Request(
        f"{GOOGLE}/v1beta/models/{MODEL}:streamGenerateContent?alt=sse",
        data=payload,
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    healthy = False
    try:
        with build_opener(NoRedirect).open(request, timeout=35) as response:
            code = response.status
            usage = {}
            terminal = False
            for line in response.read(65536).splitlines():
                if line.startswith(b"data: "):
                    record = json.loads(line[6:])
                    raw_usage = record.get("usageMetadata", {})
                    usage.update(
                        {
                            field: raw_usage[field]
                            for field in (
                                "promptTokenCount",
                                "candidatesTokenCount",
                                "thoughtsTokenCount",
                                "totalTokenCount",
                            )
                            if type(raw_usage.get(field)) is int
                        }
                    )
                    terminal |= any(
                        candidate.get("finishReason") == "STOP" for candidate in record.get("candidates", [])
                    )
            healthy = code == 200 and terminal
            print(f"Goose outcome: direct HTTP {code} completed={healthy} usage={json.dumps(usage, sort_keys=True)}")
    except HTTPError as err:
        status, reason, category = redacted_error(err.read(32768))
        print(f"Goose outcome: direct HTTP {err.code} status={status} reason={reason} category={category}")
        retry_after = err.headers.get("Retry-After", "")
        if re.fullmatch(r"[0-9]{1,5}", retry_after):
            print(f"Goose check: direct retry_after_seconds={retry_after}")
    except (URLError, TimeoutError, OSError):
        print("Goose outcome: direct transport error or timeout")
    except (AttributeError, TypeError, ValueError):
        print("Goose outcome: direct response did not contain a valid completed stream")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
        print(f"healthy={'true' if healthy else 'false'}", file=out)
    if not healthy:
        print("Goose outcome: minimal Goose probe skipped after direct failure")


def goose(key):
    temp = Path(os.environ["RUNNER_TEMP"])
    with tempfile.TemporaryDirectory(dir=temp, prefix="gemini-probe-") as directory:
        root = Path(directory)
        recipe = root / "recipe.json"
        recipe.write_text(
            json.dumps(
                {
                    "version": "1.0.0",
                    "title": "Gemini probe",
                    "description": "Fixed connectivity diagnostic",
                    "prompt": "Reply with OK.",
                    "extensions": [],
                }
            )
        )
        state = root / "state"
        env = {name: os.environ[name] for name in ("PATH", "HOME")}
        env.update(
            GOOGLE_API_KEY=key,
            GOOSE_PROVIDER="google",
            GOOSE_MODEL=MODEL,
            GOOSE_MODE="auto",
            GOOSE_MAX_TOKENS="1000",
            GOOSE_DISABLE_SESSION_NAMING="true",
            GOOSE_DISABLE_KEYRING="true",
            XDG_CONFIG_HOME=str(root / "config"),
            XDG_DATA_HOME=str(root / "data"),
            XDG_STATE_HOME=str(state),
        )
        try:
            run = subprocess.run(
                [
                    str(temp / "goose-bin/goose"),
                    "run",
                    "--recipe",
                    str(recipe),
                    "--no-session",
                    "--quiet",
                    "--output-format",
                    "json",
                    "--max-turns",
                    "1",
                ],
                env=env,
                cwd=root,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=80,
                check=False,
            )
        except subprocess.TimeoutExpired:
            print("Goose outcome: minimal CLI timed out")
            return
        if run.returncode == 0:
            try:
                healthy = answer(run.stdout) == "OK"
            except (KeyError, TypeError, ValueError, InvalidAnswer):
                # The production parser expects an answer encoded as JSON.
                try:
                    healthy = json.loads(run.stdout).get("metadata", {}).get("status") == "completed"
                except (AttributeError, TypeError, ValueError):
                    healthy = False
            if healthy:
                print("Goose outcome: minimal CLI returned a completed transcript")
                return
        failure = provider_error(run.stderr, state) or "incomplete transcript or CLI failure"
        print(f"Goose outcome: minimal CLI exit={run.returncode} category={failure}")


if __name__ == "__main__":
    secret = os.environ.pop("GOOGLE_API_KEY", "")
    if not secret:
        raise SystemExit("Goose error: configured Gemini secret is unavailable to this job")
    {"direct": direct, "goose": goose}[sys.argv[1]](secret)
