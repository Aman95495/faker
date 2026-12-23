"""Expose one Vertex Express streaming method to the pinned Goose Google client."""

import http.client
import json
import secrets
import threading

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from goose.runner.progress import log
from goose.runner.publish import Refusal


def structured_request(body, model, schema):
    """Constrain read-only calls. Editing calls retain the Goose workspace tool protocol."""
    data = json.loads(body)
    data.pop("tools", None)
    data.pop("toolConfig", None)
    settings = data.setdefault("generationConfig", {})
    settings.update(responseMimeType="application/json", responseSchema=schema, maxOutputTokens=4096)
    if model == "gemini-3.8-flash":
        settings["thinkingConfig"] = {"thinkingLevel": "LOW"}
    return json.dumps(data, ensure_ascii=False).encode()


def report_finish(line, finishes=None):
    """Only log known finish categories and numeric counts, even on rejected output."""
    if not line.startswith(b"data:"):
        return
    try:
        item = json.loads(line[5:])
        if "usageMetadata" in item and not isinstance(item["usageMetadata"], dict):
            return {"totalTokenCount": None}
        for candidate in item.get("candidates", []):
            reason = candidate.get("finishReason")
            if reason in ("STOP", "MAX_TOKENS", "SAFETY", "MALFORMED_FUNCTION_CALL", "RECITATION"):
                if finishes is not None:
                    finishes[-1:] = [reason]
                usage = item.get("usageMetadata", {})
                counts = " ".join(
                    f"{k}={usage[k]}"
                    for k in ("thoughtsTokenCount", "candidatesTokenCount")
                    if type(usage.get(k)) is int
                )
                log("check", f"Vertex finish {reason} {counts}".strip())
        if isinstance(item.get("usageMetadata"), dict):
            return item["usageMetadata"]
    except (ValueError, TypeError, AttributeError, RecursionError):
        return


@contextmanager
def vertex_session(env, key, model, schema=None, meter=None, finishes=None, *, single_editor=False, guard=None, admit_body=None):
    # Goose speaks the Gemini Developer API. Keep the Vertex key out of its process.
    token = secrets.token_hex(32)
    method = f"{model}:streamGenerateContent?alt=sse"
    statuses = []
    blocked = []
    gate = threading.Lock()

    class Bridge(ThreadingHTTPServer):
        # Join active meters before the next harness session is admitted.
        daemon_threads = False

    class Stream(BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, *args):
            pass

        def do_POST(self):
            with gate:
                self.forward()

        def forward(self):
            if self.path != "/v1beta/models/" + method or not secrets.compare_digest(
                self.headers.get("x-goog-api-key", "").encode(), token.encode()
            ):
                return self.send_error(403)
            size = self.headers.get("Content-Length", "")
            if self.headers.get("Transfer-Encoding") or not size.isascii() or not size.isdigit() or len(size) > 8:
                return self.send_error(400)
            if not 0 < int(size) <= 8_388_608:
                return self.send_error(413)
            body = self.rfile.read(int(size))
            if len(body) != int(size):
                return self.send_error(400)
            try:
                if schema is not None:
                    body = structured_request(body, model, schema)
                elif single_editor and model == "gemini-3.8-flash":
                    # Preserve Goose's tool declarations and the full output allowance.
                    data = json.loads(body)
                    data.setdefault("generationConfig", {})["thinkingConfig"] = {"thinkingLevel": "LOW"}
                    body = json.dumps(data, ensure_ascii=False).encode()
            except (AttributeError, TypeError, ValueError, RecursionError):
                return self.send_error(400)
            if guard or admit_body:
                try:
                    if guard:
                        guard()
                    if admit_body:
                        admit_body(body)
                except Refusal as error:
                    blocked.append(error)
                    return self.send_error(403)
            if finishes is not None:
                finishes.append(None)  # A later request must never inherit an earlier stop reason.
            conn = http.client.HTTPSConnection("aiplatform.googleapis.com", timeout=100)
            started = False
            usage = None
            try:
                conn.request(
                    "POST",
                    "/v1/publishers/google/models/" + method,
                    body,
                    {"Content-Type": "application/json", "x-goog-api-key": key},
                )
                response = conn.getresponse()
                statuses.append(response.status)
                if response.status != 200:
                    # Never forward provider diagnostics, cookies or redirects.
                    return self.send_error(response.status if 400 <= response.status < 600 else 502)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                started = True
                pending = b""
                while chunk := response.read1(65536):
                    *lines, pending = (pending + chunk).split(b"\n")
                    if len(pending) > 131072:
                        pending = b""
                    for line in lines:
                        usage = report_finish(line, finishes) or usage
                    self.wfile.write(chunk)
                usage = report_finish(pending, finishes) or usage
            except (OSError, http.client.HTTPException):
                if usage:
                    usage = dict(usage, interrupted=True)
                if not started:
                    statuses.append(502)
                    self.send_error(502)
            finally:
                try:
                    if meter:
                        meter(usage)
                finally:
                    conn.close()

    with Bridge(("127.0.0.1", 0), Stream) as server:
        env.update(GOOSE_PROVIDER="google", GOOGLE_API_KEY=token, GOOGLE_HOST=f"http://127.0.0.1:{server.server_port}")
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield statuses
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
            if blocked:
                raise blocked[0]
    if statuses and statuses[-1] in (400, 404):
        raise Refusal(f"Vertex Express HTTP {statuses[-1]}: check model availability and request compatibility.")
