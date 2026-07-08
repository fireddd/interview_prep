"""
=============================================================================
Day 27 — MongoDB: Documents, Embed vs Reference, Indexes, Aggregation, Sharding
=============================================================================

Probed at: Uber, Stripe, Airbnb, Coinbase, and most product-company backend
loops. The core question is never "what is Mongo" — it is "how do you MODEL this
data as documents, and when do you EMBED vs REFERENCE?" That one decision drives
read latency, write amplification, and whether you can keep data consistent.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO mongod, NO BSON, NO
network. We build a tiny document store — `Collection` — over Python dicts and an
`aggregate()` pipeline that runs $match/$group/$sort/$project stages, so the
modeling and query semantics are concrete and testable.

-----------------------------------------------------------------------------
THE MODEL
-----------------------------------------------------------------------------
A DOCUMENT is a JSON/BSON object (nested fields, arrays, no fixed schema). A
COLLECTION is a bag of documents (loosely, a "table" with no enforced schema).
There are NO JOINS in the relational sense (there is $lookup, but it is the slow
path, not the design goal). So you shape documents to match your READS.

-----------------------------------------------------------------------------
THE CORE DECISION: EMBED vs REFERENCE
-----------------------------------------------------------------------------
  EMBED (denormalize): nest the related data INSIDE the parent document.
      order = { _id, user, items: [ {sku, qty, price}, ... ] }
    + One read returns everything (no join) -> fast reads, atomic single-doc write.
    - Duplicates data; a document has a 16MB cap; updating embedded copies is work.
    Use when: the child is OWNED by the parent, read together, bounded in size,
    and doesn't change independently. ("Contains" / one-to-few.)

  REFERENCE (normalize): store an ID pointing to a document in another collection.
      order = { _id, user_id, item_ids: [...] }   items live in their own collection
    + No duplication; child shared/updated independently; unbounded relationships.
    - Reading the whole thing needs a second query / $lookup (application join).
    Use when: the relationship is many-to-many, high-cardinality (one-to-millions),
    or the child is a first-class entity edited on its own. (Comments, users.)

  Rule of thumb: EMBED what you READ TOGETHER and that is BOUNDED; REFERENCE what
  is SHARED, UNBOUNDED, or independently mutated. Model for the query, not for
  normal-form purity.

-----------------------------------------------------------------------------
INDEXES
-----------------------------------------------------------------------------
Without an index, a query is a COLLECTION SCAN (read every doc). A B-tree index
on a field turns it into a lookup. Compound indexes follow the ESR rule (Equality
fields, then Sort fields, then Range fields) and are PREFIX-usable (an index on
{a,b} also serves queries on {a}). Same tradeoff as SQL: indexes speed reads,
slow writes, cost space.

-----------------------------------------------------------------------------
THE AGGREGATION PIPELINE
-----------------------------------------------------------------------------
A sequence of STAGES, each transforming the stream of documents:
  $match   -> filter (like WHERE)               [put it FIRST to shrink the stream]
  $group   -> group by a key + accumulate ($sum, $avg, $max, ...) (like GROUP BY)
  $sort    -> order the results (like ORDER BY)
  $project -> reshape/select fields (like SELECT)
  $limit / $skip, $lookup (join), $unwind (explode arrays)...
The optimizer pushes $match/$project early. This is Mongo's analytics workhorse.

-----------------------------------------------------------------------------
SHARDING
-----------------------------------------------------------------------------
Horizontal scale-out: split a collection across SHARDS by a SHARD KEY. Ranges of
the key map to chunks that live on shards; a balancer moves chunks to even out.
  - A query that includes the shard key is TARGETED to one shard (fast).
  - A query WITHOUT it is a SCATTER-GATHER across all shards (slow).
Choosing the shard key is the Mongo equivalent of DynamoDB's partition-key
problem: low cardinality or monotonic (e.g. a timestamp/ObjectId) creates a hot
shard; you want high cardinality + even access (often HASHED sharding).
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib
from collections import defaultdict
from typing import Any, Callable, Optional


Document = dict[str, Any]


# --- A minimal document collection ------------------------------------------

class Collection:
    """A bag of documents keyed by _id, with optional single-field indexes.

    find() supports simple equality/range predicates expressed as a dict, and
    uses an index when one exists on the queried field (else a collection scan).
    """

    def __init__(self, name: str):
        self.name = name
        self._docs: dict[Any, Document] = {}
        self._indexes: dict[str, dict[Any, set]] = {}   # field -> value -> {_ids}
        self.last_scan_type = ""                          # "index" | "collscan"

    # -- writes --------------------------------------------------------------

    def insert(self, doc: Document) -> Any:
        _id = doc.setdefault("_id", len(self._docs) + 1)
        self._docs[_id] = dict(doc)
        for field in self._indexes:
            self._index_doc(field, self._docs[_id])
        return _id

    def insert_many(self, docs: list[Document]) -> None:
        for d in docs:
            self.insert(d)

    def update(self, _id: Any, changes: Document) -> bool:
        if _id not in self._docs:
            return False
        # Drop old index entries, apply changes, re-index.
        for field in self._indexes:
            self._deindex_doc(field, self._docs[_id])
        self._docs[_id].update(changes)
        for field in self._indexes:
            self._index_doc(field, self._docs[_id])
        return True

    # -- indexing ------------------------------------------------------------

    def create_index(self, field: str) -> None:
        idx: dict[Any, set] = defaultdict(set)
        self._indexes[field] = idx
        for doc in self._docs.values():
            self._index_doc(field, doc)

    def _index_doc(self, field: str, doc: Document) -> None:
        if field in doc:
            self._indexes[field][doc[field]].add(doc["_id"])

    def _deindex_doc(self, field: str, doc: Document) -> None:
        if field in doc and doc[field] in self._indexes[field]:
            self._indexes[field][doc[field]].discard(doc["_id"])

    # -- reads ---------------------------------------------------------------

    def find(self, query: Optional[Document] = None) -> list[Document]:
        """Find docs matching an equality query. Uses an index when possible,
        else a collection scan — and records which, like explain() would."""
        query = query or {}
        # Fast path: a single equality on an indexed field.
        if len(query) == 1:
            field, value = next(iter(query.items()))
            if field in self._indexes and not isinstance(value, dict):
                self.last_scan_type = "index"
                ids = self._indexes[field].get(value, set())
                return [dict(self._docs[i]) for i in sorted(ids)]
        # Slow path: scan every document and test the predicate.
        self.last_scan_type = "collscan"
        return [dict(d) for d in self._docs.values() if _matches(d, query)]

    def find_one(self, query: Document) -> Optional[Document]:
        res = self.find(query)
        return res[0] if res else None

    def all(self) -> list[Document]:
        return [dict(d) for d in self._docs.values()]


def _matches(doc: Document, query: Document) -> bool:
    """Match a doc against a query dict. Supports {field: value} equality and
    {field: {'$gt'/'$gte'/'$lt'/'$lte'/'$in': ...}} operators."""
    for field, cond in query.items():
        actual = doc.get(field)
        if isinstance(cond, dict):
            for op, operand in cond.items():
                if op == "$gt" and not (actual is not None and actual > operand):
                    return False
                if op == "$gte" and not (actual is not None and actual >= operand):
                    return False
                if op == "$lt" and not (actual is not None and actual < operand):
                    return False
                if op == "$lte" and not (actual is not None and actual <= operand):
                    return False
                if op == "$in" and actual not in operand:
                    return False
        elif actual != cond:
            return False
    return True


# --- The aggregation pipeline ------------------------------------------------

def aggregate(docs: list[Document], pipeline: list[Document]) -> list[Document]:
    """Run an aggregation pipeline over a list of documents.

    Supported stages: $match, $group, $sort, $project, $limit. Each stage takes
    the output stream of the previous one. Pure and importable — the whole point
    is that it is deterministic and testable.
    """
    stream = [dict(d) for d in docs]
    for stage in pipeline:
        (op, spec), = stage.items()
        if op == "$match":
            stream = [d for d in stream if _matches(d, spec)]
        elif op == "$group":
            stream = _group(stream, spec)
        elif op == "$sort":
            for field, direction in reversed(list(spec.items())):
                stream.sort(key=lambda d: d.get(field), reverse=(direction < 0))
        elif op == "$project":
            stream = [_project(d, spec) for d in stream]
        elif op == "$limit":
            stream = stream[:spec]
        else:
            raise ValueError(f"unsupported stage {op}")
    return stream


def _field_ref(value: Any, doc: Document) -> Any:
    """Resolve a '$field' reference against a document; pass literals through."""
    if isinstance(value, str) and value.startswith("$"):
        return doc.get(value[1:])
    return value


def _group(stream: list[Document], spec: Document) -> list[Document]:
    """$group: bucket by _id expression, apply accumulators ($sum/$avg/$max/
    $min/$count)."""
    id_expr = spec["_id"]
    accumulators = {k: v for k, v in spec.items() if k != "_id"}
    buckets: dict[Any, list[Document]] = defaultdict(list)
    order: list[Any] = []
    for d in stream:
        key = _field_ref(id_expr, d)
        if key not in buckets:
            order.append(key)
        buckets[key].append(d)
    out: list[Document] = []
    for key in order:
        rows = buckets[key]
        result: Document = {"_id": key}
        for out_field, acc in accumulators.items():
            (acc_op, acc_arg), = acc.items()
            vals = [_field_ref(acc_arg, r) for r in rows]
            vals = [v for v in vals if v is not None]
            if acc_op == "$sum":
                result[out_field] = sum(vals) if not _is_one(acc_arg) else len(rows)
            elif acc_op == "$avg":
                result[out_field] = sum(vals) / len(vals) if vals else None
            elif acc_op == "$max":
                result[out_field] = max(vals) if vals else None
            elif acc_op == "$min":
                result[out_field] = min(vals) if vals else None
            elif acc_op == "$count":
                result[out_field] = len(rows)
            else:
                raise ValueError(f"unsupported accumulator {acc_op}")
        out.append(result)
    return out


def _is_one(arg: Any) -> bool:
    """{'$sum': 1} is the idiom for 'count rows'."""
    return arg == 1


def _project(doc: Document, spec: Document) -> Document:
    """$project: keep fields with a truthy value; support '$field' renames."""
    out: Document = {}
    for field, keep in spec.items():
        if isinstance(keep, str) and keep.startswith("$"):
            out[field] = doc.get(keep[1:])
        elif keep:
            if field in doc:
                out[field] = doc[field]
    return out


# --- Sharding (targeted vs scatter-gather) ----------------------------------

class ShardedCollection:
    """A collection split across shards by a shard key. A query WITH the shard
    key is targeted to one shard; WITHOUT it, it scatters to all shards."""

    def __init__(self, shard_key: str, num_shards: int = 4, hashed: bool = True):
        self._shard_key = shard_key
        self._n = num_shards
        self._hashed = hashed
        self._shards: list[Collection] = [Collection(f"s{i}") for i in range(num_shards)]
        self.last_shards_touched = 0

    def _shard_for(self, key_value: Any) -> int:
        if self._hashed:
            h = int.from_bytes(hashlib.sha1(str(key_value).encode()).digest()[:4], "big")
            return h % self._n
        # Range sharding: a monotonic key concentrates on the last shard (hot!).
        return min(self._n - 1, abs(hash(key_value)) % self._n)

    def insert(self, doc: Document) -> None:
        self._shards[self._shard_for(doc[self._shard_key])].insert(doc)

    def find(self, query: Document) -> list[Document]:
        if self._shard_key in query and not isinstance(query[self._shard_key], dict):
            self.last_shards_touched = 1                   # TARGETED
            s = self._shard_for(query[self._shard_key])
            return self._shards[s].find(query)
        self.last_shards_touched = self._n                 # SCATTER-GATHER
        out: list[Document] = []
        for shard in self._shards:
            out.extend(shard.find(query))
        return out


# --- Demos ------------------------------------------------------------------

def demo_embed_vs_reference() -> None:
    print("Demo 1: EMBED reads in one shot; REFERENCE needs an application join")
    # EMBED: order carries its line items -> a single read returns everything.
    orders = Collection("orders")
    orders.insert({"_id": "o1", "user": "alice",
                   "items": [{"sku": "A", "qty": 2}, {"sku": "B", "qty": 1}]})
    o = orders.find_one({"_id": "o1"})
    assert len(o["items"]) == 2                    # no second query needed
    print(f"  embedded order o1 read in ONE query with {len(o['items'])} line items")

    # REFERENCE: comments point at a post -> unbounded, so keep them separate.
    posts = Collection("posts")
    comments = Collection("comments")
    posts.insert({"_id": "p1", "title": "hello"})
    comments.insert_many([{"post_id": "p1", "body": "hi"},
                          {"post_id": "p1", "body": "nice"}])
    comments.create_index("post_id")
    joined = comments.find({"post_id": "p1"})       # the "join" is a 2nd query
    assert len(joined) == 2
    print(f"  referenced comments for p1 fetched via a 2nd query -> {len(joined)} (unbounded, so referenced)")
    print("  [ok] embed the bounded/owned; reference the shared/unbounded")


def demo_index_vs_collscan() -> None:
    print("\nDemo 2: an index turns a collection scan into a lookup")
    users = Collection("users")
    users.insert_many([{"_id": i, "email": f"u{i}@x.io", "age": 20 + i % 30}
                       for i in range(100)])
    # No index on email yet -> collection scan.
    users.find({"email": "u42@x.io"})
    assert users.last_scan_type == "collscan"
    users.create_index("email")
    hit = users.find({"email": "u42@x.io"})
    assert users.last_scan_type == "index" and hit[0]["_id"] == 42
    print("  same query: collscan BEFORE index, index lookup AFTER")
    print("  [ok] index trades write cost/space for O(log n) reads (like SQL)")


def demo_aggregation_pipeline() -> None:
    print("\nDemo 3: aggregation pipeline — $match -> $group -> $sort")
    sales = [
        {"region": "US", "product": "A", "amount": 100},
        {"region": "US", "product": "B", "amount": 50},
        {"region": "EU", "product": "A", "amount": 80},
        {"region": "US", "product": "A", "amount": 30},
        {"region": "EU", "product": "B", "amount": 20},
    ]
    # "Total revenue per region among sales >= 30, highest first."
    result = aggregate(sales, [
        {"$match": {"amount": {"$gte": 30}}},
        {"$group": {"_id": "$region", "revenue": {"$sum": "$amount"},
                    "orders": {"$sum": 1}}},
        {"$sort": {"revenue": -1}},
    ])
    assert result == [
        {"_id": "US", "revenue": 180, "orders": 3},
        {"_id": "EU", "revenue": 80, "orders": 1},
    ], result
    print(f"  {[ (r['_id'], r['revenue'], r['orders']) for r in result ]}")
    print("  [ok] $match filters, $group accumulates, $sort orders (like SQL GROUP BY)")


def demo_pipeline_project() -> None:
    print("\nDemo 4: $group with $avg/$max then $project to reshape output")
    scores = [
        {"class": "math", "student": "a", "score": 90},
        {"class": "math", "student": "b", "score": 70},
        {"class": "cs", "student": "c", "score": 85},
    ]
    result = aggregate(scores, [
        {"$group": {"_id": "$class", "avg_score": {"$avg": "$score"},
                    "top": {"$max": "$score"}}},
        {"$sort": {"_id": 1}},
        {"$project": {"subject": "$_id", "avg_score": 1, "top": 1}},
    ])
    assert result[0] == {"subject": "cs", "avg_score": 85, "top": 85}
    assert result[1] == {"subject": "math", "avg_score": 80.0, "top": 90}
    print(f"  cs avg=85 top=85; math avg=80 top=90 (projected to 'subject')")
    print("  [ok] accumulators + $project give SQL-style analytics over documents")


def demo_sharding_targeted_vs_scatter() -> None:
    print("\nDemo 5: querying WITH the shard key targets one shard; WITHOUT scatters")
    coll = ShardedCollection(shard_key="user_id", num_shards=4, hashed=True)
    for i in range(40):
        coll.insert({"user_id": f"u{i}", "action": "click" if i % 2 else "view"})
    # Query by shard key -> targeted to a single shard.
    coll.find({"user_id": "u5"})
    assert coll.last_shards_touched == 1
    # Query by a non-shard-key field -> scatter-gather across all shards.
    views = coll.find({"action": "view"})
    assert coll.last_shards_touched == 4 and len(views) == 20
    print(f"  by user_id -> 1 shard; by action -> all 4 shards ({len(views)} docs merged)")
    print("  [ok] include the shard key or pay for a scatter-gather")


def main() -> None:
    demo_embed_vs_reference()
    demo_index_vs_collscan()
    demo_aggregation_pipeline()
    demo_pipeline_project()
    demo_sharding_targeted_vs_scatter()
    print("\nAll demos passed (in-process document store — not a real mongod).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - Real MongoDB stores BSON on disk with a WiredTiger storage engine (B-tree +
#   compression, document-level locking), not Python dicts in RAM. Indexes are
#   real B-trees supporting compound/multikey/text/geo/partial types; we model a
#   single-field hash index and a collection scan.
# - The aggregation pipeline has dozens of stages ($lookup, $unwind, $facet,
#   $bucket, window functions) and runs with an optimizer that reorders/merges
#   stages and can use indexes for $match/$sort; we implement the five most common
#   stages, unoptimized, in order.
# - Sharding uses a config-server-managed chunk map with a balancer, zone/range or
#   hashed keys, and targeted vs broadcast query routing by the mongos router; we
#   model targeted-vs-scatter with a hash function. Replica sets, write concern
#   (w:majority), read preference, and multi-document ACID transactions are out of
#   scope. The EMBED-vs-REFERENCE modeling lesson is what transfers.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Model documents for your READS, not for normal form. The pivotal decision is
#   EMBED vs REFERENCE: embed what is owned, bounded, and read together (one fast
#   read, atomic single-doc write); reference what is shared, unbounded, or
#   independently mutated (a second query / $lookup).
# - No index => collection scan (read every doc). A B-tree index makes it a
#   lookup; compound indexes follow ESR (Equality, Sort, Range) and are prefix-
#   usable. Same read/write/space tradeoff as any SQL index.
# - The aggregation pipeline is Mongo's analytics engine: $match (filter early),
#   $group (+ $sum/$avg/$max accumulators), $sort, $project. It maps almost 1:1
#   to WHERE / GROUP BY / ORDER BY / SELECT.
# - Sharding scales writes/storage horizontally by a SHARD KEY. Include the shard
#   key and a query is targeted to one shard; omit it and you scatter-gather
#   across all shards. Choose a high-cardinality (often hashed) key to avoid a hot
#   shard — the same partition-key discipline as DynamoDB.
# - There ARE joins ($lookup) and multi-doc transactions, but they are the escape
#   hatch, not the design. If you find yourself joining constantly, your document
#   model is fighting the database.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - MongoDB Manual — Embedded data vs references — the core modeling
#   decision in this lesson: when to nest and when to normalize —
#   https://www.mongodb.com/docs/manual/data-modeling/concepts/embedding-vs-references/
# - MongoDB Manual — Aggregation pipeline — the staged $match/$group/
#   $lookup transformation model for analytics queries —
#   https://www.mongodb.com/docs/manual/core/aggregation-pipeline/
# - MongoDB Manual — Shard keys — how the shard key determines data
#   distribution, and why a bad key creates hot shards —
#   https://www.mongodb.com/docs/manual/core/sharding-shard-key/
# =============================================================================
