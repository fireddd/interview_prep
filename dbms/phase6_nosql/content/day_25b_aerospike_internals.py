"""
=============================================================================
Day 25b — Aerospike Internals: Digests, Sprigs, Hybrid Memory & AP/SC
=============================================================================

Probed at: Uber, ad-tech/RTB shops (The Trade Desk, Criteo-style), Snap,
Aerospike itself, and any "single-digit-ms at massive QPS" system design round.

Day 25 covered Aerospike/Cassandra at the level of "index in RAM, data on
flash." This file goes one level deeper into HOW Aerospike specifically does
it: the digest, the partition map, the primary-index SPRIG structure, the
hybrid memory architecture, deterministic succession (no election!), and the
AP/SC consistency choice per namespace. Several of these are exactly where
people misremember the mechanism in interviews — this file calls those out.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No real cluster, no RIPEMD-160
C extension, no NVMe device, no Paxos wire protocol. We model the DECISIONS
each mechanism makes — digest -> partition, succession-list computation,
sprig depth, generation-based CAS, durable-delete tombstones, AP vs SC
behavior under a network split — with plain Python so the logic is
deterministic and asserted, not just narrated.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THREE LAYERS. Aerospike is usually drawn as three cooperating layers:
     - CLUSTER-AWARE CLIENT: lives in your app process, holds the partition
       map, and routes each request directly to the owning node.
     - CLUSTERING & DATA DISTRIBUTION: cluster membership (Paxos-based),
       the partition map, succession lists, migrations/rebalancing.
     - HYBRID STORAGE: per-node engine — primary index in RAM, data on
       SSD/DRAM/PMem, log-structured writes, defrag, eviction.

b) DATA MODEL -> SQL MAPPING.
     namespace  ~= database   : a POLICY + STORAGE container — storage
                                 engine, replication factor, default-ttl,
                                 AP/SC mode are all set per namespace.
     set        ~= table      : schemaless and OPTIONAL — a record with no
                                 set belongs to the implicit "null set."
     record     ~= row        : one primary key, a generation, a TTL, bins.
     bin        ~= column     : schemaless and typed by VALUE (not by
                                 column), including CDTs (list/map) and
                                 special types GeoJSON and HyperLogLog.

c) RECORD METADATA.
     - GENERATION: a per-record version COUNTER (not a global sequence).
       Every write increments it. Clients use it for optimistic-concurrency
       CAS via an `expectedGeneration` policy: "write only if the generation
       I last read is still current," else fail and let the caller retry.
     - TTL: reset to the namespace/bin default on every ordinary write by
       default; a client can set an update policy that changes bins WITHOUT
       resetting the TTL (e.g. a counter bump that shouldn't extend expiry).
     - LAST-UPDATE-TIME (LUT): a server-internal timestamp, not generally a
       client-facing CAS key. It drives eviction ordering and is the tie-
       breaker XDR (cross-DC replication) uses for conflict resolution.

d) PRIMARY INDEX + SPRIGS.
     The client hashes (namespace, set, key) into a 20-byte DIGEST (real
     Aerospike: RIPEMD-160). 12 BITS OF THAT DIGEST select one of exactly
     4096 partitions. Say the order out loud: HASH FIRST, then take bits of
     the resulting digest — some sources garble this as "take 12 bits of the
     key, then hash," which is backwards and would make placement depend on
     the RAW key rather than a uniformly-distributed digest.

     Each partition's in-RAM primary index is subdivided into SPRIGS —
     shallow red-black trees, count controlled by `partition-tree-sprigs`.
     Sprigs buy three things: (a) shallower trees per sprig -> fewer
     comparisons per lookup, (b) one lock per sprig -> finer-grained
     locking, less contention under concurrent access, (c) independent,
     parallelizable traversal for scans/queries across sprigs. Each entry
     is ~64 bytes in RAM: metadata + a device pointer (block id, offset,
     size) — no bin data lives in the index. Tradeoff: more sprigs is
     shallower and more concurrent, but costs more RAM overhead per
     partition (more tree-root bookkeeping).

     CORRECTNESS NOTE: the primary index is NOT a flat hash table of
     records and NOT itself a B-tree. It is digest -> partition (a hash),
     then a red-black tree (a sprig) WITHIN that partition. Aerospike's
     SECONDARY indexes ARE B-trees, held in RAM by default — a different
     structure for a different purpose (query by bin value, not by key).
     Geospatial queries use a GEOHASH/CELL scheme layered on the secondary
     index (cover a region with cells, query cell ranges) — NOT an R-tree.
     If you hear "Aerospike uses an R-tree for geo," that's the misconception
     to correct.

e) HYBRID MEMORY ARCHITECTURE. Index in DRAM; DATA on NVMe SSD (or DRAM, or
     PMem) — configurable PER NAMESPACE. Writes are LOG-STRUCTURED: a write
     is a copy-on-write append into a new block, never an in-place update.
     Two background jobs keep this healthy: the DEFRAGMENTER reclaims write
     blocks whose live-record fraction has fallen below a threshold (too
     many superseded/expired records in that block), and the EVICTOR drops
     expired records (and, under memory pressure, evicts by TTL priority)
     once usage passes a high-water mark.

     CORRECTNESS NOTE: this is NOT MVCC. Only ONE version of a record is
     ever readable through the index at a time. Old copies left behind by
     copy-on-write are dead bytes sitting in old blocks, invisible until
     defrag reclaims the block — there is no "read an older snapshot."

f) DATA DISTRIBUTION: THE PARTITION MAP. For each of the 4096 partitions, a
     SUCCESSION LIST orders every node in the cluster: the first entry is
     MASTER, the next (replication-factor - 1) are REPLICAS, the rest are a
     succession TAIL (candidates if more nodes drop).

     CORRECTNESS NOTE — the single most important fix in this file: master
     ownership is NOT elected. The succession list is computed
     DETERMINISTICALLY by hashing (partition_id, node_id) for every node and
     sorting — every node and every client, given the same cluster
     membership, derive the IDENTICAL list independently. When a node fails,
     the next node already at position 2 in everyone's already-computed list
     simply becomes master. No election, no consensus round, no per-partition
     Paxos. Paxos is used exactly once per membership change, and only for
     CLUSTER MEMBERSHIP — agreeing on which nodes are in the cluster right
     now, which produces a new cluster key / partition-map version that every
     node then plugs into the SAME deterministic succession formula. A
     common wrong claim is "one of the nodes runs Paxos to elect a new leader
     for the partition" — that conflates membership consensus with partition
     mastership, which needs no consensus at all.

g) CLIENT ROUTING. The client connects to one SEED node, downloads the
     partition map and node list, then LOCALLY computes digest -> partition
     -> master for every subsequent request. This is ONE HOP — the client
     talks directly to the owning node, no proxy in the steady state. Each
     client polls every node's partition-map VERSION roughly once a second;
     when the cluster changes, the version bumps and the client rebuilds its
     map. During that brief stale window, a request that lands on the wrong
     node is not failed — the SERVER PROXIES it internally to the correct
     node, trading one extra hop for correctness until the client catches up.

h) TWO NETWORK CHANNELS. HEARTBEAT: pure liveness pings between nodes;
     repeated misses evict a node from the cluster and trigger reclustering
     (a new membership round, a new partition map). FABRIC: the data-plane
     channel carrying replication writes, migration traffic (partition
     rebalancing after membership changes), and proxied requests. Keeping
     these separate means a burst of migration traffic can't starve
     heartbeats into false node evictions.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Single-digit-millisecond, predictable-tail-latency KV/document access at
  very high QPS: ad-tech real-time bidding, feature stores, session/profile
  stores, fraud-signal lookups.
- Datasets far bigger than RAM budget but too latency-sensitive for a pure
  disk-oriented store — the hybrid DRAM-index/SSD-data split is the reason
  to reach for Aerospike specifically over Redis (all-RAM) or Cassandra
  (LSM on disk with higher read amplification).
- Namespaces with different consistency needs side by side: AP for
  best-effort caches/counters, SC for money-adjacent records — set per
  namespace, not per cluster.
- Cross-datacenter active-active serving with tunable, hot-key-aware
  replication (XDR).

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Rich secondary-index / ad-hoc analytical querying, joins, or complex
  aggregations — this is a KV/document store with narrow secondary-index and
  query support, not an analytical engine.
- Strict linearizability across arbitrary multi-key transactions — Aerospike
  gives per-record CAS (generation) and namespace-level SC, not general
  multi-record ACID transactions like a relational database.
- Small datasets / low QPS where the hybrid architecture's operational cost
  (device layout, defrag/eviction tuning, cluster ops) isn't earning its
  keep — a simpler KV store or even Postgres is less to operate.
- Workloads that need durable, rich schema validation server-side — bins are
  schemaless by design, which pushes validation into the application.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- cluster_size and cluster_key changes — an unexpected size drop or a churn
  of cluster_key means nodes are flapping in/out (check heartbeat health).
- migrations_remaining — should be 0 in steady state; a stuck non-zero value
  means rebalancing after a membership change never finished.
- client_read/write_success, _error, _timeout, and latency percentiles
  (p99/p999) — the direct "is serving healthy" signal.
- query_success / query_fail on secondary-index queries.
- device/disk latency on the storage layer — hybrid memory means a slow SSD
  shows up directly in read tail latency.
- memory and disk high-water marks, plus evicted/expired object counts — an
  eviction storm means the namespace is undersized for its data + TTLs.
- XDR family: xdr_lag (how far behind the remote DC is), xdr_ship_success /
  xdr_ship_fail, xdr_queue depth (backlog), xdr_throughput, and
  xdr_hot_key_count (how much a few hot records are being throttled/batched).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Walk me through how a key gets to a partition."
   Hash (namespace, set, key) into a digest first (RIPEMD-160, 20 bytes),
   THEN take 12 bits of that digest to select one of 4096 fixed partitions.
   Hash-then-slice, never slice-then-hash — slicing the raw key first would
   throw away the uniform distribution the hash was for.

Q: "Is the primary index a B-tree, like a normal database index?"
   No. It's a hash from digest to one of 4096 partitions, and within a
   partition a red-black tree called a SPRIG (several sprigs per partition
   for shallower depth + finer locking). Aerospike's SECONDARY indexes are
   the B-trees; don't conflate the two structures.

Q: "How does Aerospike handle geospatial queries — R-tree?"
   No — geohash/cell decomposition on top of the secondary index: cover the
   query region with cells, then range-query those cell values. No R-tree in
   the picture.

Q: "A node dies. Who becomes the new master for its partitions, and how?"
   Nobody is elected. The succession list for every partition is already
   computed deterministically (hash(partition_id, node_id), sorted) by every
   node and every client from the current cluster membership. The next node
   already in that list is simply promoted — mechanical, not a vote. Paxos
   only ran earlier, once, to agree on cluster MEMBERSHIP after the failure
   was detected; it never runs per-partition.

Q: "How do you prevent two concurrent writers from silently overwriting each
   other's update (lost update)?"
   The GENERATION counter: read a record, note its generation, write back
   with `expectedGeneration` set to that value. If someone else wrote in
   between, the generation moved and your write is rejected — retry by
   re-reading. It's optimistic concurrency control, not a lock.

Q: "I deleted a record but after a node restart it came back. Why?"
   You did a non-durable delete: it only removed the in-RAM index entry.
   The old bytes were still on disk in an unreclaimed block, so a COLD START
   rebuild-index-from-disk resurrected it (a "zombie record"). A DURABLE
   delete writes a tombstone (digest + LUT + generation, no bins) that wins
   conflict resolution and reloads correctly on cold start; SC namespaces
   require durable deletes for exactly this reason.

Q: "AP or SC for this namespace — how do you decide, and what actually
   changes under a network partition?"
   AP keeps every sub-cluster writable; on healing, last-write-wins by
   LUT/generation, so a concurrent write on the "losing" side is discarded —
   fine for caches/counters, not fine for money. SC pins intended membership
   with a ROSTER and tracks ownership changes with REGIME numbers; only the
   sub-cluster that actually holds master+replicas per the roster may serve
   a partition, and everyone else returns "partition unavailable" instead of
   diverging. SC writes replicate synchronously before ack; reads default to
   session consistency, with linearizable reads available at extra cost.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a digest+partition-id function pair (hash-then-slice, honestly not
RIPEMD-160), a deterministic succession-list computation showing no-election
promotion, a Sprig/PrimaryIndex depth model, generation-based CAS, a durable-
vs-non-durable delete + cold-start model, and AP-diverges vs SC-refuses under
a simulated network split.
"""

from __future__ import annotations

import bisect
import hashlib
import math
from dataclasses import dataclass, field
from typing import Any, Optional

NUM_PARTITIONS = 4096  # 2**12 -- exactly 12 bits of the digest


# -----------------------------------------------------------------------------
# Digest -> partition. HASH FIRST, then take bits of the digest (not the key).
# -----------------------------------------------------------------------------
def digest(namespace: str, set_name: str, key: Any) -> bytes:
    """(namespace, set, key) -> a 20-byte digest.

    Real Aerospike uses RIPEMD-160 (also a 20-byte digest). We use SHA-1 here
    purely as a stdlib-portable stand-in with the same 20-byte width — RIPEMD-
    160 support in hashlib depends on the OpenSSL "legacy" provider and isn't
    guaranteed available everywhere. The MECHANISM this file teaches (hash the
    whole (ns, set, key) tuple, then slice bits of the RESULT) is identical.
    """
    payload = f"{namespace}\x00{set_name}\x00{key}".encode()
    return hashlib.sha1(payload).digest()  # 20 bytes, same width as RIPEMD-160


def partition_id(d: bytes) -> int:
    """12 bits OF THE DIGEST select one of 4096 partitions.

    We take the first 16 bits (2 bytes) of the digest, big-endian, then keep
    the top 12 of those 16 bits. Order matters: the digest is computed FIRST
    from the full key; we never slice the raw key before hashing.
    """
    first_16_bits = int.from_bytes(d[:2], "big")
    return first_16_bits >> 4  # drop the low 4 bits -> value in [0, 4096)


# -----------------------------------------------------------------------------
# Succession list: deterministic, no election.
# -----------------------------------------------------------------------------
def _succession_key(pid: int, node_id: str) -> bytes:
    """Stable sort key for (partition_id, node_id) -- hashlib, not Python's
    salted hash(), so the order is identical across processes and runs."""
    return hashlib.sha1(f"{pid}:{node_id}".encode()).digest()


def succession_list(pid: int, node_ids: list[str]) -> list[str]:
    """Every node/client derives this SAME list independently -- no vote.

    Position 0 = master. Positions [1, replication_factor) = replicas. The
    rest is the succession tail (next-in-line candidates on further failure).
    """
    return sorted(node_ids, key=lambda n: _succession_key(pid, n))


# -----------------------------------------------------------------------------
# Primary index: partition -> sprigs (shallow red-black trees).
# -----------------------------------------------------------------------------
@dataclass
class Sprig:
    """A stand-in for a red-black tree: sorted digests, depth ~ ceil(log2(n+1)),
    the standard balanced-tree height bound. We don't implement rotations —
    the DEPTH BEHAVIOR under more/fewer entries is what we're demonstrating."""

    entries: list[bytes] = field(default_factory=list)

    def insert(self, d: bytes) -> None:
        bisect.insort(self.entries, d)

    def depth(self) -> int:
        n = len(self.entries)
        return 0 if n == 0 else math.ceil(math.log2(n + 1))


class PrimaryIndex:
    """One partition's in-RAM index, subdivided into `num_sprigs` sprigs.

    `partition-tree-sprigs` in real Aerospike; more sprigs -> each holds
    fewer entries -> shallower trees + finer-grained per-sprig locking, at
    the cost of more per-sprig bookkeeping overhead in RAM.
    """

    def __init__(self, num_sprigs: int):
        if num_sprigs < 1:
            raise ValueError("num_sprigs must be >= 1")
        self.num_sprigs = num_sprigs
        self.sprigs: list[Sprig] = [Sprig() for _ in range(num_sprigs)]

    def _sprig_for(self, d: bytes) -> Sprig:
        # Last byte of the digest picks the sprig -- independent of the bits
        # already spent choosing the partition itself.
        return self.sprigs[d[-1] % self.num_sprigs]

    def insert(self, d: bytes) -> None:
        self._sprig_for(d).insert(d)

    def average_depth(self) -> float:
        occupied = [s for s in self.sprigs if s.entries]
        if not occupied:
            return 0.0
        return sum(s.depth() for s in occupied) / len(occupied)


# -----------------------------------------------------------------------------
# Record + generation-based CAS (prevents the lost-update race).
# -----------------------------------------------------------------------------
@dataclass
class Record:
    bins: dict[str, Any]
    generation: int = 1
    last_update_time: int = 0


class GenerationMismatch(Exception):
    """Raised when `expectedGeneration` no longer matches -- someone else
    wrote in between; the caller must re-read and retry."""


def cas_write(record: Record, expected_generation: int, new_bins: dict[str, Any],
              now: int) -> Record:
    if record.generation != expected_generation:
        raise GenerationMismatch(
            f"expected generation {expected_generation}, record is at "
            f"{record.generation} -- re-read and retry"
        )
    record.bins.update(new_bins)
    record.generation += 1
    record.last_update_time = now
    return record


# -----------------------------------------------------------------------------
# Durable vs non-durable delete + cold start (zombie-record model).
# -----------------------------------------------------------------------------
@dataclass
class StoredRecord:
    bins: Optional[dict[str, Any]]  # None = tombstone (durable delete marker)
    generation: int
    last_update_time: int


class AerospikeNode:
    """A single node: a durable `disk` map and an in-RAM `index` map. Cold
    start rebuilds `index` FROM `disk` -- that's the whole zombie mechanism."""

    def __init__(self) -> None:
        self.disk: dict[bytes, StoredRecord] = {}
        self.index: dict[bytes, StoredRecord] = {}

    def write(self, d: bytes, bins: dict[str, Any], now: int) -> None:
        rec = StoredRecord(bins=dict(bins), generation=1, last_update_time=now)
        self.disk[d] = rec
        self.index[d] = rec

    def delete(self, d: bytes, durable: bool, now: int) -> None:
        if durable:
            # Tombstone: a real write (digest + LUT + generation, no bins)
            # that persists to disk and wins conflict resolution.
            self.disk[d] = StoredRecord(bins=None, generation=999,
                                         last_update_time=now)
            self.index.pop(d, None)
        else:
            # Non-durable: index entry is dropped, but the old block on disk
            # is untouched -- dead bytes awaiting the defragmenter.
            self.index.pop(d, None)

    def cold_start(self) -> None:
        """Rebuild the in-RAM index from whatever is durably on disk."""
        self.index = dict(self.disk)

    def get(self, d: bytes) -> Optional[dict[str, Any]]:
        rec = self.index.get(d)
        if rec is None or rec.bins is None:
            return None
        return rec.bins


# -----------------------------------------------------------------------------
# AP diverges vs SC refuses, under a simulated network split.
# -----------------------------------------------------------------------------
def ap_write(records_by_side: dict[str, Record], side: str, bins: dict[str, Any],
             now: int) -> None:
    """AP: each sub-cluster's master independently accepts writes to its own
    replica set during a split -- both sides stay available."""
    rec = records_by_side.setdefault(side, Record(bins={}))
    rec.bins = dict(bins)
    rec.generation += 1
    rec.last_update_time = now


def ap_resolve_on_heal(records_by_side: dict[str, Record]) -> tuple[str, Record]:
    """On heal, last-update-time (then generation) picks the winner -- the
    other side's concurrent write is silently DISCARDED. That's the AP cost."""
    winner_side = max(
        records_by_side,
        key=lambda s: (records_by_side[s].last_update_time,
                        records_by_side[s].generation),
    )
    return winner_side, records_by_side[winner_side]


class PartitionUnavailable(Exception):
    """SC's answer to a minority sub-cluster: refuse, don't diverge."""


def sc_write(roster: set[str], available_nodes: set[str], replication_factor: int,
             bins: dict[str, Any]) -> Record:
    """SC: only a sub-cluster that still holds >= replication_factor of the
    ROSTERed nodes for this partition may serve a write."""
    if len(available_nodes & roster) < replication_factor:
        raise PartitionUnavailable(
            "minority sub-cluster does not hold master+replicas per roster"
        )
    return Record(bins=dict(bins))


# =============================================================================
# DEMOS
# =============================================================================

def demo_digest_then_partition_not_the_reverse() -> None:
    """Hash the full key first; THEN slice 12 bits of the digest. Same key,
    same set/namespace -> always the same partition; the raw key's own bits
    never enter the partition-selection formula directly."""
    d1 = digest("test", "users", "u-42")
    d2 = digest("test", "users", "u-42")
    assert d1 == d2 and len(d1) == 20
    pid = partition_id(d1)
    assert 0 <= pid < NUM_PARTITIONS
    assert partition_id(digest("test", "users", "u-42")) == pid  # stable

    # A spread of distinct keys lands across many of the 4096 partitions.
    pids = {partition_id(digest("test", "users", f"u-{i}")) for i in range(500)}
    assert len(pids) > 400, len(pids)  # not everything collapsing onto a few
    print(f"[ok] digest-first-then-slice: key 'u-42' -> partition {pid}; "
          f"500 keys spread across {len(pids)} of {NUM_PARTITIONS} partitions")


def demo_succession_list_no_election() -> None:
    """Every node computes the SAME list independently; on a master failure
    the next node in the (already-known) list is promoted, no vote taken."""
    nodes = ["n1", "n2", "n3", "n4", "n5"]
    pid = 17

    order_a = succession_list(pid, nodes)
    order_b = succession_list(pid, list(reversed(nodes)))  # different input order
    assert order_a == order_b  # deterministic regardless of input ordering

    master = order_a[0]
    remaining = [n for n in nodes if n != master]
    order_after_failure = succession_list(pid, remaining)

    # The surviving order is exactly the original list with the dead master
    # removed -- a SUBSEQUENCE, computed fresh, matching what was already known.
    expected = [n for n in order_a if n != master]
    assert order_after_failure == expected
    assert order_after_failure[0] == order_a[1]  # next-in-line is promoted
    print(f"[ok] succession for partition {pid}: {order_a} -> master {master} "
          f"fails -> {order_after_failure} (next node promoted, no election)")


def demo_sprigs_reduce_average_depth() -> None:
    """More sprigs for the same record count -> shallower average tree depth
    per sprig (fewer comparisons per lookup) -- the reason the setting exists."""
    digests = [digest("ns", "s", f"k-{i}") for i in range(2000)]

    one_sprig = PrimaryIndex(num_sprigs=1)
    many_sprigs = PrimaryIndex(num_sprigs=32)
    for d in digests:
        one_sprig.insert(d)
        many_sprigs.insert(d)

    depth_one = one_sprig.average_depth()
    depth_many = many_sprigs.average_depth()
    assert depth_many < depth_one, (depth_many, depth_one)
    print(f"[ok] avg sprig depth: 1 sprig={depth_one:.1f}, "
          f"32 sprigs={depth_many:.1f} (shallower + more lockable)")


def demo_cas_prevents_lost_update() -> None:
    """A and B both read generation=1; A's CAS succeeds and bumps it to 2;
    B's CAS with the now-stale expected_generation=1 must fail and retry."""
    record = Record(bins={"balance": 100}, generation=1)
    a_seen_generation = record.generation
    b_seen_generation = record.generation
    assert a_seen_generation == b_seen_generation == 1

    cas_write(record, a_seen_generation, {"balance": 150}, now=10)
    assert record.generation == 2

    try:
        cas_write(record, b_seen_generation, {"balance": 999}, now=11)
        assert False, "B's stale CAS should have been rejected"
    except GenerationMismatch:
        pass
    assert record.bins["balance"] == 150  # A's write stands; B must re-read+retry

    # B retries with the fresh generation -- now it succeeds.
    cas_write(record, record.generation, {"balance": 999}, now=12)
    assert record.bins["balance"] == 999 and record.generation == 3
    print("[ok] generation CAS: B's stale write rejected, A's stood, "
          "B's retry with fresh generation succeeded")


def demo_durable_delete_survives_cold_start() -> None:
    """Non-durable delete + cold start = zombie record. Durable delete writes
    a tombstone that survives the same cold start."""
    d = digest("ns", "users", "u-1")

    zombie_node = AerospikeNode()
    zombie_node.write(d, {"name": "alice"}, now=1)
    zombie_node.delete(d, durable=False, now=2)
    assert zombie_node.get(d) is None  # looks deleted right now
    zombie_node.cold_start()           # rebuild index from disk
    assert zombie_node.get(d) == {"name": "alice"}  # RESURRECTED

    clean_node = AerospikeNode()
    clean_node.write(d, {"name": "bob"}, now=1)
    clean_node.delete(d, durable=True, now=2)   # writes a tombstone
    assert clean_node.get(d) is None
    clean_node.cold_start()
    assert clean_node.get(d) is None            # stays gone: tombstone reloaded

    print("[ok] non-durable delete + cold start resurrects a zombie record; "
          "durable delete's tombstone survives the same cold start")


def demo_ap_split_brain_diverges() -> None:
    """During a network split, AP keeps both sub-clusters writable; on heal,
    last-write-wins silently discards the losing side's concurrent write."""
    records_by_side: dict[str, Record] = {}
    ap_write(records_by_side, "east", {"balance": 100}, now=5)
    ap_write(records_by_side, "west", {"balance": 200}, now=7)  # concurrent, later

    winner_side, winner = ap_resolve_on_heal(records_by_side)
    assert winner_side == "west" and winner.bins["balance"] == 200
    # 'east' really did accept its write during the split -- it's simply
    # discarded on reconciliation. That data loss is the AP tradeoff.
    assert records_by_side["east"].bins["balance"] == 100
    print(f"[ok] AP split-brain: both sides accepted writes; heal picked "
          f"'{winner_side}' by LUT, 'east's concurrent write was discarded")


def demo_sc_split_brain_refuses() -> None:
    """SC's minority sub-cluster refuses to serve rather than diverge."""
    roster = {"n1", "n2", "n3"}
    replication_factor = 2
    majority_side = {"n1", "n2"}
    minority_side = {"n3"}

    rec = sc_write(roster, majority_side, replication_factor, {"balance": 100})
    assert rec.bins["balance"] == 100  # majority still holds master+replica

    try:
        sc_write(roster, minority_side, replication_factor, {"balance": 999})
        assert False, "minority side should have been refused"
    except PartitionUnavailable:
        pass
    print("[ok] SC split-brain: majority side served the write; minority side "
          "raised PartitionUnavailable instead of accepting a divergent write")


def demo_how_real_aerospike_differs() -> None:
    """One honest print about the gap between this model and production."""
    print(
        "[note] How the real system differs: real Aerospike hashes keys with "
        "RIPEMD-160 (not SHA-1), stores the primary index in true red-black "
        "trees with per-sprig locks under concurrent load (not a sorted "
        "list), writes to an actual log-structured device layer with real "
        "defrag/eviction threads, runs Paxos over a real gossip-based "
        "heartbeat protocol for cluster membership, and drives XDR shipping "
        "with per-DC transaction queues and hot-key batching. This file "
        "models the DECISIONS each mechanism makes, not the C engine."
    )


def main() -> None:
    demo_digest_then_partition_not_the_reverse()
    demo_succession_list_no_election()
    demo_sprigs_reduce_average_depth()
    demo_cas_prevents_lost_update()
    demo_durable_delete_survives_cold_start()
    demo_ap_split_brain_diverges()
    demo_sc_split_brain_refuses()
    demo_how_real_aerospike_differs()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Hash FIRST (the full (namespace, set, key) tuple into a digest), THEN
#   slice 12 bits of the DIGEST to pick one of 4096 partitions -- never slice
#   the raw key before hashing. The primary index within a partition is a
#   hash-to-partition plus per-partition red-black-tree SPRIGS, not a single
#   hash table and not a B-tree (secondary indexes are the B-trees).
# - Partition mastership is DETERMINISTIC (hash(partition_id, node_id),
#   sorted), computed independently by every node/client -- never elected.
#   Paxos only agrees on cluster MEMBERSHIP, once per membership change; it
#   never runs per-partition. This is the #1 misconception to correct.
# - Generation is a per-record CAS counter (optimistic concurrency), not a
#   global sequence; `expectedGeneration` mismatches force a re-read+retry
#   instead of silently losing an update.
# - Non-durable delete only clears the RAM index entry -- a cold start that
#   rebuilds the index from disk resurrects a "zombie record." Durable
#   delete writes a tombstone that wins conflict resolution and survives
#   cold start; SC namespaces require durable deletes for this reason.
# - AP keeps every sub-cluster writable through a split and reconciles by
#   last-write-wins on heal (silently dropping the losing concurrent write);
#   SC uses a roster + regime numbers so only the sub-cluster holding
#   master+replicas may serve a partition -- everyone else returns
#   "partition unavailable" instead of diverging. Choose per namespace.
# - Hybrid memory (index in DRAM, data on SSD/DRAM/PMem, log-structured
#   writes reclaimed by a defragmenter, expiry handled by an evictor) is NOT
#   MVCC -- exactly one version of a record is ever readable at a time.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Aerospike docs, "Architecture Overview" -- the three-layer picture
#   (client / clustering & distribution / hybrid storage) --
#   https://aerospike.com/docs/server/architecture/
# - Aerospike docs, "Data Distribution" -- partition map, succession lists,
#   and how deterministic ownership replaces leader election --
#   https://aerospike.com/docs/server/architecture/data-distribution
# - Aerospike docs, "Hybrid Memory Architecture" -- primary index in RAM,
#   data on SSD, log-structured writes, defrag and eviction --
#   https://aerospike.com/docs/server/architecture/storage
# - Aerospike docs, "Consistency" -- AP vs SC namespaces, roster, regime,
#   linearizable reads --
#   https://aerospike.com/docs/server/architecture/consistency
# - Aerospike docs, "Cross Datacenter Replication (XDR)" -- shipping,
#   filters, retry queues, and hot-key handling --
#   https://aerospike.com/docs/server/architecture/xdr
# =============================================================================
