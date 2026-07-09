"""
=============================================================================
Day 27 — MongoDB: Documents, Embed vs Reference, Indexes, Aggregation, Sharding
=============================================================================

Probed at: Uber, Stripe, Airbnb, Coinbase, and most product-company backend
loops. The core question is never "what is Mongo" — it is "how do you MODEL this
data as documents, and when do you EMBED vs REFERENCE?" That one decision drives
read latency, write amplification, and whether you can keep data consistent.

The one thing a candidate who has actually run MongoDB says: the durability
answer is not "Mongo loses writes" and not "Mongo never loses writes" — it is
precise. With `w:majority` and `j:true` an acked write survives a failover; with
the default `w:1` a failover CAN roll your write back, because a former primary
that accepted writes the majority never saw must discard them when it rejoins.
Knowing exactly which knob buys which guarantee is the tell of experience.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO mongod, NO BSON, NO
network. We build a tiny document store — `Collection` — over Python dicts, an
`aggregate()` pipeline that runs $match/$group/$sort/$project stages, a replica
set with an oplog that models the `w:1` rollback vs the `w:majority` survival, and
a chunked shard model that shows a monotonic key creating a hot chunk. The state
machines and consistency arguments are the part being examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE DOCUMENT MODEL

A DOCUMENT is a JSON/BSON object (nested fields, arrays, no fixed schema). A
COLLECTION is a bag of documents (loosely, a "table" with no enforced schema).
There are NO JOINS in the relational sense (there is $lookup, but it is the slow
path, not the design goal). So you shape documents to match your READS.

b) THE STORAGE ENGINE: WiredTiger

WiredTiger stores each collection and index as a B+ TREE (not an LSM tree by
default). It uses document-level MVCC: readers see a consistent SNAPSHOT and do
not block writers. Durability comes from a write-ahead JOURNAL that is fsynced
every 100ms by default — which means on a `j:false` (un-journaled) write, up to
~100ms of acked-but-unjournaled writes are at risk if the process dies. A
CHECKPOINT flushes a consistent tree to disk every 60s; the journal is what
covers the gap between checkpoints on crash recovery.

c) THE CORE DECISION: EMBED vs REFERENCE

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

d) INDEXES

Without an index, a query is a COLLECTION SCAN (read every doc). A B-tree index
on a field turns it into a lookup. Compound indexes follow the ESR rule (Equality
fields, then Sort fields, then Range fields) and are PREFIX-usable (an index on
{a,b} also serves queries on {a}). Same tradeoff as SQL: indexes speed reads,
slow writes, cost space.

e) THE AGGREGATION PIPELINE

A sequence of STAGES, each transforming the stream of documents:
  $match   -> filter (like WHERE)               [put it FIRST to shrink the stream]
  $group   -> group by a key + accumulate ($sum, $avg, $max, ...) (like GROUP BY)
  $sort    -> order the results (like ORDER BY)
  $project -> reshape/select fields (like SELECT)
  $limit / $skip, $lookup (join), $unwind (explode arrays)...
The optimizer pushes $match/$project early. This is Mongo's analytics workhorse.

f) REPLICA SETS, THE OPLOG, AND DURABILITY

A REPLICA SET is one PRIMARY plus N SECONDARIES. All writes go to the primary; the
primary records each write in the OPLOG — a CAPPED COLLECTION (fixed-size ring) of
IDEMPOTENT operations. Idempotence is the trick that makes replay safe: an `$inc`
is rewritten in the oplog as an absolute `$set` to the resulting value, so
applying the same oplog entry twice on a secondary yields the same state.
Secondaries tail the primary's oplog and apply entries in order.

  ELECTIONS are Raft-like (replication protocol version 1): if the primary is
  unreachable, secondaries hold an election and a MAJORITY of voting members must
  agree on a new primary. No majority reachable -> no primary -> the set is
  read-only until quorum returns.

  WRITE CONCERN — what an ack promises:
    w:0        fire-and-forget; no ack at all.
    w:1        (historically the default) acked once the PRIMARY has it. Fast, but
               a failover can ROLL IT BACK.
    w:majority acked once a majority of members have it -> survives a failover.
    j:true     acked only after the write is in the on-disk JOURNAL (durable
               across a crash of that node), not just in memory.
    wtimeout   how long to wait for the write concern before returning an error
               (the write may still apply later — a timeout is not a rollback).

  READ CONCERN — what a read promises:
    local        whatever this node has, may be rolled back later.
    majority     only data acknowledged by a majority (cannot be rolled back).
    linearizable read-your-writes on the primary, strongest and slowest.
    snapshot     a consistent point-in-time view (used inside transactions).
  READ PREFERENCE routes the read: primary / secondaryPreferred / nearest (reading
  a secondary can return stale data — it lags the primary by the oplog delay).

  The combination that actually matters: `w:majority` writes + `readConcern:
  majority` reads is what prevents you from reading a write that will later be
  rolled back.

  ROLLBACK, precisely: suppose the primary accepts writes at `w:1`, acks the
  client, then partitions away before a majority replicates them. The set elects a
  new primary from the majority side, which never saw those writes. When the old
  primary rejoins, it finds its oplog has diverged and must ROLL BACK the writes
  the majority never accepted — the acked-but-unreplicated writes are gone.

g) SHARDING

Horizontal scale-out: split a collection across SHARDS by a SHARD KEY. The `mongos`
ROUTER sits in front; CONFIG SERVERS hold the chunk map; the collection's key
range is divided into CHUNKS that live on shards; a BALANCER moves chunks to even
out load.
  - A query that includes the shard key is TARGETED to one shard (fast).
  - A query WITHOUT it is a SCATTER-GATHER across all shards (slow).

  SHARD-KEY CHOICE DETERMINES EVERYTHING. HASHED sharding scatters writes evenly.
  RANGED sharding on a MONOTONIC key (a timestamp, an ObjectId whose high bits are
  time) sends every new insert to the TOP chunk — the same hot-partition skew as
  DynamoDB (Day 20). That top chunk grows, and if a single shard-key value has
  more data than the chunk size it becomes a JUMBO CHUNK the balancer CANNOT SPLIT
  or move, permanently pinning load to one shard.

h) TRANSACTIONS

Multi-document ACID transactions exist (replica sets since 4.0, sharded clusters
since 4.2), but they are the ESCAPE HATCH, not the default. They hold a snapshot
for their duration, default to a 60-second limit, and add contention and abort/
retry cost. If you find yourself needing them routinely, your document model is
wrong — model so that the unit of atomicity is a single document.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Flexible/evolving schemas and semi-structured data: content, catalogs, user
  profiles, event payloads where fields vary per document.
- Read patterns dominated by "fetch this aggregate whole" that you can serve with
  an embedded document in a single read.
- Horizontal scale-out where a good shard key gives you targeted queries.
- Rapid product iteration where you don't want a migration for every field add.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Heavy MULTI-DOCUMENT TRANSACTIONAL workloads (a ledger, double-entry
  accounting). Reach for a relational database (Postgres) where multi-row ACID is
  the default, not a costly opt-in.
- Anything needing SQL and JOINS across large collections. $lookup exists but is
  the slow path; if you join constantly you are fighting the engine — use Postgres.
- When you genuinely want a FIXED SCHEMA and referential integrity enforced by the
  database. Mongo's flexibility becomes a liability; a relational DB with
  constraints is the right tool.
- Analytics over large historical data — use a columnar warehouse / OLAP store
  (Day 30/31), not the aggregation pipeline over the operational cluster.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- REPLICATION LAG vs the OPLOG WINDOW — the RATIO is what matters and it is the
  3am page. If a secondary's lag approaches the time span the capped oplog holds,
  it is about to fall off the window and need a full initial resync.
- `opcounters` (insert/query/update/delete/getmore rates) — the workload shape.
- WiredTiger CACHE pressure: eviction rate and cache DIRTY % (dirty climbing
  toward the eviction trigger means writes are outpacing checkpoints); page faults.
- QUEUED readers/writers (lock/ticket contention) and TICKET exhaustion — the
  WiredTiger concurrency limit; queues growing is saturation.
- `scanned` vs `returned` (from explain / the profiler): a ratio far above 1 means
  a query is scanning many docs per result — a MISSING INDEX, the leading
  indicator of a slow-query incident.
- ELECTION count (frequent elections = instability) and CHUNK IMBALANCE across
  shards (a hot/ jumbo chunk).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Doesn't MongoDB lose writes / isn't it just web-scale?" (MISCONCEPTION)
   The honest, precise answer: with `w:majority` and `j:true` an acknowledged
   write does NOT get lost — it is on a majority of nodes and on disk before the
   ack. With the default-ish `w:1`, a failover CAN roll your write back, because a
   new primary elected from the majority never saw it. It is a knob, not a flaw;
   you choose durability vs latency per write.

Q: "Documents are schemaless, so I don't have to design anything?" (MISCONCEPTION)
   No. The access patterns still dictate your INDEXES and your SHARD KEY, and the
   embed-vs-reference decision is a real schema design. "No enforced schema" means
   the engine won't stop you from making a mess — not that design is optional.

Q: "Embed or reference?"
   Embed what is owned, bounded, and read together (one fast read, atomic
   single-doc write); reference what is shared, unbounded, or independently
   mutated (a second query / $lookup). Model for the query, not normal form.

Q: "How do you pick a shard key?"
   High cardinality, even write distribution, and present in your common queries
   so they target one shard. Avoid a monotonic key (timestamp/ObjectId) — it hot-
   spots the top chunk and can create an unsplittable jumbo chunk. Hashed sharding
   trades range-query locality for even spread.

Q: "What is the oplog and why is it capped?"
   A fixed-size ring of idempotent operations the primary records and secondaries
   replay. Capped so it can't grow unbounded; the trade is a bounded window — a
   secondary offline longer than the window falls off and needs a full resync.

Q: "When would you NOT choose MongoDB?"
   Multi-document transactional workloads (a ledger), anything needing SQL/joins
   across big collections, or where you want the database to enforce a fixed
   schema and referential integrity. Those are Postgres's job.

Q: "Are multi-document transactions a good default?"
   No. They hold a snapshot, default to a 60s limit, and add contention. Use them
   as an escape hatch; design so a single document is your unit of atomicity.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models: a document collection with single-field indexes and index-vs-
collscan; embed-vs-reference; the $match/$group/$sort/$project pipeline; a replica
set with an idempotent oplog that demonstrates a `w:1` write ROLLED BACK on
failover while a `w:majority` write SURVIVES; and a chunked/ranged shard model
where a monotonic key piles onto the top chunk. It omits BSON, the network, the
WiredTiger B+ tree and journal, the balancer/config servers, and real election
timing.
"""

from __future__ import annotations

import bisect
import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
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


# --- Replica set: oplog, write concern, and rollback -----------------------

@dataclass
class OplogEntry:
    """One idempotent operation. In real Mongo an `$inc` is rewritten to an
    absolute `$set` so replaying it is safe; here every entry is a plain set."""
    op_id: int
    term: int
    key: str
    value: Any


@dataclass
class RSNode:
    """A replica-set member: primary or secondary, with its own data + oplog."""
    name: str
    is_primary: bool = False
    alive: bool = True
    data: dict[str, Any] = field(default_factory=dict)
    oplog: list[OplogEntry] = field(default_factory=list)

    def apply(self, entry: OplogEntry) -> None:
        """Apply an oplog entry idempotently (replay-safe by op_id)."""
        self.data[entry.key] = entry.value
        if all(e.op_id != entry.op_id for e in self.oplog):
            self.oplog.append(entry)


class ReplicaSet:
    """One primary + N secondaries with an oplog.

    `write(w=1)` acks after only the primary has the entry (a failover can roll it
    back). `write(w='majority')` replicates to a majority before acking (survives a
    failover). `failover()` elects the longest-oplog survivor; `rejoin()` rolls
    back entries the new primary never saw — exactly the real rollback.
    """

    def __init__(self, node_names: list[str]):
        self.nodes = [RSNode(n, is_primary=(i == 0))
                      for i, n in enumerate(node_names)]
        self._next_op = 1
        self.term = 1

    @property
    def primary(self) -> RSNode:
        return next(n for n in self.nodes if n.is_primary and n.alive)

    def _secondaries(self) -> list[RSNode]:
        return [n for n in self.nodes if not n.is_primary]

    def _majority(self) -> int:
        return len(self.nodes) // 2 + 1

    def write(self, key: str, value: Any, w: Any = 1) -> int:
        """Apply a write with a given write concern. Returns the op id."""
        p = self.primary
        entry = OplogEntry(self._next_op, self.term, key, value)
        self._next_op += 1
        p.apply(entry)
        if w == "majority":
            need = self._majority() - 1          # besides the primary
            done = 0
            for s in self._secondaries():
                if s.alive and done < need:
                    s.apply(entry)
                    done += 1
            if done < need:
                raise RuntimeError("cannot satisfy w:majority: not enough members")
        return entry.op_id                       # w in {0,1}: only the primary has it

    def replicate(self) -> None:
        """Background streaming: bring alive secondaries fully up to date."""
        p = self.primary
        for s in self._secondaries():
            if s.alive:
                for e in p.oplog:
                    s.apply(e)

    def failover(self) -> RSNode:
        """Primary dies; elect the longest-oplog survivor if a majority is alive."""
        old = self.primary
        old.alive = False
        old.is_primary = False
        alive = [n for n in self.nodes if n.alive]
        if len(alive) < self._majority():
            raise RuntimeError("no majority alive -> no primary, set is read-only")
        self.term += 1
        winner = max(alive, key=lambda n: (len(n.oplog), n.name))
        winner.is_primary = True
        return winner

    def rejoin(self, node: RSNode) -> list[OplogEntry]:
        """A former primary rejoins: roll back entries the new primary lacks, then
        catch up. Returns the rolled-back entries (the lost writes)."""
        node.alive = True
        p = self.primary
        primary_ops = {e.op_id for e in p.oplog}
        rolled_back = [e for e in node.oplog if e.op_id not in primary_ops]
        node.oplog = [e for e in node.oplog if e.op_id in primary_ops]
        for e in rolled_back:                    # discard the diverged write
            node.data.pop(e.key, None)
        for e in p.oplog:                        # then sync forward
            node.apply(e)
        return rolled_back


# --- Ranged sharding: monotonic key -> hot chunk ----------------------------

@dataclass
class Chunk:
    """A contiguous shard-key range [lo, hi) owned by one shard."""
    lo: float
    hi: float
    shard: int
    count: int = 0


class RangeShardedCollection:
    """Ranged sharding. A key falls into the chunk whose [lo,hi) contains it. A
    MONOTONICALLY increasing key always exceeds the current maximum, so it piles
    into the TOP chunk — a hot shard the balancer cannot relieve by splitting a
    single-value jumbo chunk."""

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks

    def insert(self, key: float) -> Chunk:
        for c in self.chunks:
            if c.lo <= key < c.hi:
                c.count += 1
                return c
        top = self.chunks[-1]                    # above every bound -> top chunk
        top.count += 1
        return top

    def hottest(self) -> Chunk:
        return max(self.chunks, key=lambda c: c.count)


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


def demo_w1_write_can_be_rolled_back() -> None:
    print("\nDemo 6: a w:1 write is rolled back when the primary fails over")
    rs = ReplicaSet(["P", "S1", "S2"])
    rs.write("x", "committed", w="majority")     # on a majority (P + one secondary)
    rs.write("y", "risky", w=1)                  # ONLY on the primary

    old_primary = rs.primary                     # P
    new_primary = rs.failover()                  # P dies; a majority-side node wins
    assert new_primary.name in ("S1", "S2")
    assert new_primary.data.get("x") == "committed"   # majority write survived
    assert "y" not in new_primary.data                # w:1 write never replicated

    lost = rs.rejoin(old_primary)                # P comes back and must roll back
    assert [e.key for e in lost] == ["y"]
    assert "y" not in old_primary.data           # the acked w:1 write is GONE
    assert all("y" not in n.data for n in rs.nodes)
    print(f"  new primary {new_primary.name} kept 'x'; old primary rolled back "
          f"{[e.key for e in lost]} on rejoin")
    print("  [ok] w:1 acks after the PRIMARY only -> a failover can discard it")


def demo_majority_write_survives_failover() -> None:
    print("\nDemo 7: a w:majority write survives the same failover")
    rs = ReplicaSet(["P", "S1", "S2"])
    rs.write("balance", 200, w="majority")       # on a majority before ack

    new_primary = rs.failover()                  # P dies
    assert new_primary.data.get("balance") == 200
    # And it is durable through the old primary rejoining (nothing to roll back).
    lost = rs.rejoin(rs.nodes[0])
    assert lost == []
    rs.replicate()                               # the lagging secondary tails the oplog
    assert all(n.data.get("balance") == 200 for n in rs.nodes)
    print(f"  balance=200 present on the new primary {new_primary.name} and "
          f"nothing was rolled back")
    print("  [ok] w:majority + a majority election is what makes an acked write "
          "durable across failover")


def demo_monotonic_shard_key_creates_a_hot_chunk() -> None:
    print("\nDemo 8: a monotonic shard key piles every insert onto one chunk")
    # BAD: a monotonically increasing key (timestamp / ObjectId high bits).
    hot = RangeShardedCollection([
        Chunk(0, 25, 0), Chunk(25, 50, 1), Chunk(50, 75, 2),
        Chunk(75, float("inf"), 3),
    ])
    for ts in range(1000, 1050):                 # always beyond the last split
        hot.insert(float(ts))
    hottest = hot.hottest()
    assert hottest.shard == 3 and hottest.count == 50
    assert sum(c.count for c in hot.chunks[:-1]) == 0   # every other chunk idle
    print(f"  monotonic key: 50/50 inserts hit chunk {hottest.shard}; others idle")

    # GOOD: a well-distributed key spreads evenly across the chunks.
    even = RangeShardedCollection([
        Chunk(0, 25, 0), Chunk(25, 50, 1), Chunk(50, 75, 2), Chunk(75, 100, 3),
    ])
    for k in range(100):
        even.insert(float(k))
    assert all(c.count == 25 for c in even.chunks)
    print("  distributed key: 25 inserts per chunk (even)")
    print("  [ok] monotonic ranged keys hot-spot the top chunk (a jumbo chunk the "
          "balancer can't split) — the same skew as DynamoDB (Day 20)")


def demo_how_real_mongodb_differs() -> None:
    print(
        "\n[note] How the real system differs: real MongoDB stores BSON in a "
        "WiredTiger B+ tree with document-level MVCC snapshots, a WAL journal "
        "fsynced ~every 100ms, and 60s checkpoints; replica-set elections are a "
        "genuine Raft-like protocol with terms, heartbeats, and priority; the "
        "oplog is a real capped collection whose byte window (not our op count) "
        "bounds how long a secondary can be offline; sharding routes through "
        "mongos with config servers, a chunk balancer, and auto-splitting. This "
        "file models the oplog state machine (w:1 rollback vs w:majority survival) "
        "and the ranged-key hot-chunk skew — the parts an interview examines — not "
        "the storage engine, the network, or election timing."
    )


def main() -> None:
    demo_embed_vs_reference()
    demo_index_vs_collscan()
    demo_aggregation_pipeline()
    demo_pipeline_project()
    demo_sharding_targeted_vs_scatter()
    demo_w1_write_can_be_rolled_back()
    demo_majority_write_survives_failover()
    demo_monotonic_shard_key_creates_a_hot_chunk()
    demo_how_real_mongodb_differs()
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
# - DURABILITY IS A KNOB, not a verdict. w:1 acks after only the primary, so a
#   failover can ROLL BACK an acked write (a majority-elected new primary never
#   saw it; the old primary discards it on rejoin). w:majority + readConcern
#   majority is what prevents reading a write that will be rolled back; j:true adds
#   on-disk journal durability. WiredTiger journals fsync ~every 100ms.
# - Sharding scales by a SHARD KEY. Include it and a query targets one shard; omit
#   it and you scatter-gather. A MONOTONIC ranged key (timestamp/ObjectId) hot-
#   spots the top chunk and can create an unsplittable jumbo chunk — the named
#   pathology, same skew as DynamoDB (Day 20). Prefer high-cardinality/hashed keys.
# - The oplog is a CAPPED collection of idempotent ops; the 3am page is replication
#   lag approaching the oplog window (fall off it and a secondary needs a full
#   resync). Watch scanned-vs-returned for missing indexes and WiredTiger cache
#   dirty %. Multi-doc transactions exist but hold a snapshot with a 60s default —
#   the escape hatch, not the design; model so one document is the unit of atomicity.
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
# - MongoDB Manual — Write concern & Rollbacks — what w:1/w:majority/j:true
#   promise, and how a former primary rolls back un-replicated writes —
#   https://www.mongodb.com/docs/manual/reference/write-concern/
# - MongoDB Manual — Replica set oplog — the capped idempotent operation log,
#   the oplog window, and when a secondary needs a full resync —
#   https://www.mongodb.com/docs/manual/core/replica-set-oplog/
# =============================================================================
