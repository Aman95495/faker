"""Exercise the Bash entry point with local stand-ins for Git and the GitHub CLI."""

import os
import subprocess
import tempfile
import unittest

from pathlib import Path

from goose.runner.publish import GOOSE


class Launcher(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.script(
            "git",
            """case "$1 $2" in
  "rev-parse --show-toplevel") pwd ;;
  "remote get-url") echo https://github.com/sample/repo.git ;;
  "symbolic-ref --short") echo feature ;;
  "rev-parse HEAD") echo abc ;;
  "ls-remote --exit-code") printf 'abc\\trefs/heads/feature\\n' ;;
esac""",
        )
        self.script(
            "gh",
            """if [[ "$*" == *".default_branch"* ]]; then echo feature; exit 0; fi
printf '%s\\0' "$@" > "$CAPTURE"
echo 987""",
        )
        self.script(
            "python3",
            """case "$3" in
  goose.runner.recovery) cat >/dev/null; printf '1-42-%064d' 1; exit 0 ;;
esac
case "$4" in
  validate) cat >/dev/null ;;
  start) echo http://127.0.0.1:123/run/ ;;
esac""",
        )

    def script(self, name, body):
        path = self.root / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o700)

    def launch(self, *args, status=0):
        capture = self.root / "args"
        capture.unlink(missing_ok=True)
        result = subprocess.run(
            ["bash", str(GOOSE / "run.sh"), *args],
            cwd=self.root,
            capture_output=True,
            env=dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", CAPTURE=str(capture)),
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return capture.read_text().split("\0") if capture.exists() else []

    def test_manual_review_dispatch(self):
        self.assertIn("inputs[pr]=12", self.launch("--swarm", "--pr", "12"))
        self.assertFalse(self.launch("--pr", "12", "--resume", "33", status=2))
        self.assertFalse(self.launch("--pr", "12;exit", status=2))

    def test_single_post_when_ack_is_lost(self):
        for response in ("exit 1", "echo malformed", "echo"):
            self.script(
                "gh",
                f"""if [[ "$*" == *".default_branch"* ]]; then echo feature; exit 0; fi
printf '%s\\0' "$@" >> "$CAPTURE"
{response}""",
            )
            args = self.launch("private task", status=1)
            self.assertEqual(args.count("POST"), 1)
            tokens = [v for v in args if v.startswith("inputs[correlation]=")]
            self.assertEqual(len(tokens), 1)
            self.assertRegex(tokens[0], r"^inputs\[correlation\]=[0-9a-f]{32}$")

    def test_missing_resume_proof_cannot_dispatch(self):
        self.script("python3", "exit 0")
        self.assertFalse(self.launch("--resume", "42", status=1))

    def test_modes_and_literal_data(self):
        task = "Don't execute $(touch surprise) or *"
        self.assertIn("inputs[mode]=single", self.launch(task))
        self.assertIn("inputs[mode]=single", self.launch("--single", task))
        (self.root / "task file").write_text(task)
        args = self.launch("--swarm", "-f", "task file")
        self.assertIn("inputs[mode]=swarm", args)
        self.assertIn("inputs[task]=" + task, args)
        self.assertFalse((self.root / "surprise").exists())
        self.assertFalse(self.launch("--swarm", "--single", task, status=2))
        self.assertFalse(self.launch("--single", "--resume", "42", status=2))
        self.assertIn("inputs[resume]=42", self.launch("--resume", "42"))
