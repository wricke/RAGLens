"""Instance-scoped Python API. No web server, files or threads by default."""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from inspect import iscoroutinefunction
from pathlib import Path
from typing import Any, Literal, ParamSpec, TypeVar, overload
from uuid import uuid4

from .capture import trace
from .core import analyze
from .diagnostics import _diagnose
from .live import TraceStore
from .report import render_html
from .sdk import Collector, chunk_id, observe

P = ParamSpec("P")
T = TypeVar("T")
Predicate = Callable[[dict], bool]
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Rule:
    code: str
    title: str
    advice: str
    kind: str
    predicate: Predicate


class RAGLens:
    """An isolated RAG diagnostic session. Register rules before collecting traces.

    Use as a context manager when enabling a background exporter. Exporters
    receive raw traces only. Custom rules run on demand, never on the request path.
    """

    def __init__(
        self,
        *,
        k: int = 5,
        key: Callable[[Any], str] = chunk_id,
        limit: int = 200,
        max_bytes: int = 8 * 1024 * 1024,
        exporter: Callable[[dict], object] | None = None,
        queue_size: int = 128,
    ):
        if type(k) is not int or k < 1 or type(queue_size) is not int or queue_size < 1:
            raise ValueError("k and queue_size must be positive integers")
        if not callable(key):
            raise TypeError("key must be a function returning a string")
        if exporter is not None and (not callable(exporter) or iscoroutinefunction(exporter)):
            raise TypeError("exporter must be a synchronous callable")
        self.k = k
        self._key = key
        self._store = TraceStore(limit, max_bytes)
        self._collector = Collector(sink=self._accept, key=key)
        self._rules: dict[str, _Rule] = {}
        self._condition = threading.Condition()
        self._closed = False
        self._exporter = exporter
        self._capacity = queue_size
        self._stats = {"pending": 0, "exported": 0, "failed": 0, "dropped": 0}
        self._executor = (
            ThreadPoolExecutor(max_workers=1, thread_name_prefix="raglens")
            if exporter is not None
            else None
        )

    def _deliver(self, row: dict) -> None:
        status = "failed"
        try:
            assert self._exporter is not None
            self._exporter(row)
            status = "exported"
        except Exception as exc:
            log.warning("RAGLens export failed (%s)", type(exc).__name__)
        finally:
            with self._condition:
                self._stats[status] += 1
                self._stats["pending"] -= 1
                self._condition.notify_all()

    def _accept(self, row: dict) -> None:
        with self._condition:
            if self._closed:
                raise RuntimeError("RAGLens session is closed")
            self._store.append(row)
            if self._executor is None:
                return
            if self._stats["pending"] >= self._capacity:
                self._stats["dropped"] += 1
                return
            self._stats["pending"] += 1
            try:
                self._executor.submit(self._deliver, deepcopy(row))
            except Exception:
                self._stats["pending"] -= 1
                self._stats["failed"] += 1
                self._condition.notify_all()
                raise

    @property
    def export_stats(self) -> dict[str, int]:
        """Return counters for the optional exporter. Dropped records still enter memory."""
        with self._condition:
            return self._stats.copy()

    def flush(self, timeout: float | None = None) -> bool:
        """Wait for queued exports to finish. Inspect export_stats for delivery errors."""
        with self._condition:
            return self._condition.wait_for(lambda: self._stats["pending"] == 0, timeout)

    def close(self) -> None:
        """Stop collection and wait for exports. Existing traces remain readable."""
        with self._condition:
            self._closed = True
        if self._executor is not None:
            self._executor.shutdown(wait=True)

    def __enter__(self) -> RAGLens:
        if self._closed:
            raise RuntimeError("RAGLens session is closed")
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def rule(
        self,
        name: str,
        *,
        title: str | None = None,
        advice: str = "",
        kind: Literal["signal", "fact"] = "signal",
    ) -> Callable[[Predicate], Predicate]:
        """Register a synchronous predicate. Its issue code is custom.<name>."""
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
            raise ValueError("use a lowercase rule name such as few_hits")
        if kind not in ("signal", "fact"):
            raise ValueError("kind must be signal or fact")
        if (title is not None and not isinstance(title, str)) or not isinstance(advice, str):
            raise TypeError("title and advice must be strings")
        code = f"custom.{name}"

        def register(predicate: Predicate) -> Predicate:
            if not callable(predicate) or iscoroutinefunction(predicate):
                raise TypeError("use a synchronous rule")
            with self._condition:
                if code in self._rules:
                    raise ValueError(f"duplicate rule: {code}")
                self._rules[code] = _Rule(code, title or name, advice, kind, predicate)
            return predicate

        return register

    def _trace(self, query: str, retrieved: Iterable[Any], **fields: Any) -> dict:
        fields.setdefault("id", uuid4().hex)
        return trace(query=query, retrieved=retrieved, key=self._key, **fields)

    def check(self, query: str, retrieved: Iterable[Any], **fields: Any) -> dict:
        """Diagnose a single query without storing or exporting it."""
        return self.diagnose([self._trace(query, retrieved, **fields)])["cases"][0]

    def record(self, query: str, retrieved: Iterable[Any], **fields: Any) -> str:
        """Store one trace from ordered hits and return its ID."""
        return self._collector.submit(self._trace(query, retrieved, **fields))

    @overload
    def observe(
        self, fn: Callable[P, T], *, query_arg: str | None = None, source: str = "python"
    ) -> Callable[P, T]: ...
    @overload
    def observe(
        self, fn: None = None, *, query_arg: str | None = None, source: str = "python"
    ) -> Callable[[Callable[P, T]], Callable[P, T]]: ...
    def observe(self, fn=None, *, query_arg=None, source="python"):
        """Capture a synchronous or asynchronous function without changing its return type."""
        return observe(fn, collector=self._collector, query_arg=query_arg, source=source)

    def langchain(self):
        """Create a retriever callback for this session."""
        return self._collector.langchain()

    def llamaindex(self):
        """Create a retriever callback for this session."""
        return self._collector.llamaindex()

    @property
    def traces(self) -> list[dict]:
        """Return a detached snapshot in collection order, oldest first."""
        return self._store.snapshot()["rows"][::-1]

    def diagnose(self, rows: Iterable[dict] | None = None) -> dict:
        """Diagnose supplied records or the session window, including user rules."""
        with self._condition:
            rules = tuple(self._rules.values())
        return _diagnose(self.traces if rows is None else rows, self.k, rules)

    def evaluate(
        self, rows: Iterable[dict] | None = None, *, baseline: Iterable[dict] | None = None
    ) -> dict:
        """Compute metrics for traces containing relevant IDs."""
        return analyze(self.traces if rows is None else rows, k=self.k, baseline=baseline)

    def save_html(self, path: str | Path, *, report: dict | None = None) -> Path:
        """Write a portable report only when explicitly requested."""
        html = render_html(self.diagnose() if report is None else report)
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf8")
        return target
