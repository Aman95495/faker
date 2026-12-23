"""Tests for retry classification, dashboard transport and publication recovery."""

import io
import json
import os
import tempfile
import unittest
import zipfile

from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from goose.dashboard import server as dashboard
from goose.runner import publish
from goose.runner.progress import RepairableFormat, TransientError, bounded, emit


class RetryPolicyTests(unittest.TestCase):
    def test_mixed_retries_and_permanent_failure(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, GOOSE_EVENTS=str(Path(temp) / "events")):
            go = Mock(side_effect=[TransientError("temporary", 5), RepairableFormat("format"), "ok"])
            with patch("goose.runner.progress.time.sleep") as wait, redirect_stdout(io.StringIO()):
                self.assertEqual(bounded("context", go), "ok")
            wait.assert_called_once_with(5)
            self.assertEqual([call.args for call in go.call_args_list], [("",), ("",), ("format",)])
            self.assertEqual(
                [json.loads(line)["status"] for line in Path(os.environ["GOOSE_EVENTS"]).read_text().splitlines()],
                ["active", "retrying", "active", "retrying", "active"],
            )
            stop = Mock(side_effect=publish.Refusal("Unauthorized"))
            with self.assertRaises(publish.Refusal):
                bounded("publish", stop)
            stop.assert_called_once()

    def test_model_calls_get_two_waits_that_grow(self):
        attempt = Mock(side_effect=[TransientError("busy", 60), TransientError("busy", 60), "ok"])
        with patch("goose.runner.progress.time.sleep") as wait, redirect_stdout(io.StringIO()):
            self.assertEqual(bounded("context", attempt, transient=2), "ok")
        self.assertEqual([call.args[0] for call in wait.call_args_list], [60, 120])

    def test_transient_retry_is_bounded(self):
        attempt = Mock(side_effect=TransientError("still unavailable", 1))
        with patch("goose.runner.progress.time.sleep"), redirect_stdout(io.StringIO()), self.assertRaises(
            TransientError
        ):
            bounded("verification", attempt)
        self.assertEqual(attempt.call_count, 2)


class DashboardTests(unittest.TestCase):
    def test_redacted_batch_can_be_read_while_run_is_active(self):
        viewer = dashboard.Watcher("sample/repo", "42", "A public task")
        artifact = "goose-progress-1-work-1"
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, GOOSE_EVENTS=str(Path(temp) / "events")):
            emit("context", "active", "Running", [("Body", "<script>contact@example.org</script>")])
            output = Path(os.environ["GOOSE_EVENTS"]).read_bytes()
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("events.ndjson", output)

        def github(endpoint, *_):
            if endpoint.endswith("/zip"):
                return archive.getvalue()
            if "/jobs" in endpoint:
                return b'{"jobs":[]}'
            if "/artifacts?" in endpoint:
                return json.dumps([{"artifacts": [{"id": 7, "name": artifact, "size_in_bytes": len(output)}]}]).encode()
            return b'{"run_attempt":1,"status":"in_progress"}'

        with patch("goose.dashboard.server.gh", side_effect=github):
            viewer.poll()
            viewer.poll()
        state = json.loads(viewer.snapshot())
        self.assertEqual(state["status"], "in_progress")
        self.assertEqual(len(state["events"]), 1)
        self.assertEqual(state["events"][0]["details"][0]["text"], "<script>[redacted]</script>")
        html = dashboard.page().decode()
        block = html.split('<script type="application/json" id="manifest">', 1)[1].split("</script>", 1)[0]
        data = json.loads(block)
        ids = [stage["id"] for stage in data["stages"]]
        self.assertCountEqual(ids, [stage for stage, _ in dashboard.STAGES])
        if dashboard.FLOW.get("execution", {}).get("order", ["review"])[0] == "verify":
            self.assertLess(ids.index("verification"), ids.index("change-review"))
        self.assertTrue(
            all(stage["about"] and stage["kind"] in ("model", "agent", "runner") for stage in data["stages"])
        )
        with patch("goose.dashboard.server.manifest", return_value=[{"id": "x", "about": "</script><b>"}]):
            self.assertNotIn("</script><b>", dashboard.page().decode())

    def test_dashboard_verifies_draft_before_showing_link(self):
        viewer = dashboard.Watcher("sample/repo", "42", "test")
        sha = "a" * 40
        draft = dict(
            number=2,
            state="open",
            draft=True,
            head=dict(sha=sha, ref="goose/run-42", repo={"full_name": "sample/repo"}),
        )
        record = dict(sha=sha, commit={"message": "unrelated"}, files=[])
        with patch(
            "goose.dashboard.server.gh", side_effect=lambda url: json.dumps([draft] if "/pulls?" in url else record)
        ):
            viewer.final_draft()
            self.assertIsNone(viewer.state["draft"])
            record["commit"]["message"] = "Goose maintenance task (run 42)"
            viewer.final_draft()
            self.assertEqual(viewer.state["draft"], "https://github.com/sample/repo/pull/2")

    def test_early_failed_run_bypasses_spinner(self):
        viewer = dashboard.Watcher("sample/repo", "42", "A public task")

        def github(endpoint, *_):
            if "/jobs" in endpoint:
                return b'{"jobs":[{"id":1,"name":"Setup","status":"completed","conclusion":"failure"}]}'
            if "/artifacts?" in endpoint:
                return b'[{"artifacts":[]}]'
            if "/pulls?" in endpoint:
                return b"[]"
            return b'{"run_attempt":1,"status":"completed","conclusion":"failure"}'

        with patch("goose.dashboard.server.gh", side_effect=github):
            viewer.poll()
        state = json.loads(viewer.snapshot())
        self.assertEqual(state["conclusion"], "failure")
        self.assertIn("before any stage progress", state["notice"])
        self.assertEqual(len(state["events"]), 0)


class PublisherTests(unittest.TestCase):
    def test_timed_out_publication_is_recovered_without_duplicate_pr(self):
        tree = Mock(sha="a" * 40, entries={})
        data = {
            "files": {"README.rst": "Example.\n"},
            "history": [],
            "outcome": "passed",
            "base": tree.sha,
            "task": "Document the example\nwith @someone and <b>markup</b>",
            "summary": ["Edit README.rst only."],
        }
        repo = {"full_name": "sample/repo", "private": False, "default_branch": "main"}
        branch = "goose/run-42"
        expected = "c" * 40
        blob = publish.hashlib.sha1(b"blob 9\0Example.\n").hexdigest()
        refs, prs = [], []
        posts = []
        wrong_verdict = False
        lost = False

        def github(endpoint, method="GET", data=None):
            if endpoint.endswith("/sample/repo"):
                return repo
            if "/pulls?" in endpoint:
                return prs
            if "/git/ref/heads/" in endpoint:
                return {"object": {"sha": tree.sha}}
            if "/git/matching-refs/" in endpoint:
                return refs
            if endpoint.endswith(f"/git/commits/{tree.sha}"):
                return {"tree": {"sha": "old-tree"}}
            if endpoint.endswith(f"/git/commits/{expected}"):
                return {
                    "message": "Goose maintenance task (run 42)",
                    "parents": [{"sha": tree.sha}],
                    "tree": {"sha": "tested-tree"},
                }
            if endpoint.endswith("/git/trees") and method == "POST":
                return {"sha": "tested-tree"}
            if endpoint.endswith("/git/trees/tested-tree?recursive=1"):
                return {
                    "truncated": False,
                    "tree": [{"path": "README.rst", "sha": blob, "type": "blob", "mode": "100644"}],
                }
            if endpoint.endswith("/git/commits") and method == "POST":
                return {"sha": expected}
            if endpoint.endswith("/git/refs") and method == "POST":
                refs.append({"ref": f"refs/heads/{branch}", "object": {"sha": expected}})
                return {}
            if endpoint.endswith("/pulls") and method == "POST":
                posts.append(data)
                if lost:
                    raise TransientError("unknown write")
                prs.append(
                    {
                        "head": {"repo": repo, "ref": branch, "sha": expected},
                        "base": {"repo": repo, "ref": "main", "sha": tree.sha},
                        "title": data["title"],
                        "body": "incorrect verdict" if wrong_verdict else data["body"],
                        "state": "open",
                        "draft": True,
                        "html_url": "https://github.com/sample/repo/pull/1",
                    }
                )
                raise TransientError("response lost")
            raise AssertionError(endpoint)

        with (
            patch.dict(os.environ, GITHUB_REPOSITORY="sample/repo", GITHUB_RUN_ID="42"),
            patch("goose.runner.publish.api", side_effect=github),
            patch("goose.runner.progress.time.sleep"),
            redirect_stdout(io.StringIO()),
        ):
            bounded("publish", lambda _: publish.publish(tree, data, []))
            self.assertEqual(len(posts), 1)
            self.assertEqual(posts[0]["title"], "Goose: Document the example")
            body = posts[0]["body"]
            self.assertIn("\n    with @someone and <b>markup</b>\n", body)
            self.assertIn("\n    - Edit README.rst only.\n", body)
            self.assertNotIn("\nwith @someone", body)
            prs[0]["body"] = "incorrect verdict"
            with self.assertRaisesRegex(publish.Refusal, "does not match"):
                publish.publish(tree, data, [])
            self.assertEqual(len(posts), 1)
            prs.clear()
            lost = True
            delivery = dict(effects={k: dict(state="unattempted") for k in ("commit", "branch", "draft")})
            with self.assertRaisesRegex(publish.Refusal, "delivery unknown"):
                bounded("publish", lambda _: publish.publish(tree, data, [], delivery))
            self.assertEqual(len(posts), 2)
            self.assertEqual([e["state"] for e in delivery["effects"].values()], ["confirmed", "confirmed", "unknown"])


if __name__ == "__main__":
    unittest.main()
