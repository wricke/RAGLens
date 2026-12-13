"""Small local-only collector. Use explicit sinks for files and offline tests."""

from __future__ import annotations

import functools
import hashlib
import inspect
import json
import logging
import threading
import time
import uuid
from collections.abc import Mapping
from contextvars import ContextVar
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlsplit

from .core import _validate

log = logging.getLogger(__name__)
DEFAULT_URL = "http://127.0.0.1:8790"
_current = ContextVar("raglens_trace", default=None)
_file_lock = threading.Lock()


def chunk_id(hit):
    """Prefer explicit chunk IDs. Fall back to a stable digest of the full text."""
    if isinstance(hit, (str, int)):
        return str(hit)
    get = hit.get if isinstance(hit, Mapping) else lambda key: getattr(hit, key, None)
    meta = get("metadata") or {}
    for value in (meta.get("chunk_id"), get("id"), get("node_id"), get("id_"), get("chunk_id")):
        if value is not None and str(value).strip():
            return str(value)
    text = get("page_content") or get("text")
    if isinstance(text, str) and text.strip():
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:24]
    raise ValueError("missing chunk ID: supply key=...")


def _ids(hits, key):
    if not isinstance(hits, (tuple, list)):
        raise ValueError("expected a list or tuple of hits; streams are never consumed")
    return [key(item) for item in hits]


class Collector:
    """Write one record per retrieval. Submit is strict; instrumentation is best effort."""

    def __init__(self, endpoint=DEFAULT_URL, *, path=None, sink=None, key=chunk_id, timeout=0.5):
        if path is not None and sink is not None:
            raise ValueError("choose one sink")
        self.key = key
        self.timeout = timeout
        self.path = Path(path) if path is not None else None
        self.sink = sink
        url = urlsplit(endpoint)
        if (
            url.scheme != "http"
            or url.hostname not in ("localhost", "127.0.0.1")
            or url.username is not None
            or url.path not in ("", "/")
            or url.query
            or url.fragment
        ):
            raise ValueError("use a loopback HTTP origin, e.g. http://127.0.0.1:8790")
        self.host, self.port = url.hostname, url.port or 80

    def submit(self, row):
        row = dict(row)
        row.setdefault("id", uuid.uuid4().hex)
        _validate(row)
        if self.sink is not None:
            self.sink(row)
        else:
            body = json.dumps(row, ensure_ascii=False).encode("utf8")
            if self.path is not None:
                with _file_lock:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    with self.path.open("ab") as out:
                        out.write(body + b"\n")
            else:
                conn = HTTPConnection(self.host, self.port, timeout=self.timeout)
                try:
                    conn.request(
                        "POST", "/api/v1/traces", body, {"Content-Type": "application/json"}
                    )
                    response = conn.getresponse()
                    response.read()
                    if response.status != 201:
                        raise RuntimeError(f"RAGLens HTTP {response.status}")
                finally:
                    conn.close()
        return row["id"]

    def emit(self, query, start, source, values, error=None):
        try:
            record = {
                "query": query,
                "source": source,
                "latency_ms": round((time.perf_counter() - start) * 1000, 3),
            }
            if error is not None:
                record["error"] = type(error).__name__
            for stage in ("retrieved", "reranked", "context"):
                if stage in values:
                    record[stage] = _ids(values[stage], self.key)
            if "citations" in values:
                record["citations"] = values["citations"]
            if "retrieved" not in record:
                if error is None:
                    raise ValueError("no retrieval captured")
                record["retrieved"] = []
            self.submit(record)
        except Exception as exc:
            log.warning(
                "RAGLens skipped a trace (%s). Check the sink and stage IDs.", type(exc).__name__
            )

    def langchain(self):
        from .integrations import langchain_handler

        return langchain_handler(self)

    def llamaindex(self):
        from .integrations import llamaindex_handler

        return llamaindex_handler(self)


_default = Collector()


def init(endpoint=DEFAULT_URL, **kwargs):
    """Set the collector used by @observe. No monkey-patching or network on import."""
    global _default
    _default = Collector(endpoint, **kwargs)
    return _default


def stage(**values):
    """Snapshot the order of each supplied list inside an observed pipeline."""
    state = _current.get()
    if state is not None:
        for name, items in values.items():
            if name in ("retrieved", "reranked", "context", "citations") and isinstance(
                items, (list, tuple)
            ):
                state[name] = list(items)


def observe(fn=None, *, collector=None, query_arg=None, source="python"):
    """Observe a sync/async function returning a hit list or a dictionary of stages."""

    def decorate(func):
        signature = inspect.signature(func)

        def start(args, kwargs):
            try:
                bound = signature.bind_partial(*args, **kwargs)
                bound.apply_defaults()
                if query_arg is not None:
                    query = bound.arguments.get(query_arg)
                else:
                    query = bound.arguments.get("query", bound.arguments.get("question"))
            except TypeError:
                query = None
            values = {}
            return (collector or _default, query, time.perf_counter(), values), _current.set(values)

        def finish(state, result, err):
            target, query, started, values = state
            try:
                if isinstance(result, Mapping):
                    for name in ("retrieved", "reranked", "context", "citations"):
                        if name in result:
                            values[name] = result[name]
                elif isinstance(result, (tuple, list)):
                    values.setdefault("retrieved", result)
                target.emit(query, started, source, values, err)
            except Exception as exc:
                log.warning("RAGLens capture failed (%s)", type(exc).__name__)

        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def wrapped_async(*args, **kwargs):
                import asyncio

                state, token = start(args, kwargs)
                try:
                    result = await func(*args, **kwargs)
                except Exception as exc:
                    await asyncio.to_thread(finish, state, None, exc)
                    raise
                finally:
                    _current.reset(token)
                await asyncio.to_thread(finish, state, result, None)
                return result

            return wrapped_async

        @functools.wraps(func)
        def wrapped(*args, **kwargs):
            state, token = start(args, kwargs)
            result = err = None
            try:
                result = func(*args, **kwargs)
                return result
            except BaseException as exc:
                err = exc
                raise
            finally:
                _current.reset(token)
                finish(state, result, err)

        return wrapped

    return decorate if fn is None else decorate(fn)
