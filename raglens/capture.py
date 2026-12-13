"""Convert ranked SDK objects to a plain trace, without importing their SDK."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TypeVar

from .core import _validate

Hit = TypeVar("Hit")


def trace(
    *,
    id: str,
    query: str,
    relevant: Iterable[str] | None = None,
    retrieved: Iterable[Hit],
    key: Callable[[Hit], str],
    reranked: Iterable[Hit] | None = None,
    context: Iterable[Hit] | None = None,
    citations: Iterable[str] | None = None,
    snippet: Callable[[Hit], str] | None = None,
    source: str | None = None,
    latency_ms: float | None = None,
    error: str | None = None,
) -> dict:
    """Extract IDs in rank order. Raw text is captured only if snippet is passed."""
    if isinstance(relevant, str) or isinstance(citations, str):
        raise ValueError("relevant and citations must be collections of IDs")
    record: dict = {"id": id, "query": query}
    for name, value in (("source", source), ("latency_ms", latency_ms), ("error", error)):
        if value is not None:
            record[name] = value
    if relevant is not None:
        record["relevant"] = list(relevant)
    excerpts = {}
    for name, hits in (("retrieved", retrieved), ("reranked", reranked), ("context", context)):
        if hits is None:
            continue
        if isinstance(hits, str):
            raise ValueError(f"{name} should contain a sequence of hits")
        ids = []
        for hit in hits:
            chunk = key(hit)
            ids.append(chunk)
            if snippet is not None and chunk not in excerpts:
                excerpts[chunk] = snippet(hit)
        record[name] = ids
    if excerpts:
        record["snippets"] = excerpts
    if citations is not None:
        record["citations"] = list(citations)
    _validate(record)
    return record
