"""Loopback viewer contracts using only local GitHub stand-ins."""

import io
import json
import os
import unittest
import zipfile

from unittest.mock import patch

from goose.dashboard.server import Watcher, page, records


def batch(number):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        event = dict(stage="edit", time=number, status="active", details=[], message="api_key=placeholder")
        archive.writestr("events.ndjson", json.dumps(event))
    return stream.getvalue()


class ViewerTests(unittest.TestCase):
    @patch("goose.dashboard.server.urlopen")
    @patch("goose.dashboard.server.time.sleep")
    @patch("goose.dashboard.server.time.monotonic", side_effect=[1, 20])
    def test_rejected_candidate_is_not_a_success(self, clock, sleep, urlopen):
        from goose.dashboard.server import follow

        data = dict(
            status="completed",
            draft=None,
            conclusion="success",
            events=[
                dict(stage="publish", status="skipped", time=1, message="no reviewed candidate after three attempts")
            ],
        )
        urlopen.return_value.__enter__.side_effect = lambda: io.StringIO(json.dumps(data))
        self.assertEqual(follow("http://127.0.0.1:1234/example/"), 1)

    @patch.dict(os.environ, GOOSE_PR="")
    @patch("goose.dashboard.server.gh")
    def test_usage_survives_event_window_deduplicates_and_resets_on_rerun(self, gh):
        viewer = Watcher("org/project", "1", "Task")
        attempt = 1
        payload = dict(
            id="one",
            stage="review/answer",
            model="example",
            provider="test",
            tokens=7,
            input=5,
            output=2,
            nano_usd=5200,
        )
        meter = dict(
            stage="publish",
            time=1,
            status="active",
            message="Model usage",
            details=[dict(title="Model usage", text=json.dumps(payload))],
        )
        retry = dict(stage="publish", time=2, status="retrying", message="retry", details=[])
        entries = [meter, retry] + [dict(retry, status="active", time=i) for i in range(3, 405)]
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("events.ndjson", "\n".join(json.dumps(event) for event in entries))

        def get(path, *args):
            if path.endswith("/zip"):
                return stream.getvalue()
            if "/jobs?" in path:
                return '{"jobs":[]}'
            if "/artifacts?" in path:
                return json.dumps(
                    [
                        dict(
                            artifacts=[
                                dict(id=i, name=f"goose-progress-1-work-{i}", size_in_bytes=stream.tell())
                                for i in (1, 2)
                            ]
                        )
                    ]
                )
            return json.dumps(dict(run_attempt=attempt, status="in_progress"))

        gh.side_effect = get
        viewer.poll()
        viewer.poll()
        self.assertEqual(len(viewer.state["events"]), 400)
        self.assertEqual(viewer.state["retries"], 1)
        self.assertEqual(viewer.state["usage"]["tokens"], 7)
        self.assertEqual(viewer.state["usage"]["roles"]["review/answer"]["units"], 1)
        attempt = 2
        viewer.poll()
        self.assertNotIn("usage", viewer.state)
        self.assertEqual(viewer.state["retries"], 0)

    def test_redacted_data_and_assets(self):
        self.assertNotIn("placeholder", str(list(records(batch(2)))))
        self.assertIn(b"style.css", page())
        self.assertNotIn(b"<!-- manifest -->", page())

    @patch.dict(os.environ, GOOSE_PR="", GOOSE_MODE="swarm")
    @patch("goose.dashboard.server.gh")
    def test_finished_run_drains_remaining_batches(self, gh):
        viewer = Watcher("org/name", "123", "Task")
        artifacts = [dict(id=i, name=f"goose-progress-1-work-{i}", size_in_bytes=240) for i in range(1, 23)]

        def get(path, *args):
            if path.endswith("/zip"):
                return batch(int(path.split("/")[-2]))
            if "/jobs?" in path:
                return '{"jobs":[]}'
            if "/artifacts?" in path:
                return json.dumps([dict(artifacts=artifacts)])
            if "/pulls?" in path:
                return "[]"
            return '{"status":"completed","conclusion":"success","run_attempt":1}'

        gh.side_effect = get
        viewer.poll()
        self.assertNotEqual(viewer.state["status"], "completed")
        viewer.poll()
        self.assertEqual(viewer.state["status"], "completed")
        self.assertEqual(len(viewer.state["events"]), 22)
        self.assertEqual(viewer.state["mode"], "swarm")

    @patch.dict(os.environ, GOOSE_PR="8")
    @patch("goose.dashboard.server.gh")
    def test_previous_rounds_only_from_bot(self, gh):
        viewer = Watcher("org/name", "102", "Review")

        def comment(run, kind):
            return dict(
                user=dict(login="github-actions[bot]", type=kind),
                body=f"[Run](https://github.com/org/name/actions/runs/{run})\n<!-- goose-review:{'a'*64} -->",
            )

        gh.return_value = json.dumps([comment(101, "Bot"), comment(100, "User"), comment(102, "Bot")])
        viewer.previous_rounds()
        self.assertEqual(viewer.state["previous"], ["101"])

    @patch.dict(os.environ, GOOSE_PR="8")
    @patch("goose.dashboard.server.gh")
    def test_diff_preview_matches_published_run(self, gh):
        viewer = Watcher("org/name", "102", "Review")

        def event(sha):
            return dict(stage="publish", details=[dict(title="Verified commit", text=sha)])

        viewer.state["events"] = [event("../../wrong")]
        viewer.review_change()
        gh.assert_not_called()
        sha = "a" * 40
        viewer.state["events"] = [event(sha)]
        result = dict(
            sha=sha, commit=dict(message="Unrelated"), files=[dict(filename="doc", patch="api_key=placeholder")]
        )
        gh.return_value = json.dumps(result)
        viewer.review_change()
        self.assertNotIn("change", viewer.state)
        result["commit"]["message"] = "Address review on PR #8 (Goose run 102)"
        gh.return_value = json.dumps(result)
        viewer.review_change()
        self.assertEqual(viewer.state["change"]["sha"], sha)
        self.assertNotIn("placeholder", str(viewer.state["change"]))
