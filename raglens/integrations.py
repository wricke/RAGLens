"""Opt-in framework callbacks. Import the frameworks only when requested."""

import threading
import time
from collections import OrderedDict


class _Pending:
    def __init__(self, collector, name):
        self.collector = collector
        self.name = name
        self.runs = OrderedDict()
        self.lock = threading.Lock()

    def begin(self, run_id, query):
        with self.lock:
            self.runs[run_id] = (query, time.perf_counter())
            if len(self.runs) > 4096:
                self.runs.popitem(last=False)

    def end(self, run_id, documents, error=None):
        with self.lock:
            state = self.runs.pop(run_id, None)
        if state is not None:
            self.collector.emit(*state, self.name, {"retrieved": documents}, error)


def langchain_handler(collector):
    from langchain_core.callbacks import BaseCallbackHandler

    pending = _Pending(collector, "langchain")

    class RetrievalHandler(BaseCallbackHandler):
        def on_retriever_start(self, serialized, query, *, run_id, **kwargs):
            pending.begin(run_id, query)

        def on_retriever_end(self, documents, *, run_id, **kwargs):
            pending.end(run_id, documents)

        def on_retriever_error(self, error, *, run_id, **kwargs):
            pending.end(run_id, [], error)

    return RetrievalHandler()


def llamaindex_handler(collector):
    from llama_index.core.callbacks import CBEventType, EventPayload
    from llama_index.core.callbacks.base_handler import BaseCallbackHandler

    pending = _Pending(collector, "llamaindex")

    class RetrievalHandler(BaseCallbackHandler):
        def __init__(self):
            ignore = [item for item in CBEventType if item != CBEventType.RETRIEVE]
            super().__init__(ignore, ignore)

        def on_event_start(self, event_type, payload=None, event_id="", parent_id="", **kwargs):
            if event_type == CBEventType.RETRIEVE:
                pending.begin(event_id, (payload or {}).get(EventPayload.QUERY_STR))
            return event_id

        def on_event_end(self, event_type, payload=None, event_id="", **kwargs):
            if event_type == CBEventType.RETRIEVE:
                fields = payload or {}
                pending.end(
                    event_id, fields.get(EventPayload.NODES, []), fields.get(EventPayload.EXCEPTION)
                )

        def start_trace(self, trace_id=None):
            pass

        def end_trace(self, trace_id=None, trace_map=None):
            pass

    return RetrievalHandler()
