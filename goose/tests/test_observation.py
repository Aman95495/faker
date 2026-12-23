import unittest
from unittest.mock import Mock, patch
from goose.dashboard.server import Watcher
from goose.runner.swarm import Team


class Observation(unittest.TestCase):
    def test_replay_gap_tail_and_ownership(self):
        w = Watcher("org/repo", "1", "test")

        def add(n, final=False):
            event = dict(
                time=n,
                stage="context",
                message="tool",
                status="active",
                details=[],
                activity=dict(operation="create_file", actor="tester", id=str(n), state="success"),
            )
            w.ingest(0, dict(first=n, final=final), [event])
            w.coverage({0}, 0)
            return w.state["history"]["state"]

        self.assertEqual(add(1), "stale")
        w.terminal = True
        self.assertEqual(add(1), "incomplete")
        self.assertEqual(add(3, True), "incomplete")
        self.assertEqual(add(2), "complete")
        self.assertEqual(w.state["activity"]["tester"]["create_file.success"], 3)
        w.coverage({0, 1}, 0)
        self.assertEqual(w.state["history"]["state"], "incomplete")

    @patch("goose.runner.pipeline.model_stage")
    def test_interrupted_writer_blocks_integration(self, stage):
        checks = Mock(tree=Mock(sha="a" * 40))
        checks.workspace.side_effect = lambda: Mock()
        team = Team(checks, {})
        jobs = {}
        for role in ("tester", "implementer"):
            path = role + ".py"
            jobs[role] = dict(objective="task", read=[], write=[path])
            team.workspace(role).collect.return_value = ({path: "pass"}, [])
        ok = dict(status="ok", points=["ok"])
        stage.side_effect = [dict(ok, assignments=jobs), ok, dict(ok, error="interrupted")]
        with patch.object(team, "integrated", return_value=({}, [])):
            reply = team.execute("edit", dict(pending=[], kind="bug", work=[]), Mock(), 1)
        self.assertEqual(reply["status"], "revise")
        self.assertIn("implementer: interrupted", reply["points"])

    def test_zip_batch_replay_and_lost_tail_do_not_change_outcome(self):
        from goose.tests.test_outcome import ENV
        from goose.runner import outcome
        from goose.dashboard.server import records
        import os, io, json, zipfile

        w = Watcher("sample/repo", "42", "demo")
        with patch.dict(os.environ, **dict(ENV, GOOSE_PR="12")):
            w.work = outcome.work_record("a" * 40, "single", "empty", "not_required")
        w.state.update(status="completed", conclusion="success")
        w.terminal = True

        def batch(first, final=False):
            event = dict(
                time=3,
                stage="edit",
                message="tool",
                status="active",
                details=[],
                activity=dict(id="b" * 32, operation="replace_in_file", state="success", actor="implementer"),
            )
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                z.writestr(
                    "events.ndjson", json.dumps(dict(first=first, count=1, final=final)) + "\n" + json.dumps(event)
                )
            header = {}
            items = list(records(b.getvalue(), header))
            w.ingest(0, header, items)
            w.coverage({0}, 0)
            w.project()

        batch(1)
        self.assertTrue(w.state["result"]["success"])
        self.assertEqual(w.state["result"]["observation"]["coverage"], "incomplete")
        batch(1, True)
        self.assertEqual(w.state["history"]["state"], "complete")
        self.assertEqual(w.state["activity"]["implementer"]["replace_in_file.success"], 1)
        batch(3)
        self.assertEqual(w.state["history"]["state"], "incomplete")
        self.assertTrue(w.state["result"]["success"])

    def test_expired_batch_and_inaccessible_zip(self):
        import json

        def get(path, *args):
            if "/jobs?" in path:
                return '{"jobs":[]}'
            if "/artifacts?" in path:
                return json.dumps(
                    [
                        dict(
                            artifacts=[
                                dict(name="goose-progress-1-work-" + str(i), id=i, size_in_bytes=50, expired=i == 1)
                                for i in (1, 2)
                            ]
                        )
                    ]
                )
            if path.endswith("/zip"):
                raise OSError("temporary")
            return '{"status":"completed","run_attempt":1,"conclusion":"failure"}'

        w = Watcher("org/repo", "1", "demo")
        with patch("goose.dashboard.server.gh", side_effect=get):
            for _ in range(3):
                w.poll()
        self.assertEqual(w.state["history"]["state"], "incomplete")
        self.assertIn("preview unavailable", w.state["notice"])
        self.assertIn(2, w.fetched)
        self.assertFalse(w.state["result"]["success"])

    def test_twenty_one_batches_rollover_and_usage_mismatch(self):
        import io, json, zipfile

        w = Watcher("org/repo", "1", "demo")

        def get(path, *args):
            if "/jobs?" in path:
                return '{"jobs":[]}'
            if "/artifacts?" in path:
                return json.dumps(
                    [
                        dict(
                            artifacts=[
                                dict(name=f"goose-progress-1-work-{i}", id=i, size_in_bytes=4000)
                                for i in range(21, 0, -1)
                            ]
                        )
                    ]
                )
            if path.endswith("/zip"):
                n = int(path.split("/")[-2])
                first = 20 * (n - 1) + 1
                lines = [dict(first=first, count=20, final=n == 21)]
                for i in range(first, first + 20):
                    lines.append(
                        dict(
                            time=100,
                            stage="context",
                            status="active",
                            message="op",
                            details=[],
                            activity=dict(id=f"{i:032x}", actor="tester", operation="replace_in_file", state="success"),
                        )
                    )
                b = io.BytesIO()
                with zipfile.ZipFile(b, "w") as z:
                    z.writestr("events.ndjson", "\n".join(map(json.dumps, lines)))
                return b.getvalue()
            return '{"status":"completed","run_attempt":1,"conclusion":"failure"}'

        with patch("goose.dashboard.server.gh", side_effect=get), patch.object(w, "final_draft"):
            w.poll()
            self.assertEqual(w.state["history"]["pending"], 1)
            w.poll()
            self.assertEqual(w.state["history"]["state"], "complete")
            self.assertEqual(len(w.state["events"]), 400)
            self.assertEqual(w.state["activity"]["tester"]["replace_in_file.success"], 420)
            self.assertEqual(w.state["events"][0]["_seq"], 21)
        w.work = {"accounting": {"units": 1}}
        w.coverage({0}, 0)
        self.assertTrue(w.state["history"]["usage_mismatch"])
        self.assertEqual(w.state["history"]["state"], "incomplete")
