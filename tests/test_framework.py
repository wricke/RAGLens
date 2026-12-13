import asyncio
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from raglens import Collector, RAGLens, stage


class EmbeddedTests(unittest.TestCase):
    def test_no_server_or_export_by_default(self):
        with patch("raglens.sdk.HTTPConnection", side_effect=AssertionError):
            lens = RAGLens(k=1)
            issue = lens.check("faq", ["x", "x"])["issues"][0]
            self.assertEqual(issue["code"], "duplicate_retrieved")
            self.assertEqual(lens.traces, [])
            lens.record("faq", ["a", "b"], latency_ms=33)
            self.assertEqual(lens.diagnose()["summary"]["p95_ms"], 33)
            self.assertEqual(lens.export_stats["exported"], 0)

    def test_isolated_rules(self):
        a, b = RAGLens(), RAGLens()

        @a.rule("min_count", title="Minimum hits")
        def enough(row):
            row["retrieved"].clear()
            return True

        @a.rule("empty")
        def empty(row):
            return not row["retrieved"]

        for instance in (a, b):
            instance.record("first", ["a"])
        self.assertEqual(a.diagnose()["summary"]["counts"], {"custom.min_count": 1})
        self.assertEqual(a.traces[0]["retrieved"], ["a"])
        self.assertEqual(b.diagnose()["summary"]["counts"], {})
        with self.assertRaises(ValueError):
            a.rule("empty")(empty)
        with self.assertRaises(ValueError):
            a.rule("invalid.name")

    def test_rule_execution_outside_retrieval(self):
        lens = RAGLens()

        @lens.rule("invalid")
        def bad(row):
            return "yes"

        @lens.observe()
        def retrieve(query):
            return ["a"]

        self.assertEqual(retrieve("x"), ["a"])
        with self.assertRaisesRegex(TypeError, "custom.invalid"):
            lens.diagnose()

    def test_labelled_baseline(self):
        lens = RAGLens(k=1, key=lambda doc: doc["chunk"])
        lens.record("q", [{"chunk": "b"}, {"chunk": "a"}], id="Q", relevant=["a"])
        baseline = [dict(lens.traces[0], retrieved=["a"])]
        self.assertEqual(lens.evaluate(baseline=baseline)["summary"]["regressed"], 1)

    def test_snapshot_isolation_and_limit(self):
        lens = RAGLens(limit=2)
        for n in range(3):
            lens.record("query", [n], id=str(n))
        traces = lens.traces
        self.assertEqual([x["id"] for x in traces], ["1", "2"])
        traces[0]["retrieved"].append("not recorded")
        self.assertEqual(lens.traces[0]["retrieved"], ["1"])

    def test_query_argument_safety(self):
        lens = RAGLens()

        @lens.observe(query_arg="missing")
        def retrieve(username, prompt):
            return ["a"]

        with self.assertLogs("raglens", level="WARNING"):
            self.assertEqual(retrieve("private", "user query"), ["a"])
        self.assertEqual(lens.traces, [])

    def test_record_and_evaluate_stages(self):
        lens = RAGLens()

        @lens.observe(query_arg="prompt")
        async def pipeline(account, prompt):
            stage(retrieved=["a", "b"], context=["a"], citations=["b"])
            return "answer"

        self.assertEqual(asyncio.run(pipeline("private", "q")), "answer")
        self.assertEqual(lens.traces[0]["query"], "q")
        self.assertEqual(lens.diagnose()["summary"]["counts"], {"unknown_citation": 1})

    def test_nonblocking_and_bounded(self):
        started, release = threading.Event(), threading.Event()

        def send(row):
            started.set()
            row["retrieved"].clear()
            release.wait(3)

        with RAGLens(exporter=send, queue_size=1) as lens:
            try:
                lens.record("first", ["x"])
                self.assertTrue(started.wait(2))
                self.assertFalse(lens.flush(timeout=0))
                lens.record("next", ["y"])
                self.assertEqual(lens.export_stats["dropped"], 1)
                self.assertEqual(lens.traces[0]["retrieved"], ["x"])
            finally:
                release.set()
        self.assertEqual(lens.export_stats, dict(pending=0, exported=1, failed=0, dropped=1))
        self.assertEqual(len(lens.traces), 2)
        with self.assertRaises(RuntimeError):
            lens.record("closed", [])
        lens.close()

    def test_file_export_and_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.jsonl"
            with RAGLens(exporter=Collector(path=path).submit) as lens:
                lens.record("hello", ["a"])
                lens.record("world", ["b"])
                self.assertTrue(lens.flush(timeout=2))
                self.assertEqual(
                    [json.loads(line) for line in path.read_text().splitlines()], lens.traces
                )
                self.assertTrue(lens.save_html(Path(tmp) / "report.html").is_file())

    def test_exporter_failure(self):
        def broken(row):
            raise RuntimeError("payload")

        with self.assertLogs("raglens", level="WARNING") as logs, RAGLens(exporter=broken) as lens:
            lens.record("Q", ["a"])
        self.assertEqual(lens.export_stats["failed"], 1)
        self.assertNotIn("payload", str(logs.output))
        self.assertEqual(lens.traces[0]["retrieved"], ["a"])
