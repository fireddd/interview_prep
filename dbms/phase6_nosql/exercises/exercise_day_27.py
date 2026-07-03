"""
Exercise — Day 27: MongoDB — Aggregation Pipeline & Embed-vs-Reference

Asked (in various forms) at: Uber, Stripe, Airbnb, Coinbase.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement a small aggregation pipeline runner supporting $match, $group, and
$sort, and decide embed-vs-reference for a set of relationships. In-process,
deterministic, stdlib only.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. State the embed-vs-reference rule of thumb in one sentence.
Q2. Give one relationship you'd EMBED and one you'd REFERENCE, with the reason.
Q3. Map $match / $group / $sort / $project to their SQL equivalents.
Q4. Why put $match as early as possible in a pipeline?
Q5. What makes a query "targeted" vs "scatter-gather" on a sharded collection?

--- ANSWERS ---
A1. Embed what is owned, bounded, and read together (one fast read); reference
    what is shared, unbounded, or independently mutated (a second query/$lookup).
A2. EMBED an order's line items (owned by the order, bounded, always read with
    it). REFERENCE a post's comments (unbounded and independently created) or a
    user referenced by many orders (shared, edited on its own).
A3. $match = WHERE, $group = GROUP BY (+ aggregate funcs), $sort = ORDER BY,
    $project = SELECT (choose/rename fields).
A4. It shrinks the document stream before the expensive $group/$sort stages and
    can use an index, so less work flows down the pipeline.
A5. A query that includes the SHARD KEY is routed to a single shard (targeted);
    one without it must fan out to every shard and merge (scatter-gather).

=============================================================================
YOUR TASK
=============================================================================
Implement `run_pipeline(docs, pipeline)` supporting:
  {"$match": {field: value | {"$gt"/"$gte"/"$lt"/"$lte": x}}}
  {"$group": {"_id": "$field", "<out>": {"$sum": "$f" | 1}, "<out2>": {"$avg": "$f"}}}
  {"$sort": {field: 1|-1}}
Return the transformed list. Also implement `decide(relationship)` returning
"embed" or "reference".
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def run_pipeline(docs: list[dict], pipeline: list[dict]) -> list[dict]:
    # TODO(you): fold each stage over the stream
    raise NotImplementedError


def decide(bounded: bool, shared: bool, read_together: bool) -> str:
    # TODO(you): return "embed" or "reference"
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_match(doc: dict, spec: dict) -> bool:
    for f, cond in spec.items():
        v = doc.get(f)
        if isinstance(cond, dict):
            for op, x in cond.items():
                if op == "$gt" and not (v is not None and v > x):
                    return False
                if op == "$gte" and not (v is not None and v >= x):
                    return False
                if op == "$lt" and not (v is not None and v < x):
                    return False
                if op == "$lte" and not (v is not None and v <= x):
                    return False
        elif v != cond:
            return False
    return True


def _ref_pipeline(docs: list[dict], pipeline: list[dict]) -> list[dict]:
    stream = [dict(d) for d in docs]
    for stage in pipeline:
        (op, spec), = stage.items()
        if op == "$match":
            stream = [d for d in stream if _ref_match(d, spec)]
        elif op == "$sort":
            for f, direction in reversed(list(spec.items())):
                stream.sort(key=lambda d: d.get(f), reverse=direction < 0)
        elif op == "$group":
            gid = spec["_id"]
            accs = {k: v for k, v in spec.items() if k != "_id"}
            buckets: dict[Any, list[dict]] = defaultdict(list)
            order: list[Any] = []
            for d in stream:
                key = d.get(gid[1:]) if isinstance(gid, str) and gid.startswith("$") else gid
                if key not in buckets:
                    order.append(key)
                buckets[key].append(d)
            out = []
            for key in order:
                rows = buckets[key]
                res = {"_id": key}
                for name, acc in accs.items():
                    (aop, arg), = acc.items()
                    if aop == "$sum" and arg == 1:
                        res[name] = len(rows)
                    else:
                        vals = [r.get(arg[1:]) for r in rows if isinstance(arg, str)]
                        vals = [v for v in vals if v is not None]
                        if aop == "$sum":
                            res[name] = sum(vals)
                        elif aop == "$avg":
                            res[name] = sum(vals) / len(vals) if vals else None
                        elif aop == "$max":
                            res[name] = max(vals) if vals else None
                out.append(res)
            stream = out
        else:
            raise ValueError(op)
    return stream


def _ref_decide(bounded: bool, shared: bool, read_together: bool) -> str:
    if shared or not bounded:
        return "reference"
    if bounded and read_together:
        return "embed"
    return "reference"


# =============================================================================
# TESTS
# =============================================================================

def _run(pipeline_fn, decide_fn) -> None:
    sales = [
        {"region": "US", "amount": 100},
        {"region": "US", "amount": 50},
        {"region": "EU", "amount": 80},
        {"region": "US", "amount": 20},
    ]
    result = pipeline_fn(sales, [
        {"$match": {"amount": {"$gte": 50}}},
        {"$group": {"_id": "$region", "revenue": {"$sum": "$amount"},
                    "n": {"$sum": 1}}},
        {"$sort": {"revenue": -1}},
    ])
    assert result == [
        {"_id": "US", "revenue": 150, "n": 2},
        {"_id": "EU", "revenue": 80, "n": 1},
    ], result

    # embed vs reference
    assert decide_fn(bounded=True, shared=False, read_together=True) == "embed"    # order items
    assert decide_fn(bounded=False, shared=False, read_together=True) == "reference"  # comments
    assert decide_fn(bounded=True, shared=True, read_together=True) == "reference"    # shared user


def tests() -> None:
    _run(_ref_pipeline, _ref_decide)
    try:
        _run(run_pipeline, decide)
        print("Your implementation: all cases pass.")
    except NotImplementedError:
        print("Not implemented yet — reference solution verified instead.")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
