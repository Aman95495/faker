import json
import unittest

from unittest.mock import patch

from goose.runner.usage import accumulate, cli_counts, vertex_counts
from goose.runner.vertex import vertex_session
from goose.tests.test_vertex import MODEL, post


class UsageTests(unittest.TestCase):
    def test_cache_and_reasoning_priced_once(self):
        usage = dict(
            promptTokenCount=1000,
            cachedContentTokenCount=100,
            candidatesTokenCount=100,
            thoughtsTokenCount=20,
            totalTokenCount=1120,
        )
        for day, rate in [("2026-12-21", 1), ("2027-01-01", 2)]:
            counts = vertex_counts(usage, MODEL, day)
            self.assertEqual(counts["nano_usd"], 1132500 * rate)
            self.assertEqual(counts["output"], 120)
        self.assertNotIn("nano_usd", vertex_counts(usage, "unknown", "2026-12-21"))
        self.assertEqual(vertex_counts(dict(usage, totalTokenCount=999), MODEL, "2026-12-21"), dict(tokens=999))
        self.assertEqual(vertex_counts(dict(usage, cachedContentTokenCount=1001), MODEL, "2026-12-21"), {})

    @patch("goose.runner.vertex.http.client.HTTPSConnection")
    def test_stream_counts_final_metadata_once_per_request(self, https):
        response = https.return_value.getresponse.return_value
        response.status = 200
        response.read1.side_effect = [
            b'data: {"usageMetadata":{"totalTokenCount":1}}\n',
            b'data: {"usageMeta',
            b'data":{"totalTokenCount":32}}\n',
            b"",
            b"",
        ]
        records = []
        env = {}
        with vertex_session(env, "fake", MODEL, meter=records.append):
            post(env)
            post(env)
        self.assertEqual(records, [dict(totalTokenCount=32), None])

    def test_aggregate_multiple_workers_and_missing_usage(self):
        state = {}
        for role, usage in [("tester", dict(tokens=50, nano_usd=130)), ("implementer", {})]:
            payload = dict(stage=role, model=MODEL, provider="vertex-express", **usage)
            accumulate(state, dict(stage="edit", details=[dict(text=json.dumps(payload))]))
        totals = state["usage"]
        self.assertEqual((totals["units"], totals["measured"], totals["priced"]), (2, 1, 1))
        self.assertEqual(totals["stages"]["edit"]["tokens"], 50)
        self.assertEqual(totals["roles"]["tester"]["nano_usd"], 130)

    def test_other_harness_totals(self):
        self.assertEqual(
            cli_counts(b'{"metadata":{"total_tokens":18,"input_tokens":10,"output_tokens":8}}', "goose"),
            dict(input=10, output=8, tokens=18),
        )
        counts = cli_counts(
            b'{"usage":{"input_tokens":9,"output_tokens":5,"cache_read_input_tokens":3},"total_cost_usd":0.001}',
            "claude-code",
        )
        self.assertEqual((counts["tokens"], counts["nano_usd"]), (17, 1000000))
        self.assertEqual(cli_counts(b"invalid", "goose"), {})
