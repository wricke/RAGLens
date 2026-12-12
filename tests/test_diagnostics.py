import asyncio
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from raglens import Collector, analyze, diagnose, observe, read_jsonl, render_html, stage, trace
from raglens.cli import main


def row(**args):
    return {"query": "sample", "id": "x", "retrieved": ["a", "b"], **args}


def codes(**args):
    return diagnose([row(**args)])["summary"]["counts"]


class DiagnosticTests(unittest.TestCase):
    def test_missing_stages_and_empty(self):
        self.assertEqual(codes(), {})
        self.assertEqual(codes(retrieved=[]), {"empty_retrieval": 1})
        self.assertEqual(codes(retrieved=[], error="TimeoutError"), {"execution_error": 1})
        self.assertEqual(codes(reranked=[], context=[]), {"empty_rerank": 1, "empty_context": 1})
        self.assertEqual(
            codes(context=["b"], citations=["b", "a"]), {"first_skipped": 1, "unknown_citation": 1}
        )

    def test_signals_not_quality(self):
        data = diagnose([row(reranked=["b", "a"])], k=1)
        self.assertEqual(
            data["cases"][0]["issues"], [{"code": "topk_replaced", "kind": "signal", "ids": ["b"]}]
        )
        self.assertNotIn("coverage", data["summary"])
        self.assertEqual(codes(reranked=["b", "a"]), {})

    def test_repeats(self):
        data = codes(
            retrieved=["a", "a", "a", "b"], context=["a", "a"], snippets={"a": "a b", "b": "a   b"}
        )
        self.assertEqual(
            data, {"duplicate_retrieved": 1, "duplicate_context": 1, "identical_text": 1}
        )

    def test_validation(self):
        for args in (
            {"latency_ms": -1},
            {"latency_ms": True},
            {"latency_ms": float("nan")},
            {"context": ["wrong"]},
            {"citations": []},
            {"source": 5},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                codes(**args)
        with self.assertRaisesRegex(ValueError, "diagnose"):
            analyze([row()])
        with self.assertRaises(ValueError):
            diagnose([row()], k=0)

    def test_safe_report_and_no_labels(self):
        x = trace(id="x", query="</script><img>", retrieved=[{"id": "abc"}], key=lambda x: x["id"])
        self.assertNotIn("relevant", x)
        self.assertNotIn("</script><img>", render_html(diagnose([x])))

    def test_latency(self):
        data = diagnose([row(id=str(i), latency_ms=i) for i in range(1, 21)] + [row()])
        self.assertEqual(data["summary"]["p95_ms"], 19)
        self.assertEqual(data["summary"]["observed"]["latency_ms"], 20)

    def test_observer_and_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.jsonl"

            @observe(collector=Collector(path=path))
            def pipeline(query):
                docs = ["a", "b"]
                stage(retrieved=docs)
                docs.reverse()
                stage(reranked=docs, context=["a"])
                return "secret"

            self.assertEqual(pipeline("Q"), "secret")
            r = read_jsonl(path.read_text(encoding="utf8"))[0]
            self.assertNotIn("secret", str(r))
            self.assertEqual(r["reranked"], ["b", "a"])
            self.assertEqual(r["retrieved"], ["a", "b"])
            with redirect_stdout(StringIO()):
                args = ["diagnose", str(path), "-o", str(path.with_suffix(".html"))]
                self.assertEqual(main(args + ["--fail-on", "signal"]), 1)
                self.assertEqual(main(args + ["--fail-on", "fact"]), 0)

    def test_observer_exceptions(self):
        rows = []

        @observe(collector=Collector(sink=rows.append))
        def fail(query):
            raise RuntimeError("private details")

        with self.assertRaisesRegex(RuntimeError, "private details"):
            fail("test")
        self.assertEqual(rows[0]["error"], "RuntimeError")
        self.assertNotIn("private details", str(rows))

        def broken_sink(record):
            raise OSError()

        @observe(collector=Collector(sink=broken_sink))
        def succeed(query):
            return ["ok"]

        with self.assertLogs("raglens", level="WARNING"):
            self.assertEqual(succeed("x"), ["ok"])

    def test_async_context_isolated(self):
        results = []

        @observe(collector=Collector(sink=results.append))
        async def pipeline(question):
            stage(retrieved=[question])
            await asyncio.sleep(0.001)
            return {"context": [question], "answer": "do not log"}

        async def run():
            await asyncio.gather(*(pipeline(str(i)) for i in range(15)))

        asyncio.run(run())
        self.assertEqual(len(results), 15)
        for item in results:
            self.assertEqual([item["query"]], item["context"])
            self.assertNotIn("answer", item)

    def test_only_loopback(self):
        with self.assertRaises(ValueError):
            Collector("https://example.org")
