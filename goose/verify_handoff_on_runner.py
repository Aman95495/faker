"""Exercise one real schema repair without continuing past context."""

import os
import sys
import tempfile

from pathlib import Path

import pipeline
from publish import BaseTree, Refusal, config


class ContextAccepted(Exception):
    pass


def safe_log(label, text):
    if text.startswith("context started") or "Trying one schema repair." in text:
        print(f"Goose {label}: {text}", flush=True)


if __name__ == "__main__":
    pipeline.log = safe_log
    task = os.environ.pop("GOOSE_TASK")
    expected_task = "Verify a planning handoff for documenting Faker en-US normalization."
    if task != expected_task:
        raise SystemExit("Goose error: unexpected diagnostic request")
    try:
        with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as temp:
            invoke = pipeline.Goose(Path(temp))

            def ask(stage, packet):
                if stage != "context":
                    raise ContextAccepted
                if "schema_repair" in packet:
                    return invoke(stage, packet)
                return {"status": "ok", "paths": ["README.rst"], "points": ["x" * 281]}

            _, outcome = pipeline.pipeline(BaseTree(sys.argv[1]), config(), task, ask, None)
            raise Refusal(f"Context returned a valid handoff with terminal outcome: {outcome}")
    except ContextAccepted:
        print("Goose outcome: a real Gemini response repaired the synthetic context handoff and passed validation")
    except (Refusal, pipeline.InvalidAnswer) as exc:
        raise SystemExit(f"Goose error: {exc}") from None
