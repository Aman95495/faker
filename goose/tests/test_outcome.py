"""P0 evidence, transition and transport regressions. No external writes."""

import io
import json
import os
import unittest
import zipfile

from unittest.mock import patch

from goose.dashboard import server
from goose.runner import outcome as o
from goose.runner.tools import summary

ENV = dict(
    GITHUB_RUN_ID="42",
    GITHUB_RUN_ATTEMPT="1",
    GITHUB_REPOSITORY="sample/repo",
    GITHUB_WORKFLOW_REF="sample/repo/.github/workflows/goose.yml@refs/heads/main",
    GITHUB_SHA="a" * 40,
    GOOSE_PR="",
    GOOSE_MODE="single",
)
META = dict(
    id=42,
    event="workflow_dispatch",
    path=".github/workflows/goose.yml",
    head_branch="main",
    repository={"full_name": "sample/repo"},
    head_sha="a" * 40,
    run_attempt=1,
    status="completed",
    conclusion="success",
)


def zipped(name, data):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(name, data)
    return stream.getvalue()


@patch.dict(os.environ, ENV)
class Outcomes(unittest.TestCase):
    def test_shared_verdict(self):
        for mode in ("single", "swarm"):
            w = o.work_record("b" * 40, mode, "ready", "passed", {"files": {}}, "d" * 64)
            o.validate_work(w, o.current())
            d = o.delivery_record(w)
            blocked = o.resolve("completed", "failure", w, skipped=True)
            self.assertFalse(blocked["attempted"])
            self.assertEqual(blocked["delivery"], "blocked")
            self.assertNotIn("--resume", " ".join(o.lines(blocked)))
            self.assertEqual(o.resolve("completed", "success", w)["title"], "Delivery unconfirmed")
            self.assertEqual(o.resolve("completed", "failure", w, d)["title"], "Delivery blocked")
            d["effects"]["commit"] = dict(state="confirmed", id="c" * 40)
            d["effects"]["draft"] = dict(state="unknown")
            self.assertEqual(o.resolve("completed", "failure", w, d)["title"], "Partially delivered")
            d["effects"].update(
                branch=dict(state="confirmed", id="c" * 40, ref="goose/run-42"), draft=dict(state="confirmed", id="13")
            )
            d.update(complete=True, observed_base=w["base"])
            o.validate_delivery(d, w)
            self.assertTrue(o.resolve("completed", "success", w, d)["success"])
            for conclusion in ("cancelled", "failure"):
                result = o.resolve("completed", conclusion, w, d)
                self.assertFalse(result["success"])
                self.assertIn("/pull/13", "\n".join(o.lines(result)))
            with self.assertRaises(ValueError):
                o.validate_delivery(dict(d, digest="e" * 64), w)
            w.update(verification="failed", reason="verification_failed")
            self.assertFalse(o.resolve("completed", "success", w, d)["success"])
        self.assertFalse(o.resolve("completed", "success")["success"])
        os.environ["GOOSE_PR"] = "12"
        empty = o.work_record("b" * 40, "single", "empty", "not_required")
        self.assertTrue(o.resolve("completed", "success", o.validate_work(empty, o.current()))["success"])
        self.assertEqual(o.resolve("in_progress", "", retrying=True)["title"], "Retrying")

    def test_denial_does_not_disclose(self):
        for tool in ("read_file", "search", "replace_in_file", "create_file", "run_tests", "denied-name"):
            text = summary(tool, dict(path="denied-name", text="denied-name"), "denied-name", True)
            self.assertNotIn("denied-name", text)
            self.assertIn("refused", text)

    @patch("goose.dashboard.server.gh")
    def test_terminal_then_rerun(self, gh):
        meta = dict(META, conclusion="failure")

        def get(path, *args):
            if "/artifacts?" in path:
                return '[{"artifacts":[]}]'
            if "/jobs?" in path:
                return '{"jobs":[]}'
            if "/pulls?" in path:
                return "[]"
            return json.dumps(meta)

        gh.side_effect = get
        viewer = server.Watcher("sample/repo", "42", "task")
        viewer.poll()
        viewer.state["events"].append(dict(status="active"))
        meta["status"] = "in_progress"
        viewer.poll()
        self.assertEqual(viewer.state["status"], "completed")
        meta.update(run_attempt=2, conclusion=None)
        viewer.poll()
        self.assertEqual(viewer.state["events"], [])
        self.assertEqual(viewer.state["result"]["title"], "Running")
        self.assertIsNone(viewer.finished)

    @patch.dict(
        os.environ,
        GOOSE_EXPECTED_SHA="a" * 40,
        GOOSE_EXPECTED_REF="main",
        GOOSE_EXPECTED_WORKFLOW=".github/workflows/goose.yml",
    )
    @patch("goose.dashboard.server.time.sleep")
    @patch("goose.dashboard.server.gh")
    def test_lookup(self, gh, sleep):
        token = "c" * 32
        run = dict(META, display_title="Goose task " + token)
        for rows, want in (([], ""), ([run, run], ""), ([dict(run, head_sha="b" * 40)], ""), ([run], "42")):
            gh.return_value = json.dumps(dict(workflow_runs=rows))
            self.assertEqual(server.correlate("sample/repo", token), want)
            self.assertLessEqual(gh.call_count, 3)
            gh.reset_mock()

    def test_handoff_transport_and_terminal(self):
        import tempfile
        from pathlib import Path
        from contextlib import redirect_stdout

        for pr in ("", "12"):
            with self.subTest(pr=pr), tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ, GOOSE_PR=pr, RUNNER_TEMP=directory, GITHUB_STEP_SUMMARY=directory + "/log"
            ):
                key = "1" * 64
                batch = dict(
                    candidate=None,
                    review=dict(items=[dict(key=key, root=3, kind="issuecomment")]),
                    actions={key: "decline"},
                    outstanding=[],
                )
                w = o.work_record("b" * 40, "single", "ready", "not_required" if pr else "passed", batch, "e" * 64)
                d = o.delivery_record(w)
                if pr:
                    d["observed_base"] = w["base"]
                    d["effects"][key].update(state="confirmed", id="789")
                else:
                    d["effects"].update(
                        commit=dict(state="confirmed", id="c" * 40),
                        branch=dict(state="confirmed", id="c" * 40, ref="goose/run-42"),
                        draft=dict(state="confirmed", id="13"),
                    )
                    d["observed_base"] = w["base"]
                d["complete"] = True
                with redirect_stdout(io.StringIO()):
                    o.save(w, w)
                    o.save(d, w)
                self.assertIn("Delivery verified", Path(directory, "log").read_text())
                artifacts = []
                blobs = {}
                for idx, phase in enumerate(("work", "publish"), 1):
                    filename = f"goose-{phase}.json"
                    raw = zipped(filename, Path(directory, filename).read_bytes())
                    artifacts.append(dict(id=idx, expired=False, size_in_bytes=len(raw), name=f"goose-{phase}-1"))
                    blobs[idx] = raw

                def get(path, *args):
                    if path.endswith("/zip"):
                        return blobs[int(path.split("/")[-2])]
                    if "/jobs?" in path:
                        return '{"jobs":[]}'
                    if "/artifacts?" in path:
                        return json.dumps([dict(artifacts=artifacts)])
                    if path.endswith("/runs/42"):
                        return json.dumps(META)
                    return "[]"

                with patch.object(server, "gh", side_effect=get):
                    watcher = server.Watcher("sample/repo", "42", "Task")
                    watcher.poll()
                    data = json.loads(watcher.snapshot())
                    self.assertTrue(data["result"]["success"])
                    output = io.StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(server.finish(data), 0)
                    self.assertIn("Delivery verified", output.getvalue())
                    self.assertNotIn("--resume", output.getvalue())
                    artifacts.pop()
                    watcher = server.Watcher("sample/repo", "42", "Task")
                    watcher.poll()
                    self.assertFalse(watcher.state["result"]["success"])


@patch.dict(os.environ, dict(ENV, GOOSE_EXPECTED_REF="main", GOOSE_EXPECTED_SHA="a" * 40))
class Recovery(unittest.TestCase):
    def test_mixed_diagnostics(self):
        from goose.runner.pipeline import restored_feedback

        settings = dict(focused=[[]], full=[[]], controls=[[]])
        errors = {"focused 1": "a", "full 1": "b", "controls 1": "c"}
        for values in (errors, dict(errors, extra="x"), {"controls 2": "x"}, {"full 1": "api_key=example"}):
            got = restored_feedback(dict(feedback=[], failures=values), {}, settings)[2]
            self.assertEqual(got, errors if values == errors else {})

    def test_primary_error(self):
        from goose.runner.pipeline import preserve_stop

        report = {}
        with patch("goose.runner.pipeline.save_checkpoint", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(RuntimeError, "primary"):
                try:
                    raise RuntimeError("primary")
                finally:
                    preserve_stop(report, "unused", "task", [], {}, "failed")
        self.assertEqual(report["checkpoint"], "save_failed")

    def test_advice_and_dispatch_and_runner(self):
        from goose.runner import recovery as r, pipeline
        import tempfile
        import hashlib
        from pathlib import Path

        meta = dict(META, conclusion="failure")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint"
            state = dict(
                source=o.current(), mode="swarm", base="a" * 40, origin="swarm/manager", question="Which caller?"
            )
            digest = pipeline.save_checkpoint(path, "Investigate", [], state, "manager needs_clarification")
            raw = path.read_bytes()
            work = o.work_record("a" * 40, "swarm", "clarification", checkpoint=digest)
            item = dict(
                id=12,
                name="goose-checkpoint-1",
                expires_at="2099-01-01T00:00:00Z",
                expired=False,
                workflow_run=dict(id=42),
                size_in_bytes=len(raw),
            )

            def get(url):
                return zipped("goose-checkpoint.json", raw) if url.endswith("/zip") else json.dumps(meta)

            result = r.advice(get, meta, [item], work)
            self.assertEqual(result["state"], "available")
            self.assertEqual(result["command"], "bash goose/run.sh --resume 42 -f answer.md")
            self.assertEqual(result["origin"], "swarm/manager")
            self.assertEqual(result["question"], "Which caller?")
            self.assertNotIn("command", r.inspect(get, meta, [item], work, ""))
            check = r.inspect(get, meta, [item], work, "main caller")
            self.assertEqual(check["strategy"], "replan")
            target = Path(directory) / "download"
            os.environ["GOOSE_BINDING"] = check["binding"]
            r.inspect(get, meta, [item], work, "main caller", target)
            self.assertEqual((target / "goose-checkpoint.json").read_bytes(), raw)
            os.environ["GOOSE_BINDING"] = "stale"
            with self.assertRaises(ValueError):
                r.inspect(get, meta, [item], work, "main caller", target)
            for items in (
                [],
                [dict(item, expired=True)],
                [dict(item, expires_at="2000-01-01T00:00:00Z")],
                [dict(item, name="goose-checkpoint-2")],
                [dict(item, size_in_bytes=2_000_000)],
                [dict(item, workflow_run=dict(id=1))],
                [dict(item, name="goose-publish-1"), item],
            ):
                self.assertNotIn("command", r.advice(get, meta, items, work))
            for change in (
                dict(expected={"draft": {}}),
                dict(pr="4"),
                dict(reason="budget"),
                dict(checkpoint="f" * 64),
                dict(mode="single"),
            ):
                self.assertNotIn("command", r.advice(get, meta, [item], dict(work, **change)))
            for change in (
                dict(run_attempt=2),
                dict(head_branch="other"),
                dict(event="push"),
                dict(status="in_progress"),
                dict(path="other"),
            ):
                self.assertNotIn("command", r.advice(get, dict(meta, **change), [item], work))
            original = json.loads(raw)
            for change in (
                dict(version=3),
                dict(question=""),
                dict(clarifications=["x"] * 5),
                dict(source={}),
                dict(files={"x": "bad"}),
                dict(task="api_key=placeholder"),
            ):
                raw = json.dumps(dict(original, **change)).encode()
                updated = dict(work, checkpoint=hashlib.sha256(raw).hexdigest())
                self.assertNotIn("command", r.advice(get, meta, [item], updated))
            state.update(
                mode="single", question="", handoffs={"context": {"status": "ok", "points": ["a"], "paths": []}}
            )
            digest = pipeline.save_checkpoint(path, "Task", [], state, "failed")
            raw = path.read_bytes()
            work = o.work_record("a" * 40, "single", "failed", checkpoint=digest)
            self.assertEqual(r.advice(get, meta, [item], work)["strategy"], "restore_prefix")
            self.assertEqual(r.inspect(get, meta, [item], work, "change")["strategy"], "replan")
            os.environ["GOOSE_EXPECTED_SHA"] = "b" * 40
            self.assertEqual(r.advice(get, meta, [item], work)["strategy"], "replan")


@patch.dict(os.environ, ENV)
class EntryPoints(unittest.TestCase):
    def test_publisher_refuses_changed_bytes_before_remote_access(self):
        import tempfile
        from pathlib import Path
        from goose.runner import publish

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, RUNNER_TEMP=directory), patch.object(
            o, "publish_deadline", None
        ), patch.object(publish, "api") as remote:
            w = o.work_record("b" * 40, "single", "ready", "passed", {"files": {}}, "d" * 64)
            root = Path(directory)
            (root / "goose-work.json").write_text(json.dumps(w))
            candidate = root / "goose-candidate.json"
            candidate.write_bytes(b"tampered")
            with patch("sys.argv", ["publish", "base", str(candidate), w["digest"]]):
                with self.assertRaisesRegex(publish.Refusal, "digest"):
                    publish.main()
            d = json.loads((root / "goose-publish.json").read_bytes())
            o.validate_delivery(d, w)
            self.assertEqual(o.resolve("completed", "failure", w, d)["delivery"], "blocked")
            remote.assert_not_called()

    def test_real_controller_stop_and_noop_records(self):
        import tempfile
        from pathlib import Path
        from goose.runner import pipeline, review, publish
        from unittest.mock import Mock

        base = "b" * 40
        for mode in ("single", "swarm", "review"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ,
                RUNNER_TEMP=directory,
                GOOSE_TASK="Investigate",
                GOOSE_TESTED_BASE=base,
                GOOSE_MODE="swarm" if mode == "swarm" else "single",
                GOOSE_PR="12" if mode == "review" else "",
            ):
                root = Path(directory)
                tree = Mock(sha=base)
                if mode == "review":
                    (root / "goose-review.json").write_text(json.dumps(dict(items=[], head=base)))
                    with patch.object(review, "BaseTree", return_value=tree), patch.object(
                        review, "make_agent"
                    ), patch.object(review, "Checks"):
                        o.run_work(review.main)
                else:
                    cp = root / "goose-checkpoint.json"
                    ask = Mock(return_value=dict(status="needs_clarification", paths=[], points=["Which behavior?"]))
                    with patch("sys.argv", ["pipeline", "base", str(root / "candidate"), str(cp)]), patch.object(
                        pipeline, "BaseTree", return_value=tree
                    ), patch.object(pipeline, "Checks"), patch.object(
                        pipeline, "context", return_value=({"README.rst": ""}, [])
                    ), patch.object(
                        pipeline, "make_agent", return_value=ask
                    ), patch.dict(
                        os.environ, GITHUB_OUTPUT=str(root / "outputs")
                    ):
                        with self.assertRaisesRegex(publish.Refusal, "clarification"):
                            o.run_work(pipeline.main)
                    self.assertEqual(pipeline.load_checkpoint(cp)["question"], "Which behavior?")
                work = o.validate_work(json.loads((root / "goose-work.json").read_bytes()), o.current())
                self.assertEqual(work["reason"], "empty" if mode == "review" else "clarification")
                if mode == "review":
                    self.assertEqual(work["role"], "")
                self.assertFalse(work["expected"])
                self.assertFalse((root / "goose-candidate.json").exists())
