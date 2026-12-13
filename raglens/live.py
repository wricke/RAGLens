"""Bounded per-server trace storage. Only completed submissions become visible."""

import json
import threading
import uuid
from collections import deque
from copy import deepcopy

from .core import _validate


class TraceStore:
    def __init__(self, limit=200, max_bytes=8 * 1024 * 1024):
        if any(type(n) is not int or n <= 0 for n in (limit, max_bytes)):
            raise ValueError("limit and max_bytes must be positive integers")
        self.limit = limit
        self.max_bytes = max_bytes
        self.rows = deque()
        self.size = 0
        self.lock = threading.Lock()
        self.revision = uuid.uuid4().hex

    def append(self, data):
        batch = data if isinstance(data, list) else [data]
        if not 1 <= len(batch) <= self.limit:
            raise ValueError(f"send 1 to {self.limit} traces")
        entries = []
        ids = set()
        for item in batch:
            if not isinstance(item, dict):
                raise ValueError("expected a trace object")
            row = {"id": uuid.uuid4().hex, **deepcopy(item)}
            _validate(row)
            if row["id"] in ids:
                raise ValueError("duplicate trace ID in batch")
            ids.add(row["id"])
            entries.append((row, len(json.dumps(row, ensure_ascii=False).encode("utf8"))))
        size = sum(n for _, n in entries)
        if size > self.max_bytes:
            raise ValueError("batch too large")
        with self.lock:
            if any(row["id"] in ids for row, _ in self.rows):
                raise ValueError("duplicate trace ID in current window")
            while self.rows and (
                self.size + size > self.max_bytes or len(self.rows) + len(entries) > self.limit
            ):
                self.size -= self.rows.pop()[1]
            self.rows.extendleft(entries)
            self.size += size
            self.revision = uuid.uuid4().hex
        return {"ids": [r["id"] for r, _ in entries], "accepted": len(entries)}

    def snapshot(self, after=None):
        with self.lock:
            result = {
                "revision": self.revision,
                "count": len(self.rows),
                "rows": None if after == self.revision else [r for r, _ in self.rows],
            }
        # Never expose references into the live window to a consumer.
        return deepcopy(result)
