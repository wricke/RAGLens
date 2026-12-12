import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Thread

from raglens import Collector
from raglens.live import TraceStore
from raglens.server import Workbench


class APITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Workbench(("127.0.0.1", 0))
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.server.store = TraceStore()

    def request(self, path="/traces", body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            data = json.dumps(body) if body is not None else None
            conn.request(
                "POST" if body is not None else "GET",
                "/api/v1" + path,
                data,
                {"Content-Type": "application/json", **(headers or {})},
            )
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, json.loads(raw) if resp.getheader("Content-Type").startswith(
                "application/json"
            ) else raw
        finally:
            conn.close()

    def test_batch_atomic(self):
        row = {"query": "test", "retrieved": []}
        self.assertEqual(self.request(body=[row, {}])[0], 400)
        self.assertEqual(self.request()[1]["count"], 0)
        code, data = self.request(body=[row, row])
        self.assertEqual(code, 201)
        self.assertEqual(len(set(data["ids"])), 2)
        self.assertEqual(self.request(body=dict(row, id=data["ids"][0]))[0], 400)
        snap = self.request()[1]
        self.assertEqual(snap["count"], 2)
        self.assertEqual(snap["report"]["summary"]["counts"]["empty_retrieval"], 2)
        self.assertIsNone(self.request("/traces?after=" + snap["revision"])[1]["rows"])

    def test_restricted_origin(self):
        self.assertEqual(self.request(headers={"Origin": "https://example.org"})[0], 403)
        self.assertEqual(self.request(headers={"Host": "example.org"})[0], 403)

    def test_concurrency(self):
        collector = Collector("http://127.0.0.1:" + str(self.server.server_port), timeout=4)
        with ThreadPoolExecutor(4) as pool:
            ids = list(
                pool.map(
                    collector.submit, [{"query": "hello", "retrieved": ["1"]} for i in range(20)]
                )
            )
        self.assertEqual(set(ids), {r["id"] for r in self.request()[1]["rows"]})

    def test_eviction(self):
        store = TraceStore(limit=2)
        for i in range(3):
            store.append({"id": str(i), "query": "q", "retrieved": []})
        self.assertEqual([r["id"] for r in store.snapshot()["rows"]], ["2", "1"])
        with self.assertRaises(ValueError):
            TraceStore(max_bytes=10).append({"query": "anything", "retrieved": []})

    def test_stateless(self):
        data = {"rows": [{"id": "q", "query": "why", "retrieved": ["x", "x"]}]}
        self.assertEqual(self.request("/diagnose", data)[1]["summary"]["flagged"], 1)
        self.assertIn(b"RAGLens", self.request("/export", data)[1])
        self.assertEqual(self.request()[1]["count"], 0)
