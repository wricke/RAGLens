"""Exercise the actual frameworks without a model, index server or API key."""

import asyncio
import unittest
from importlib.util import find_spec

from raglens import Collector, RAGLens


class FrameworkTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("langchain_core"), "optional: langchain-core")
    def test_langchain(self):
        from langchain_core.documents import Document
        from langchain_core.retrievers import BaseRetriever

        class Local(BaseRetriever):
            def _get_relevant_documents(self, query, *, run_manager):
                if query == "fail":
                    raise RuntimeError("not logged")
                return [
                    Document(page_content="private", metadata={"chunk_id": query}),
                    Document(page_content="private"),
                ]

        rows = []
        retriever = Local()
        lens = RAGLens()
        retriever.invoke("embedded", config={"callbacks": [lens.langchain()]})
        self.assertEqual(lens.traces[0]["query"], "embedded")
        callback = Collector(sink=rows.append).langchain()
        config = {"callbacks": [callback]}
        retriever.invoke("sync", config=config)

        async def run():
            await asyncio.gather(
                *(retriever.ainvoke(q, config=config) for q in ("async1", "async2"))
            )

        asyncio.run(run())
        with self.assertRaises(RuntimeError):
            retriever.invoke("fail", config=config)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1]["error"], "RuntimeError")
        for r in rows[:-1]:
            self.assertEqual(r["retrieved"][0], r["query"])
            self.assertTrue(r["retrieved"][1].startswith("sha256:"))
            self.assertNotIn("private", str(r))
            self.assertEqual(r["source"], "langchain")

    @unittest.skipUnless(find_spec("llama_index"), "optional: llama-index-core")
    def test_llamaindex(self):
        from llama_index.core.base.base_retriever import BaseRetriever
        from llama_index.core.callbacks import CallbackManager
        from llama_index.core.schema import NodeWithScore, TextNode

        class Local(BaseRetriever):
            def _retrieve(self, query_bundle):
                if query_bundle.query_str == "failed":
                    raise ValueError("do not log")
                return [NodeWithScore(node=TextNode(id_="node42", text="private"))]

        rows = []
        retriever = Local(callback_manager=CallbackManager([]))
        lens = RAGLens()
        retriever.callback_manager.add_handler(lens.llamaindex())
        retriever.callback_manager.add_handler(Collector(sink=rows.append).llamaindex())
        retriever.retrieve("sync")
        asyncio.run(retriever.aretrieve("async"))
        with self.assertRaises(ValueError):
            retriever.retrieve("failed")
        self.assertEqual([r["query"] for r in rows], ["sync", "async", "failed"])
        self.assertEqual([r["query"] for r in lens.traces], ["sync", "async", "failed"])
        self.assertEqual(rows[0]["source"], "llamaindex")
        self.assertEqual(rows[0]["retrieved"], ["node42"])
        self.assertEqual(rows[-1]["error"], "ValueError")
        self.assertNotIn("private", str(rows))
