"""Ranking metrics and evidence provenance. No model or network dependency."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from statistics import fmean

FIELDS = {"id", "query", "relevant", "retrieved", "reranked", "context", "citations", "snippets"}
FIELDS.update({"source", "latency_ms", "error"})
STAGES = ("retrieval", "rerank", "context", "cutoff", "present")


def read_jsonl(text: str) -> list[dict]:
    """Decode JSON Lines, retaining physical line numbers in parse errors."""
    rows = []
    for line_no, line in enumerate(text.removeprefix("\ufeff").split("\n"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            _validate(row)
        except ValueError as exc:
            raise ValueError(f"line {line_no}: {exc}") from exc
        rows.append(row)
    return rows


def _key(x):
    return isinstance(x, str) and bool(x.strip()) and x.strip() == x


def _validate(row):
    if not isinstance(row, dict):
        raise ValueError("expected a JSON object")
    extras = row.keys() - FIELDS
    if extras:
        raise ValueError(f"unknown fields: {', '.join(sorted(extras))}")
    for name in ("id", "query"):
        if not _key(row.get(name)):
            raise ValueError(f"{name} must be a nonempty, trimmed string")
    for name in ("relevant", "retrieved", "reranked", "context", "citations"):
        if name not in row and name != "retrieved":
            continue
        ids = row.get(name)
        if not isinstance(ids, list) or not all(_key(v) for v in ids):
            raise ValueError(f"{name} must be an array of nonempty string IDs")
    gold = row.get("relevant")
    if gold is not None and (not gold or len(set(gold)) != len(gold)):
        raise ValueError("relevant must contain one or more unique IDs")
    for name in ("source", "error"):
        if name in row and not _key(row[name]):
            raise ValueError(f"{name} must be a nonempty string")
    if "latency_ms" in row:
        ms = row["latency_ms"]
        if type(ms) not in (int, float) or not 0 <= ms < float("inf"):
            raise ValueError("latency_ms must be finite and nonnegative")
    if "citations" in row and "context" not in row:
        raise ValueError("citations require observed context")
    previous = "retrieved"
    for name in ("reranked", "context"):
        if name not in row:
            continue
        extra = set(row[name]) - set(row[previous])
        if extra:
            raise ValueError(f"{name} contains IDs missing from {previous}: {sorted(extra)}")
        previous = name
    snippets = row.get("snippets", {})
    if not isinstance(snippets, dict) or not all(
        _key(k) and isinstance(v, str) for k, v in snippets.items()
    ):
        raise ValueError("snippets must map chunk IDs to strings")


def _index(rows):
    indexed = {}
    for pos, row in enumerate(rows, 1):
        try:
            _validate(row)
        except ValueError as exc:
            raise ValueError(f"record {pos}: {exc}") from exc
        if row["id"] in indexed:
            raise ValueError(f"duplicate query ID: {row['id']}")
        indexed[row["id"]] = row
    if not indexed:
        raise ValueError("empty dataset")
    return indexed


def _ranks(items):
    result = {}
    for i, key in enumerate(items, 1):
        result.setdefault(key, i)
    return result


def _case(row, k):
    retrieved = row["retrieved"]
    ranked = row.get("reranked", retrieved)
    observed = "context" in row
    final = row.get("context", ranked[:k])
    raw_ranks, ranked_ranks, final_ranks = map(_ranks, (retrieved, ranked, final))
    evidence = []
    for chunk in row["relevant"]:
        if chunk in final_ranks:
            stage = "present"
        elif chunk not in raw_ranks:
            stage = "retrieval"
        elif chunk not in ranked_ranks:
            stage = "rerank"
        elif observed:
            stage = "context"
        else:
            stage = "cutoff"
        evidence.append(
            dict(
                id=chunk,
                raw=raw_ranks.get(chunk),
                rank=ranked_ranks.get(chunk),
                final=final_ranks.get(chunk),
                stage=stage,
            )
        )
    gold = set(row["relevant"])

    def recall(items):
        return len(gold.intersection(items)) / len(gold)

    missing = list(dict.fromkeys(i for i in row.get("citations", []) if i not in final_ranks))
    rr = next((1 / i for i, c in enumerate(ranked, 1) if c in gold), 0.0)
    return {
        **row,
        "evidence": evidence,
        "observed": observed,
        "raw_recall": recall(retrieved[:k]),
        "rank_recall": recall(ranked[:k]),
        "coverage": recall(final),
        "rr": rr,
        "unknown_citations": missing,
        "duplicates": len(retrieved) - len(raw_ranks),
        "rank_losses": [
            e["id"]
            for e in evidence
            if e["raw"] is not None and e["raw"] <= k and (e["rank"] is None or e["rank"] > k)
        ],
    }


def _summary(cases, k):
    counts = Counter(e["stage"] for c in cases for e in c["evidence"])
    return {
        "queries": len(cases),
        "observed": sum(c["observed"] for c in cases),
        "complete": sum(c["coverage"] == 1 for c in cases),
        "stages": {s: counts[s] for s in STAGES},
        "bad_citations": sum(bool(c["unknown_citations"]) for c in cases),
        "citation_samples": sum("citations" in c for c in cases),
        "duplicate_queries": sum(bool(c["duplicates"]) for c in cases),
        "rank_loss_queries": sum(bool(c["rank_losses"]) for c in cases),
        **{
            name: fmean(c[name] for c in cases)
            for name in ("raw_recall", "rank_recall", "coverage", "rr")
        },
        "curve": [
            {
                "k": n,
                **{
                    stage: fmean(
                        sum(e[rank] is not None and e[rank] <= n for e in c["evidence"])
                        / len(c["relevant"])
                        for c in cases
                    )
                    for stage, rank in (("raw", "raw"), ("ranked", "rank"))
                },
            }
            for n in sorted({1, 3, 5, 10, 20, k})
        ],
    }


def analyze(rows: Iterable[dict], *, k: int = 5, baseline: Iterable[dict] | None = None) -> dict:
    """Return a JSON-serializable diagnosis. Comparison requires a paired dataset."""
    if type(k) is not int or k < 1:
        raise ValueError("k must be a positive integer")
    current = _index(rows)
    if any("relevant" not in row for row in current.values()):
        raise ValueError(
            "analyze requires relevant IDs on every row; use diagnose for unlabeled traces"
        )
    cases = [_case(row, k) for row in current.values()]
    report = {"schema": 1, "k": k, "summary": _summary(cases, k), "cases": cases, "baseline": None}
    if baseline is not None:
        old = _index(baseline)
        if any("relevant" not in row for row in old.values()):
            raise ValueError("baseline requires relevant IDs on every row")
        if old.keys() != current.keys():
            raise ValueError("baseline and current query IDs must match exactly")
        prior = []
        for c in cases:
            row = old[c["id"]]
            if (
                row["query"] != c["query"]
                or set(row["relevant"]) != set(c["relevant"])
                or ("context" in row) != c["observed"]
            ):
                raise ValueError(
                    f"{c['id']}: query, relevant IDs and context mode must match baseline"
                )
            b = _case(row, k)
            prior.append(b)
            c["before"] = {
                key: b[key] for key in ("coverage", "raw_recall", "rank_recall", "evidence")
            }
            c["change"] = (
                "regressed"
                if c["coverage"] < b["coverage"]
                else "improved"
                if c["coverage"] > b["coverage"]
                else "same"
            )
        report["baseline"] = _summary(prior, k)
        for change in ("regressed", "improved"):
            report["summary"][change] = sum(c["change"] == change for c in cases)
    return report
