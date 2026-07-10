"""
=============================================================================
Day 29b — Elasticsearch: Shards, Segments, Translog, Replication & Cluster Health
=============================================================================

Probed at: Amazon, Uber, Shopify, Elastic, Grab — anywhere ES runs as a
multi-node cluster in production. Day 29 covered the RETRIEVAL algorithm
(inverted index, BM25). This file covers the other half interviewers probe:
how a write actually becomes durable and searchable, how a cluster stays
correct while nodes fail, and how a query fans out across shards.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is no real Lucene, no
real network, no real disk fsync — everything below is plain Python objects
modeling the MECHANISM (buffer -> segment via refresh, translog durability,
primary/replica ack sequencing, cluster health as a function of shard
assignment) so the behavior is deterministic and you can reason about it in
an interview. Where Day 29's BM25 math genuinely ran, this file's "engine" is
a stand-in for one you cannot run in-process.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) SHARDS & REPLICAS. An INDEX is a logical grouping split into N PRIMARY
   SHARDS, fixed when the index is created; each shard is literally one
   Lucene index (its own segments, its own translog). A REPLICA is a full
   copy of a primary shard for HA and read scaling. You CAN add replicas to
   a live index. You CANNOT change the primary shard count in place — use
   _split / _shrink / reindex — because routing is a function of
   num_primary_shards (see route_shard below): change that number and every
   document's hash % N points at a different shard.

b) LUCENE SEGMENTS, REFRESH, NEAR-REAL-TIME. A write first lands in an
   in-memory buffer (and the translog, see (c)) — NOT yet searchable. A
   REFRESH (default refresh_interval=1s) turns that buffer into a new
   IMMUTABLE SEGMENT; only refreshed segments are searchable. This buffer ->
   segment lag is exactly why Elasticsearch is NEAR-real-time, not real-time.
   Segments are merged/compacted in the background to bound their count.
   Deletes are TOMBSTONES (a .del marker); the space is reclaimed only when a
   merge rewrites the segment. An UPDATE is delete + reindex under the hood.

        write -> [in-memory buffer] --refresh(~1s)--> [new segment] (searchable)
                        |
                        v
                  [translog] (durable immediately, independent of refresh)

c) TRANSLOG (write-ahead log). Every op is appended to the translog as it
   happens, so an un-refreshed write still survives a crash. A FLUSH fsyncs
   the Lucene commit point to disk and truncates the translog (the durable
   segments no longer need it replayed). A GET by document _id can be served
   straight from the buffer/translog before a refresh — it always reflects
   the latest write. A SEARCH cannot: it only sees refreshed segments.

d) THREE INDEXING STAGES: COORDINATING -> PRIMARY -> REPLICA, sequential.
     COORDINATING: hash the routing value (default _id) with murmur3,
       `shard = hash(routing) % num_primary_shards`, forward to that shard's
       current primary.
     PRIMARY: validate the write, apply it locally, then forward it to every
       IN-SYNC replica.
     REPLICA: apply it locally and ack back to the primary.
   The client is acked only after every remaining in-sync replica has acked.
   CORRECTNESS NOTE (a common garbled claim is "if the primary OR a replica
   goes down during replication, the client still gets the ack" — that is
   only half true):
     - If a REPLICA fails, the primary tells the master to drop it from the
       in-sync set, then acks the client using the remaining in-sync copies.
       The write is NOT lost and IS acked.
     - If the PRIMARY fails, the request is NOT acked. The master promotes
       an in-sync replica to primary and the CLIENT RETRIES the write. There
       is no such thing as "the client gets acked by a dead primary."

e) DISTRIBUTED SEARCH = QUERY THEN FETCH (two round trips).
     QUERY phase: the coordinating node broadcasts to one copy of every
       shard. Each shard finds matching doc IDs and scores them with LOCAL
       term statistics, returning only (doc_id, score) pairs for its top
       (from+size) hits — no document bodies yet.
     FETCH phase: the coordinating node globally merges/sorts all shards'
       hits, keeps the [from : from+size] window, then issues a multi-get to
       just the shards holding those specific top-K docs.
   Two round trips is the cost of scatter-gather. DEEP PAGINATION (a large
   `from`) is expensive because EVERY shard must compute and return
   `from+size` hits even though only `size` are ever used — cost grows with
   `from`, not `size`. Use search_after or a Point-In-Time (PIT) instead of
   paging deep with from/size. Also: because each shard scores with its OWN
   local term frequencies, scores can be slightly inconsistent across
   shards; dfs_query_then_fetch fixes this by aggregating global term stats
   first, at extra cost.

f) BKD TREES vs INVERTED INDEX vs DOC_VALUES. Text fields are indexed in the
   inverted index (Day 29). Numeric/date/geo_point fields are indexed as
   "points" in a BKD tree (efficient range/nearest-neighbor queries).
   DOC_VALUES are a columnar, on-disk, per-field structure built at index
   time specifically to back SORTING and AGGREGATIONS — which is why
   aggregations don't need to touch the inverted index at all.

g) CLUSTER HEALTH: GREEN / YELLOW / RED, defined purely by SHARD ASSIGNMENT:
     GREEN  = every primary AND every replica is assigned somewhere.
     YELLOW = every primary is assigned, but >=1 replica is unassigned.
     RED    = >=1 PRIMARY is unassigned -> that shard's data is unqueryable.
   CRITICAL CORRECTNESS NOTE: adding a node to a healthy cluster does NOT
   turn it yellow. Health is a function of assignment, not node count or
   activity. During REBALANCE, a shard RELOCATES: the source copy keeps
   serving reads/writes until the target copy is fully initialized, so the
   cluster stays GREEN throughout a relocation. YELLOW specifically means an
   unassigned REPLICA — e.g. a single-node cluster with
   number_of_replicas>=1 (there is nowhere to put the replica), or a node
   holding replicas dying. If a node holding PRIMARIES dies, the master
   promotes an in-sync replica to primary (no data loss) — but that new
   primary now has no replica of its own, so the cluster goes YELLOW until
   replicas are rebuilt elsewhere, then GREEN again.

h) NODE ROLES. MASTER-ELIGIBLE nodes hold cluster state/index metadata and
   run shard allocation + leader election among themselves — use a dedicated,
   ODD number of them to avoid split-brain. DATA nodes hold shards. INGEST
   nodes run transform pipelines before indexing. COORDINATING-ONLY nodes
   hold no data/master role and just absorb the HTTP fan-out/merge cost of
   query-then-fetch. Every node can coordinate by default; dedicating a role
   is an operational choice, not a hard requirement.

i) SHARD SIZING & ADAPTIVE REPLICA SELECTION. Aim for roughly 10-50 GB per
   shard (up to ~200M docs), and keep shards-per-node proportional to heap —
   a common rule of thumb is <=20 shards per GB of heap. Over-sharding wastes
   cluster-state and adds per-query overhead (every shard is a mini Lucene
   index with its own baseline cost); under-sharding makes rebalancing slow
   and caps write throughput per shard. Adaptive replica selection (the
   default since ES 6.1) routes a read to whichever shard copy has the best
   observed response time/queue depth, not plain round-robin.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Understanding this layer matters whenever you run ES beyond a single node:
  sizing a cluster, reasoning about write throughput (bounded by refresh +
  translog + replication, not just disk), or explaining "why did my search
  miss a doc I just wrote" (near-real-time) or "why is deep pagination slow."
- Multi-node deployments needing HA (replicas across nodes/zones), horizontal
  write/read scaling (more primary shards, more coordinating-only nodes), or
  predictable failover behavior (master-eligible quorum, replica promotion).
- Any interview question of the shape "walk me through what happens when you
  index a document" or "your cluster just went yellow, what do you check" —
  this is the mechanism those answers are built on.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- A single-node, low-traffic search box: you don't need to reason about
  shard counts, replica promotion, or cluster health colors at that scale —
  default settings and Day 29's retrieval math are enough.
- Don't treat replica count as a write-throughput knob: MORE replicas means
  MORE copies the primary must wait on before acking, which costs write
  latency, not free HA. Size replicas for read scaling/HA, shard count for
  write throughput.
- Don't use `from`/`size` pagination for "give me all N results" or infinite
  scroll past a few hundred/thousand hits — use search_after/PIT; the
  from+size-per-shard cost makes deep offsets a self-inflicted outage.
- Still not a system of record (Day 29's point stands): the distributed
  machinery here makes ES resilient as a SEARCH LAYER, not transactional —
  keep authoritative data elsewhere and reindex on drift.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
The 3am pager, roughly in priority order:

- CLUSTER STATUS COLOR (green/yellow/red) and unassigned_shards /
  relocating_shards counts — the single highest-level signal.
- INDEXING & SEARCH LATENCY plus REJECTED COUNTS on the write/search thread
  pools — a rising rejection count (queue full) is the page, not just slow
  latency.
- JVM HEAP USAGE & GC PAUSE TIME — sustained heap >75% is trouble; long GC
  pauses show up as latency spikes and can trigger node drops.
- SEGMENT COUNT & MERGE THROTTLING — too many small segments (merges falling
  behind) hurts search and indexing; heavy merge I/O throttling is a symptom
  of a write-heavy workload outrunning disk.
- TRANSLOG SIZE and REFRESH TIME — a growing translog means flushes aren't
  keeping up (durability risk + slow recovery); rising refresh time means
  segment creation is struggling to keep pace with writes.
- FIELD-DATA / CIRCUIT-BREAKER TRIPS — a breaker tripping means a query/agg
  tried to use more memory than allowed; better than an OOM, but a signal to
  fix the query or add capacity.
- DISK WATERMARKS — low (85%) throttles allocation to that node, high (90%)
  starts relocating shards off it, flood-stage (95%) forces the index
  READ-ONLY. Disk pressure is one of the few ways ES protects itself by
  degrading writes, so it deserves its own alert.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Why is Elasticsearch called 'near-real-time' instead of real-time?"
   Because a write is durable (in the translog) immediately, but only
   SEARCHABLE after the next refresh turns the in-memory buffer into a new
   Lucene segment — default refresh_interval is 1s. A GET by _id can read
   the buffer/translog directly and see the write instantly; a SEARCH cannot.

Q: "Walk me through what happens when you index a document."
   COORDINATING stage hashes the routing value (murmur3) mod the number of
   primary shards to find the target shard's primary. PRIMARY stage
   validates and applies the write locally, then forwards it to every
   in-sync replica. REPLICA stage applies it and acks back. The client is
   acked once every remaining in-sync replica has acked — not before.

Q: "What happens if a replica fails mid-write? What if the primary fails?"
   Replica failure: the primary asks the master to remove it from the
   in-sync set, then acks the client off the remaining in-sync copies —
   nothing is lost, the write IS acked. Primary failure: the write is NOT
   acked; the master promotes an in-sync replica to be the new primary and
   the client retries. These are different outcomes — don't collapse them
   into "the client gets acked either way," which is wrong.

Q: "Does adding a node to a healthy cluster make it yellow?"
   No — this is a common misconception. Health is defined purely by shard
   ASSIGNMENT (all primaries assigned = not red; all replicas assigned =
   green), not by node count or rebalancing activity. Adding a node can
   trigger shard RELOCATION, but during a relocation the source copy keeps
   serving until the target copy is fully initialized, so the cluster stays
   green throughout. Yellow specifically means an unassigned REPLICA — e.g.
   a single-node cluster with number_of_replicas>=1, or a node holding
   replicas going down.

Q: "Why is deep pagination with from/size expensive?"
   Because query-then-fetch requires EVERY shard to compute and return
   `from+size` hits so the coordinator can globally sort and slice — the
   work scales with `from`, not with the `size` you actually want. Page 1000
   at size 10 forces every shard to score and sort 10,010 hits. search_after
   (cursor-based) or a Point-In-Time avoid this by never asking for an
   absolute offset.

Q: "How would you scale write throughput vs. read availability?"
   Write throughput scales with more PRIMARY shards (parallelism across
   Lucene indices) — but that's fixed at index creation (_split/reindex to
   change it later). Read availability/HA scales with more REPLICAS, which
   you CAN add live — at the cost of the primary waiting on more in-sync
   acks per write.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a shard-routing hash that shows why resizing breaks routing; a Shard
with an in-memory buffer, immutable segments, and a translog (GET vs SEARCH
visibility); a ReplicationGroup modeling the coordinating/primary/replica ack
sequence under replica and primary failure; a Cluster health model that
corrects the "adding a node turns it yellow" misconception; and a
query-then-fetch scatter-gather with a deep-pagination cost demo.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from typing import Optional


# -----------------------------------------------------------------------------
# Shard routing: hash(routing) % num_primary_shards
# -----------------------------------------------------------------------------
def route_shard(doc_id: str, num_primary_shards: int) -> int:
    """Which primary shard owns this routing value?

    Real Elasticsearch hashes the routing value (default _id) with MURMUR3;
    we use zlib.crc32 (stdlib-only) for a deterministic hash. The algorithm
    doesn't matter for the interview point — what matters is that the shard
    is `hash(routing) % num_primary_shards`. Change num_primary_shards and
    the SAME doc_id maps to a DIFFERENT shard: that is exactly why you cannot
    add primary shards to a live index in place (use _split/_shrink/reindex,
    which rebuild the mapping instead of mutating it).
    """
    if num_primary_shards <= 0:
        raise ValueError("num_primary_shards must be positive")
    return zlib.crc32(doc_id.encode("utf-8")) % num_primary_shards


# -----------------------------------------------------------------------------
# Lucene segments + in-memory buffer + translog, all inside one Shard
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Segment:
    """An immutable, searchable unit produced by a refresh. Real Lucene
    segments are compressed on-disk files with their own postings lists;
    here a segment is just a frozen snapshot of doc_id -> text."""
    docs: dict[str, str]


class Shard:
    """One Lucene index: an in-memory buffer, immutable segments, a translog.

    index()/delete() append to the translog immediately (durable) and land in
    the buffer (NOT searchable). refresh() promotes the buffer to a new
    segment (NOW searchable). flush() fsyncs the commit point and truncates
    the translog. get() can see the buffer/translog; search() only sees
    refreshed segments — the crux of "near-real-time."
    """

    def __init__(self) -> None:
        self._buffer: dict[str, str] = {}
        self._segments: list[Segment] = []
        self._translog: list[tuple] = []
        self._deleted: set[str] = set()

    def index(self, doc_id: str, text: str) -> None:
        self._translog.append(("index", doc_id, text))
        self._buffer[doc_id] = text
        self._deleted.discard(doc_id)

    def delete(self, doc_id: str) -> None:
        """A tombstone: the id is marked deleted; space is reclaimed only
        when a background merge rewrites the segment that holds it."""
        self._translog.append(("delete", doc_id))
        self._deleted.add(doc_id)
        self._buffer.pop(doc_id, None)

    def refresh(self) -> int:
        """Buffer -> new immutable segment. Returns the new segment count.
        This is the operation that makes recent writes SEARCHABLE."""
        if self._buffer:
            self._segments.append(Segment(dict(self._buffer)))
            self._buffer.clear()
        return len(self._segments)

    def flush(self) -> int:
        """fsync the Lucene commit point; truncate the translog. Returns how
        many translog ops were truncated (what a crash before this point
        would have had to replay)."""
        n = len(self._translog)
        self._translog.clear()
        return n

    def get(self, doc_id: str) -> Optional[str]:
        """GET by id: checks the buffer (freshest) then segments — can see a
        write that has NOT been refreshed yet, unlike search()."""
        if doc_id in self._deleted:
            return None
        if doc_id in self._buffer:
            return self._buffer[doc_id]
        for segment in reversed(self._segments):
            if doc_id in segment.docs:
                return segment.docs[doc_id]
        return None

    def search(self, term: str) -> list[str]:
        """SEARCH only sees refreshed segments — never the in-memory buffer.
        A doc is invisible to search until the next refresh."""
        term = term.lower()
        hits = {
            doc_id
            for segment in self._segments
            for doc_id, text in segment.docs.items()
            if doc_id not in self._deleted and term in text.lower()
        }
        return sorted(hits)

    @property
    def translog_size(self) -> int:
        return len(self._translog)

    @property
    def segment_count(self) -> int:
        return len(self._segments)


# -----------------------------------------------------------------------------
# Replication: coordinating -> primary -> replica ack sequencing
# -----------------------------------------------------------------------------
@dataclass
class _Replica:
    replica_id: str
    alive: bool = True
    data: dict[str, str] = field(default_factory=dict)


class ReplicationGroup:
    """One shard's primary + its replicas, modeling the write path.

    index() runs the three sequential stages: COORDINATING (assumed already
    routed here), PRIMARY (apply locally, then forward), REPLICA (apply and
    ack). The client is acked only after every remaining IN-SYNC replica has
    applied the write. A replica that fails is dropped from the in-sync set
    and the write still acks. If the primary itself is down, the write is
    NOT acked at all — the caller must retry after a promotion.
    """

    def __init__(self, replica_ids: list[str]) -> None:
        self.primary_alive = True
        self.primary_data: dict[str, str] = {}
        self.replicas: dict[str, _Replica] = {
            rid: _Replica(rid) for rid in replica_ids
        }
        self.in_sync: set[str] = set(replica_ids)

    def index(self, doc_id: str, text: str) -> bool:
        """Returns True iff the write was acked to the client."""
        # PRIMARY stage.
        if not self.primary_alive:
            # NOT acked: the master must promote a replica; client retries.
            return False
        self.primary_data[doc_id] = text
        # REPLICA stage: forward to every currently in-sync replica.
        for rid in list(self.in_sync):
            replica = self.replicas[rid]
            if replica.alive:
                replica.data[doc_id] = text
            else:
                # Primary tells the master to drop it from the in-sync set;
                # the write still proceeds and acks off the rest.
                self.in_sync.discard(rid)
        return True

    def kill_replica(self, rid: str) -> None:
        self.replicas[rid].alive = False

    def kill_primary(self) -> None:
        self.primary_alive = False

    def promote(self, rid: str) -> None:
        """Master promotes an in-sync replica to primary after a primary
        failure; the new primary starts with no replica of its own."""
        self.primary_alive = True
        self.primary_data = dict(self.replicas[rid].data)
        del self.replicas[rid]
        self.in_sync.discard(rid)


# -----------------------------------------------------------------------------
# Cluster health: a pure function of shard assignment
# -----------------------------------------------------------------------------
@dataclass
class ShardGroup:
    shard_id: int
    primary_assigned: bool = True
    replicas_desired: int = 1
    replicas_assigned: int = 1


class Cluster:
    """health() is purely a function of assignment — NOT of node count or
    rebalancing activity. That is the misconception this class corrects."""

    def __init__(self, shard_groups: list[ShardGroup]) -> None:
        self.shards = shard_groups
        self.nodes: list[str] = []

    def add_node(self, node_id: str) -> None:
        """Adding capacity does not, by itself, unassign anything. A
        rebalance may RELOCATE shards afterward, but the source copy keeps
        serving until the target copy is fully initialized, so health is
        unaffected by relocation in flight."""
        self.nodes.append(node_id)

    def health(self) -> str:
        if any(not sg.primary_assigned for sg in self.shards):
            return "red"
        if any(sg.replicas_assigned < sg.replicas_desired for sg in self.shards):
            return "yellow"
        return "green"


# -----------------------------------------------------------------------------
# Distributed search: query-then-fetch + deep pagination cost
# -----------------------------------------------------------------------------
def query_then_fetch(
    shard_hits: list[list[tuple[str, float]]], from_: int, size: int
) -> tuple[list[tuple[str, float]], int]:
    """Two-phase scatter-gather search over per-shard local hits.

    QUERY (round trip 1): each shard already scored its docs locally (that's
    `shard_hits[i]`); it hands back only its top (from_+size) (doc_id, score)
    pairs — no document bodies.
    FETCH (round trip 2): the coordinator globally merges/sorts all shards'
    hits and slices out [from_ : from_+size] — modeling the multi-get of just
    those top-K docs.
    Returns (page, round_trips). round_trips is always 2 regardless of shard
    count: the fan-out happens in parallel within each phase.
    """
    merged: list[tuple[str, float]] = []
    for hits in shard_hits:
        merged.extend(sorted(hits, key=lambda h: -h[1])[: from_ + size])
    merged.sort(key=lambda h: -h[1])
    page = merged[from_ : from_ + size]
    return page, 2


def deep_pagination_work(num_shards: int, from_: int, size: int) -> int:
    """Total hits every shard must compute+return for one from/size page.

    Cost is num_shards * (from_+size) — it grows with the OFFSET, not just
    the page size. This is why deep from/size pagination is expensive and
    why search_after / a Point-In-Time (PIT) are the recommended alternative.
    """
    return num_shards * (from_ + size)


# =============================================================================
# DEMOS
# =============================================================================

def demo_route_shard_is_stable_and_breaks_on_resize() -> None:
    """Routing is deterministic for a fixed shard count, but resizing the
    index remaps almost every document — why shard count can't change live."""
    assert route_shard("user-42", 4) == route_shard("user-42", 4)   # stable
    doc_ids = [f"doc-{i}" for i in range(200)]
    before = {d: route_shard(d, 4) for d in doc_ids}
    after = {d: route_shard(d, 8) for d in doc_ids}          # resized 4 -> 8
    remapped = sum(1 for d in doc_ids if before[d] != after[d])
    # A large majority land on a different shard once N changes.
    assert remapped >= len(doc_ids) * 0.5, remapped
    print(f"[ok] routing is stable for fixed N, but resizing 4->8 shards "
          f"remapped {remapped}/{len(doc_ids)} docs (why shard count is fixed)")


def demo_shard_get_before_search_near_real_time() -> None:
    """GET sees an unrefreshed write; SEARCH does not, until refresh()."""
    shard = Shard()
    shard.index("d1", "near real time search")
    assert shard.get("d1") == "near real time search"    # buffer/translog
    assert shard.search("real") == []                    # not yet a segment
    assert shard.translog_size == 1
    shard.refresh()
    assert shard.search("real") == ["d1"]                 # now searchable
    assert shard.segment_count == 1
    print("[ok] GET saw the write immediately; SEARCH only after refresh() "
          "(near-real-time, not real-time)")


def demo_flush_truncates_translog() -> None:
    """flush() fsyncs the commit point and empties the translog."""
    shard = Shard()
    shard.index("d1", "alpha")
    shard.index("d2", "beta")
    shard.refresh()
    assert shard.translog_size == 2
    truncated = shard.flush()
    assert truncated == 2
    assert shard.translog_size == 0
    # Docs remain fully readable via segments after the flush.
    assert shard.get("d1") == "alpha" and shard.search("beta") == ["d2"]
    print("[ok] flush() fsynced the commit point and truncated the translog "
          "(2 ops); segments still serve reads")


def demo_replica_failure_still_acks() -> None:
    """A dead replica is dropped from the in-sync set; the write still acks."""
    group = ReplicationGroup(["r1", "r2"])
    assert group.index("d1", "x") is True
    assert group.in_sync == {"r1", "r2"}
    group.kill_replica("r1")
    acked = group.index("d2", "y")
    assert acked is True                          # still acked
    assert group.in_sync == {"r2"}                 # r1 dropped from in-sync
    assert "d2" not in group.replicas["r1"].data
    assert group.replicas["r2"].data["d2"] == "y"
    print("[ok] replica r1 failed mid-write -> dropped from in-sync, "
          "write still acked off r2")


def demo_primary_failure_not_acked() -> None:
    """A dead primary means the write is NOT acked; promotion is required."""
    group = ReplicationGroup(["r1"])
    group.kill_primary()
    acked = group.index("d1", "x")
    assert acked is False                          # NOT acked
    assert "d1" not in group.primary_data
    # Master promotes r1; the retried write now succeeds against the new primary.
    group.promote("r1")
    assert group.index("d1", "x") is True
    assert group.primary_data["d1"] == "x"
    print("[ok] primary failed -> write NOT acked; after promotion, the "
          "retried write succeeds")


def demo_adding_a_node_stays_green() -> None:
    """Fixes the misconception: adding a node to a green cluster stays green."""
    cluster = Cluster([ShardGroup(0), ShardGroup(1)])
    assert cluster.health() == "green"
    cluster.add_node("node-2")
    assert cluster.health() == "green"             # NOT yellow
    print("[ok] adding a node to a healthy cluster stayed GREEN "
          "(health depends on shard assignment, not node count)")


def demo_replica_loss_is_yellow() -> None:
    """An unassigned replica (all primaries fine) -> yellow."""
    cluster = Cluster([ShardGroup(0), ShardGroup(1)])
    cluster.shards[0].replicas_assigned = 0         # replica unassigned
    assert cluster.health() == "yellow"
    print("[ok] shard 0's replica unassigned, all primaries fine -> YELLOW")


def demo_primary_loss_is_red() -> None:
    """An unassigned primary -> red (that shard's data is unqueryable)."""
    cluster = Cluster([ShardGroup(0), ShardGroup(1)])
    cluster.shards[0].primary_assigned = False
    assert cluster.health() == "red"
    print("[ok] shard 0's primary unassigned -> RED (its data is unqueryable)")


def demo_query_then_fetch_two_round_trips() -> None:
    """Merge per-shard local hits into one globally ranked page in 2 hops."""
    shard_a = [(f"a-{i}", float(20 - i)) for i in range(10)]
    shard_b = [(f"b-{i}", float(15 - i)) for i in range(10)]
    page, round_trips = query_then_fetch([shard_a, shard_b], from_=0, size=5)
    assert round_trips == 2
    assert [doc for doc, _ in page] == ["a-0", "a-1", "a-2", "a-3", "a-4"]
    print(f"[ok] query-then-fetch merged 2 shards into a global top-5 page "
          f"in {round_trips} round trips: {page}")


def demo_deep_pagination_cost_grows() -> None:
    """from+size cost scales with the OFFSET, not the page size."""
    shallow = deep_pagination_work(num_shards=4, from_=0, size=10)
    deep = deep_pagination_work(num_shards=4, from_=10_000, size=10)
    assert shallow == 40
    assert deep == 40_040
    assert deep > shallow
    print(f"[ok] deep pagination work grows with `from`: page 0 costs "
          f"{shallow} hits computed, from=10000 costs {deep} "
          f"(use search_after/PIT instead)")


def demo_how_real_elasticsearch_differs() -> None:
    """One honest print about the gap between this model and production ES."""
    print(
        "[note] How the real system differs: real Elasticsearch shards are "
        "actual Lucene indices with compressed on-disk segments, skip lists, "
        "and FST term dictionaries; refresh/flush/merge are tuned background "
        "threads, not instant calls; replication uses sequence numbers and "
        "primary terms to reconcile state after a real network partition "
        "(not just an alive/dead flag); and cluster health, allocation, and "
        "master election run through a real distributed consensus protocol "
        "(a Raft-like protocol since ES 7) coordinated by master-eligible "
        "nodes. This file models the sequencing and assignment logic, not "
        "the storage engine or the consensus layer."
    )


def main() -> None:
    demo_route_shard_is_stable_and_breaks_on_resize()
    demo_shard_get_before_search_near_real_time()
    demo_flush_truncates_translog()
    demo_replica_failure_still_acks()
    demo_primary_failure_not_acked()
    demo_adding_a_node_stays_green()
    demo_replica_loss_is_yellow()
    demo_primary_loss_is_red()
    demo_query_then_fetch_two_round_trips()
    demo_deep_pagination_cost_grows()
    demo_how_real_elasticsearch_differs()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A write is durable via the TRANSLOG immediately but only SEARCHABLE after
#   the next REFRESH turns the buffer into an immutable Lucene SEGMENT
#   (default ~1s) — this buffer->segment lag is why ES is near-real-time.
#   GET (by _id) can read the buffer/translog directly; SEARCH cannot.
# - Indexing has three sequential stages: COORDINATING (route by hash(routing)
#   % num_primary_shards) -> PRIMARY (apply, forward) -> REPLICA (apply, ack).
#   A failed REPLICA is dropped from the in-sync set and the write still acks;
#   a failed PRIMARY means the write is NOT acked until a replica is promoted.
# - Cluster health is a pure function of SHARD ASSIGNMENT: red = an unassigned
#   primary, yellow = an unassigned replica, green = everything assigned.
#   Adding a node or a shard RELOCATING does NOT turn a green cluster yellow.
# - Distributed search is QUERY THEN FETCH: shards score locally and return
#   IDs (round trip 1), the coordinator globally sorts and multi-gets the
#   winners (round trip 2). Deep from/size pagination is expensive because
#   every shard must compute from+size hits — use search_after/PIT instead.
# - You can add REPLICAS to a live index but not PRIMARY SHARDS, because
#   routing is hash(routing) % num_primary_shards — changing N remaps
#   (almost) every document, so resizing needs _split/_shrink/reindex.
# - Text is inverted-indexed; numeric/date/geo fields use BKD trees; sorting
#   and aggregations read columnar DOC_VALUES, not the inverted index.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Elasticsearch Guide — "Near real-time search" (refresh, why writes aren't
#   instantly searchable) —
#   https://www.elastic.co/guide/en/elasticsearch/reference/current/docs-refresh.html
# - Elasticsearch Guide — "Translog" (write-ahead log, flush, durability) —
#   https://www.elastic.co/guide/en/elasticsearch/reference/current/index-modules-translog.html
# - Elasticsearch Guide — "Reading and writing documents" (the coordinating /
#   primary / replica indexing sequence and replica failure handling) —
#   https://www.elastic.co/guide/en/elasticsearch/reference/current/docs-replication.html
# - Elasticsearch Guide — "Paginate search results" (from/size cost,
#   search_after, Point-In-Time) —
#   https://www.elastic.co/guide/en/elasticsearch/reference/current/paginate-search-results.html
# - Elasticsearch Guide — "Cluster health" (green/yellow/red semantics) —
#   https://www.elastic.co/guide/en/elasticsearch/reference/current/cluster-health.html
# =============================================================================
