import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from raglens import analyze, read_jsonl, render_html, trace
from raglens.cli import demo, main


def row(**kw):
    return {"id": "Q1", "query": "Why?", "relevant": ["a"], "retrieved": ["a", "b"], **kw}


class Tests(unittest.TestCase):
    def test_stages(self):
        data = row(
            relevant=["a", "b", "c", "d"],
            retrieved=["a", "b", "c"],
            reranked=["b", "c"],
            context=["c"],
        )
        case = analyze([data], k=1)["cases"][0]
        self.assertEqual(
            [v["stage"] for v in case["evidence"]], ["rerank", "context", "present", "retrieval"]
        )
        self.assertEqual(case["coverage"], 0.25)

    def test_empty_is_observed(self):
        for args, stage in [
            ({"context": []}, "context"),
            ({"reranked": []}, "rerank"),
            ({"retrieved": []}, "retrieval"),
        ]:
            with self.subTest(args=args):
                self.assertEqual(analyze([row(**args)])["cases"][0]["evidence"][0]["stage"], stage)

    def test_k_does_not_change_observed_context(self):
        c = row(retrieved=["b", "a"])
        result = analyze([c], k=1)["cases"][0]
        self.assertEqual(result["evidence"][0]["stage"], "cutoff")
        self.assertEqual(result["rr"], 0.5)
        self.assertEqual(analyze([dict(c, context=["a"])], k=1)["summary"]["coverage"], 1)
        self.assertEqual(analyze([dict(c, context=[])], k=2)["summary"]["coverage"], 0)

    def test_duplicate_ids_consume_slots(self):
        case = analyze([row(retrieved=["a", "a", "b"], relevant=["a", "b"])], k=2)["cases"][0]
        self.assertEqual(case["duplicates"], 1)
        self.assertEqual(case["raw_recall"], 0.5)
        self.assertEqual(case["evidence"][0]["rank"], 1)

    def test_macro_average(self):
        report = analyze([row(), row(id="Q2", relevant=["x", "y"])])
        self.assertEqual(report["summary"]["coverage"], 0.5)
        self.assertEqual(report["summary"]["rr"], 0.5)

    def test_citation_membership(self):
        result = analyze([row(context=["a"], citations=["a", "b", "b", "c"])])
        self.assertEqual(result["cases"][0]["unknown_citations"], ["b", "c"])
        self.assertEqual(result["summary"]["bad_citations"], 1)

    def test_rank_loss(self):
        data = row(reranked=["b", "a"], context=["a"])
        report = analyze([data], k=1)
        self.assertEqual(report["cases"][0]["rank_losses"], ["a"])
        self.assertEqual(report["summary"]["stages"]["present"], 1)
        self.assertEqual(report["summary"]["curve"][0], {"k": 1, "raw": 1, "ranked": 0})

    def test_paired_baseline(self):
        before = [row(), row(id="Q2", retrieved=[])]
        current = [row(id="Q2"), row(retrieved=[])]
        result = analyze(current, baseline=before)
        self.assertEqual(result["summary"]["regressed"], 1)
        self.assertEqual(result["summary"]["improved"], 1)
        self.assertEqual(result["summary"]["coverage"], result["baseline"]["coverage"])

    def test_mismatched_baseline(self):
        for old in [row(id="q"), row(query="Other"), row(relevant=["z"]), row(context=[])]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                analyze([row()], baseline=[old])

    def test_schema(self):
        for bad in [
            [],
            [row(), row()],
            [row(id=" ")],
            [row(relevant=[])],
            [row(relevant=["a", "a"])],
            [row(retrieved=[1])],
            [row(context=["x"])],
            [row(reranked=["x"])],
            [row(citations=[])],
            [row(typo=1)],
            [row(snippets={"x": False})],
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(bad)
        for invalid in [False, 0, -1, 1.1]:
            with self.assertRaises(ValueError):
                analyze([row()], k=invalid)

    def test_lines(self):
        self.assertEqual(read_jsonl("\ufeff" + json.dumps(row()) + "\n"), [row()])
        with self.assertRaisesRegex(ValueError, "line 3"):
            read_jsonl(json.dumps(row()) + "\n\ninvalid")

    def test_safe_html(self):
        value = "</script><script>alert(1)</script>"
        html = render_html(analyze([row(query=value)]))
        self.assertNotIn(value, html)
        self.assertIn(r"\u003c/script>", html)
        self.assertNotIn("__REPORT__", html)

    def test_capture(self):
        data = trace(
            id="1",
            query="test",
            relevant=["12"],
            retrieved=iter([{"id": 12}]),
            context=[],
            key=lambda p: str(p["id"]),
        )
        self.assertEqual(data["retrieved"], ["12"])
        self.assertEqual(data["context"], [])
        self.assertNotIn("snippets", data)
        self.assertNotIn("reranked", data)

    def test_demo(self):
        s = demo()["summary"]
        self.assertEqual(
            (s["queries"], s["complete"], s["regressed"], s["improved"]), (12, 8, 3, 2)
        )

    def test_cli(self):
        with (
            tempfile.TemporaryDirectory() as d,
            redirect_stderr(StringIO()),
            redirect_stdout(StringIO()),
        ):
            path = Path(d)
            current = path / "current.jsonl"
            current.write_text(json.dumps(row(retrieved=[])))
            baseline = path / "old.jsonl"
            baseline.write_text(json.dumps(row()))
            args = [
                "analyze",
                str(current),
                "-o",
                str(path / "out.html"),
                "--json",
                str(path / "out.json"),
            ]
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args + ["--fail-on-regression"]), 2)
            self.assertEqual(main(args + ["--fail-under", "0.9"]), 1)
            self.assertEqual(main(args + ["--baseline", str(baseline), "--fail-on-regression"]), 1)
            self.assertTrue((path / "out.html").exists())
            self.assertEqual(
                json.loads((path / "out.json").read_text(encoding="utf8"))["summary"]["regressed"],
                1,
            )
            self.assertEqual(main(args + ["-o", str(current)]), 2)
            self.assertEqual(json.loads(current.read_text())["retrieved"], [])
