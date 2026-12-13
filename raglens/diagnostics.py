"""Structural diagnostics. No relevance, faithfulness or causal inference."""

from collections import Counter
from collections.abc import Iterable
from copy import deepcopy
from math import ceil

from .core import _index


def _check(row, k):
    issues = []

    def add(code, items=(), *, signal=False):
        issues.append({"code": code, "kind": "signal" if signal else "fact", "ids": list(items)})

    raw = row["retrieved"]
    ranked = row.get("reranked", raw)
    if "error" in row:
        add("execution_error")
    elif not raw:
        add("empty_retrieval")
    if raw and not ranked:
        add("empty_rerank")
    for key in ("retrieved", "reranked", "context"):
        counts = Counter(row.get(key, []))
        dup = [doc for doc, n in counts.items() if n > 1]
        if dup:
            add("duplicate_" + key, dup)
    if raw and ranked and not set(raw[:k]).intersection(ranked[:k]):
        add("topk_replaced", ranked[:k], signal=True)
    if "context" in row:
        context = set(row["context"])
        if not context:
            add("empty_context")
        elif ranked and ranked[0] not in context:
            add("first_skipped", [ranked[0]], signal=True)
        missing = [doc for doc in dict.fromkeys(row.get("citations", [])) if doc not in context]
        if missing:
            add("unknown_citation", missing)
    seen = {}
    same = []
    for doc in dict.fromkeys(raw):
        text = " ".join(row.get("snippets", {}).get(doc, "").split())
        if text:
            first = seen.setdefault(text, doc)
            if first != doc:
                same.extend((first, doc))
    if same:
        add("identical_text", dict.fromkeys(same))
    return {**row, "issues": issues}


def diagnose(rows: Iterable[dict], *, k: int = 5) -> dict:
    """Report observable anomalies and review signals even without gold labels."""
    return _diagnose(rows, k, ())


def _diagnose(rows, k, rules):
    if type(k) is not int or k <= 0:
        raise ValueError("k must be a positive integer")
    cases = [_check(row, k) for row in _index(rows).values()]
    for case in cases:
        for rule in rules:
            # Custom code receives an isolated trace, independent of rule ordering.
            trace = {key: v for key, v in case.items() if key != "issues"}
            hit = rule.predicate(deepcopy(trace))
            if type(hit) is not bool:
                raise TypeError(f"Rule {rule.code} must return bool")
            if hit:
                case["issues"].append({"code": rule.code, "kind": rule.kind, "ids": []})
    counts = Counter(issue["code"] for c in cases for issue in c["issues"])
    times = sorted(c["latency_ms"] for c in cases if "latency_ms" in c)
    return {
        "schema": 2,
        "mode": "diagnose",
        **(
            {"custom_rules": {rule.code: [rule.title, rule.advice] for rule in rules}}
            if rules
            else {}
        ),
        "k": k,
        "cases": cases,
        "summary": {
            "queries": len(cases),
            "flagged": sum(bool(c["issues"]) for c in cases),
            "signals": sum(any(i["kind"] == "signal" for i in c["issues"]) for c in cases),
            "counts": dict(counts),
            "observed": {
                s: sum(s in c for c in cases)
                for s in ("reranked", "context", "citations", "latency_ms")
            },
            "p95_ms": times[ceil(0.95 * len(times)) - 1] if times else None,
        },
    }
