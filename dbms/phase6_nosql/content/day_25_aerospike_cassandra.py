"""
=============================================================================
Day 25 — Aerospike & Cassandra: Low-Latency KV, Wide-Column, Quorum, LSM
=============================================================================

Probed at: Uber, Discord, Netflix, Apple, ad-tech shops (Aerospike is huge in
real-time bidding). Also a favorite HFT-adjacent question: "how do you serve a
key in single-digit milliseconds at millions of QPS?"

Two systems, one lesson: how to scale writes and hit low, predictable latency by
PARTITIONING BY KEY, choosing an LSM write path, and dialing CONSISTENCY per
request with quorums. Cassandra is the wide-column reference; Aerospike is the
low-latency KV reference with its hybrid RAM-index / SSD-data twist.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No real cluster, no SSD, no
network. We model three things concretely: (1) partition-by-key placement,
(2) an LSM memtable -> SSTable flush + read merge, and (3) a tunable quorum
read/write with R + W > N giving strong consistency.

-----------------------------------------------------------------------------
PARTITION BY KEY (both systems)
-----------------------------------------------------------------------------
hash(partition_key) -> a token -> an owning node (consistent hashing). All rows
sharing a partition key live together on the same node(s) and are stored SORTED
by the clustering key, so a range scan within a partition is a sequential read.
Cassandra PRIMARY KEY = (partition_key, clustering_key...). The partition key
decides WHERE; the clustering key decides ORDER within the partition. Choosing it
wrong => hot partitions or unbounded partition growth.

-----------------------------------------------------------------------------
TUNABLE CONSISTENCY: QUORUMS (Cassandra's headline feature)
-----------------------------------------------------------------------------
Replication factor N (copies per key). Each read/write specifies how many
replicas must acknowledge: ONE, QUORUM (floor(N/2)+1), ALL.

    If  R + W > N   then the read set and write set OVERLAP by at least one
    replica, so a QUORUM read is guaranteed to see the latest QUORUM write =>
    STRONG consistency, while still tolerating some replica failures.

    N=3: W=QUORUM(2) + R=QUORUM(2) = 4 > 3  -> strong, survives 1 node down.
    W=ONE + R=ONE = 2, NOT > 3 -> fast but EVENTUALLY consistent (may read stale).

Conflicts are resolved LAST-WRITE-WINS by timestamp. This is the CAP dial: crank
consistency (ALL) and you lose availability under partition; crank availability
(ONE) and you may read stale. QUORUM/QUORUM is the balanced default.

-----------------------------------------------------------------------------
LSM-TREE vs B-TREE WRITE PATH (why these DBs eat writes)
-----------------------------------------------------------------------------
  B-TREE (Postgres/MySQL): a write updates a page IN PLACE -> random disk I/O,
      read-modify-write. Great for reads, caps write throughput.
  LSM-TREE (Cassandra, RocksDB; and Aerospike's *data storage layer*, whose
  primary INDEX is instead an in-RAM red-black tree per partition — see Day 25b):
      write -> append to a commit log + insert into an in-memory MEMTABLE (sorted
      map). O(1)-ish, sequential, no disk seek. When the memtable is full it is
      FLUSHED to an immutable, sorted SSTABLE on disk (sequential write). Reads
      merge the memtable + newest-to-oldest SSTables (a Bloom filter skips
      SSTables that can't hold the key). COMPACTION later merges SSTables and
      drops superseded/"tombstoned" rows.
  Trade: LSM makes writes cheap and sequential (huge write throughput) at the
  cost of READ amplification (may touch several SSTables) and background
  compaction. Deletes are TOMBSTONES (a marker), reclaimed at compaction.

-----------------------------------------------------------------------------
AEROSPIKE'S HYBRID MEMORY MODEL (the differentiator to name)
-----------------------------------------------------------------------------
Aerospike keeps the PRIMARY INDEX (key -> record location) entirely IN RAM
(~64 bytes/record) while the DATA lives on SSD (NVMe), read directly with its own
I/O path. Result: exactly ONE SSD read per get (the index already knows the
location) => single-digit-millisecond, predictable latency at massive scale,
without paying to keep all data in RAM like pure in-memory stores. That "index in
RAM, data on flash, one hop to the record" is the sentence to say out loud.
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib
from dataclasses import dataclass
from typing import Any, Optional


# --- Partitioner: hash(partition_key) -> owning node ------------------------

def _hash(text: str) -> int:
    """Stable 32-bit hash so placement is reproducible (not salted hash())."""
    return int.from_bytes(hashlib.sha1(text.encode()).digest()[:4], "big")


def partition_for(partition_key: str, num_partitions: int) -> int:
    """Deterministic token-ring placement of a partition key onto a partition.

    Pure and importable. Real Cassandra hashes to a 64-bit Murmur3 token and
    walks a vnode ring; the IDEA (hash the partition key -> a fixed slot) is the
    same, and choosing this key well is what avoids hot partitions.
    """
    return _hash(partition_key) % num_partitions


# --- LSM storage engine (memtable -> immutable SSTables) --------------------

_TOMBSTONE = object()   # sentinel marking a delete (a "tombstone" in Cassandra)


@dataclass
class _Cell:
    """A value plus the write timestamp used for last-write-wins resolution."""
    value: Any
    ts: int


class LSMEngine:
    """A single-node log-structured store: sorted memtable + immutable SSTables.

    Writes go to the memtable only (fast, sequential-in-spirit). When the memtable
    reaches `memtable_limit` rows it FLUSHES to a new SSTable (newest first).
    Reads check the memtable, then SSTables newest->oldest, returning the first
    hit — that layering is the whole point of an LSM.
    """

    def __init__(self, memtable_limit: int = 4):
        self._memtable: dict[str, _Cell] = {}
        self._sstables: list[dict[str, _Cell]] = []   # index 0 = NEWEST
        self._limit = memtable_limit
        self.flush_count = 0
        self.commit_log: list[tuple[str, Any, int]] = []   # durability (WAL)

    def put(self, key: str, value: Any, ts: int) -> None:
        self.commit_log.append((key, value, ts))          # append-only WAL first
        self._memtable[key] = _Cell(value, ts)
        if len(self._memtable) >= self._limit:
            self._flush()

    def delete(self, key: str, ts: int) -> None:
        # A delete is a WRITE of a tombstone, not an in-place removal.
        self.put(key, _TOMBSTONE, ts)

    def _flush(self) -> None:
        """Seal the memtable into a new immutable SSTable at the front (newest)."""
        self._sstables.insert(0, self._memtable)
        self._memtable = {}
        self.flush_count += 1

    def get_cell(self, key: str) -> Optional[_Cell]:
        """Merge-read: memtable first, then SSTables newest->oldest."""
        cell = self._memtable.get(key)
        if cell is None:
            for sst in self._sstables:      # newest to oldest
                if key in sst:
                    cell = sst[key]
                    break
        if cell is None or cell.value is _TOMBSTONE:
            return None                     # absent or tombstoned
        return cell

    def get(self, key: str) -> Optional[Any]:
        cell = self.get_cell(key)
        return None if cell is None else cell.value

    def sstable_reads_for(self, key: str) -> int:
        """How many SSTables a read must scan before finding the key (read
        amplification). Demonstrates why LSM trades read cost for write speed."""
        if key in self._memtable:
            return 0
        for i, sst in enumerate(self._sstables, start=1):
            if key in sst:
                return i
        return len(self._sstables)

    def compact(self) -> None:
        """Merge all SSTables into one, keeping the newest cell per key and
        dropping tombstoned keys. Reclaims space + cuts read amplification."""
        merged: dict[str, _Cell] = {}
        for sst in reversed(self._sstables):   # oldest first so newest overwrites
            for k, cell in sst.items():
                merged[k] = cell
        merged = {k: c for k, c in merged.items() if c.value is not _TOMBSTONE}
        self._sstables = [merged] if merged else []


# --- Replica = one LSM node; cluster = N replicas with quorum coordination ---

class QuorumCluster:
    """A key replicated to N nodes; reads/writes require a quorum of acks.

    Models Cassandra's tunable consistency: WRITE lands on `w` replicas, READ
    gathers from `r` replicas and returns the newest (last-write-wins). We use a
    logical timestamp counter as the clock so resolution is deterministic.
    """

    def __init__(self, n: int = 3, memtable_limit: int = 4):
        self.n = n
        self.nodes: list[LSMEngine] = [LSMEngine(memtable_limit) for _ in range(n)]
        self.down: list[bool] = [False] * n
        self._ts = 0                        # monotonic logical clock

    @staticmethod
    def quorum(n: int) -> int:
        return n // 2 + 1

    def _tick(self) -> int:
        self._ts += 1
        return self._ts

    def bring_down(self, i: int) -> None:
        self.down[i] = True

    def bring_up(self, i: int) -> None:
        self.down[i] = False

    def _live_indices(self) -> list[int]:
        return [i for i in range(self.n) if not self.down[i]]

    def write(self, key: str, value: Any, w: int) -> int:
        """Write to replicas until `w` acks. Raises if not enough are live.

        Returns the write timestamp. All targeted replicas get the SAME ts so a
        later read resolves them consistently by last-write-wins.
        """
        live = self._live_indices()
        if len(live) < w:
            raise RuntimeError(f"write needs {w} replicas, only {len(live)} live")
        ts = self._tick()
        acks = 0
        for i in live:
            self.nodes[i].put(key, value, ts)
            acks += 1
            if acks == w:
                break
        return ts

    def read(self, key: str, r: int) -> Optional[Any]:
        """Read from `r` live replicas; return the value with the newest ts.

        This is a quorum read: if R + W > N, the read set overlaps the last write
        set, so the newest cell we see IS the latest committed write.
        """
        live = self._live_indices()
        if len(live) < r:
            raise RuntimeError(f"read needs {r} replicas, only {len(live)} live")
        best: Optional[_Cell] = None
        for i in live[:r]:
            cell = self.nodes[i].get_cell(key)
            if cell is not None and (best is None or cell.ts > best.ts):
                best = cell
        return None if best is None else best.value

    def read_repair(self, key: str, r: int) -> Optional[Any]:
        """Quorum read that also backfills stale replicas with the newest cell —
        Cassandra's read-repair keeping replicas convergent."""
        live = self._live_indices()[:max(r, self.n)]
        cells = {i: self.nodes[i].get_cell(key) for i in live}
        best_i = max((i for i in cells if cells[i] is not None),
                     key=lambda i: cells[i].ts, default=None)
        if best_i is None:
            return None
        best = cells[best_i]
        for i in live:                       # backfill anyone behind
            c = cells[i]
            if c is None or c.ts < best.ts:
                self.nodes[i].put(key, best.value, best.ts)
        return best.value


# --- Demos ------------------------------------------------------------------

def demo_partition_by_key() -> None:
    print("Demo 1: partition-by-key placement is deterministic and spreads load")
    parts = 8
    # Same key always lands on the same partition (stable placement).
    assert partition_for("user:42", parts) == partition_for("user:42", parts)
    # A spread of keys covers many partitions (no single hot slot for random keys).
    placements = {partition_for(f"user:{i}", parts) for i in range(200)}
    assert len(placements) == parts, placements   # all 8 partitions used
    print(f"  200 keys spread across all {parts} partitions; placement stable")
    print("  [ok] hash(partition_key) -> fixed owning partition")


def demo_lsm_flush_and_merge() -> None:
    print("\nDemo 2: LSM memtable fills -> flushes to an immutable SSTable")
    eng = LSMEngine(memtable_limit=3)
    eng.put("a", 1, ts=1)
    eng.put("b", 1, ts=2)
    eng.put("c", 1, ts=3)          # 3rd write hits the limit -> flush #1
    assert eng.flush_count == 1
    eng.put("a", 2, ts=4)          # newer 'a' now lives in the memtable
    # Read merges memtable (newest 'a') over the SSTable (older 'a').
    assert eng.get("a") == 2       # memtable wins
    assert eng.get("b") == 1       # served from the flushed SSTable
    # Every write was durably appended to the commit log (WAL) first.
    assert len(eng.commit_log) == 4
    print(f"  flushes={eng.flush_count}; newest 'a'=2 from memtable over SSTable 'a'=1")
    print("  [ok] writes are sequential appends; reads merge newest-first")


def demo_tombstone_and_compaction() -> None:
    print("\nDemo 3: deletes are tombstones; compaction reclaims and de-amplifies")
    eng = LSMEngine(memtable_limit=2)
    eng.put("x", 1, ts=1)
    eng.put("y", 1, ts=2)          # flush -> SSTable 1
    eng.delete("x", ts=3)          # tombstone for x
    eng.put("z", 1, ts=4)          # flush -> SSTable 2
    assert eng.get("x") is None    # tombstone hides the old value
    reads_before = eng.sstable_reads_for("y")
    eng.compact()                  # merge all SSTables into one, drop tombstones
    assert eng.get("x") is None and eng.get("y") == 1 and eng.get("z") == 1
    reads_after = eng.sstable_reads_for("y")
    assert reads_after <= reads_before
    print(f"  x deleted via tombstone; read amp for 'y' {reads_before}->{reads_after} after compaction")
    print("  [ok] tombstone semantics + compaction cutting read amplification")


def demo_quorum_strong_consistency() -> None:
    print("\nDemo 4: R + W > N (quorum) gives strong consistency, tolerates a failure")
    cl = QuorumCluster(n=3)
    q = QuorumCluster.quorum(3)    # = 2
    cl.write("k", "v1", w=q)       # write to a quorum (2 of 3)
    assert cl.read("k", r=q) == "v1"   # quorum read sees it: 2+2 > 3 -> strong
    # Overwrite, then drop one node: quorum still works and reads the newest.
    cl.write("k", "v2", w=q)
    cl.bring_down(0)
    assert cl.read("k", r=q) == "v2"   # survives 1 node down, still strong
    print("  W=2,R=2,N=3 (4>3) -> read sees latest write even with 1 node down")
    print("  [ok] R + W > N overlaps read/write sets => strong consistency")


def demo_eventual_consistency_window() -> None:
    print("\nDemo 5: W=ONE + R=ONE (2 !> 3) can read STALE — eventual consistency")
    cl = QuorumCluster(n=3)
    # Write only to replica 0 (W=ONE). Then read from replica 1 (R=ONE): miss.
    cl.write("k", "vX", w=1)            # only 1 replica has it
    stale = None
    for i in (1, 2):                    # the replicas that did NOT get the write
        if cl.nodes[i].get("k") is None:
            stale = i
            break
    assert stale is not None            # a replica is behind -> stale read possible
    # Read-repair converges the replicas after the fact.
    cl.read_repair("k", r=1)
    assert all(node.get("k") == "vX" for node in cl.nodes)   # now consistent
    print(f"  replica {stale} lagged after W=ONE; read-repair converged all replicas")
    print("  [ok] low R/W is fast but eventually consistent; repair heals it")


def main() -> None:
    demo_partition_by_key()
    demo_lsm_flush_and_merge()
    demo_tombstone_and_compaction()
    demo_quorum_strong_consistency()
    demo_eventual_consistency_window()
    print("\nAll demos passed (in-process simulation — not a real Cassandra/Aerospike).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINES DIFFER
# =============================================================================
# - Real Cassandra hashes partition keys with Murmur3 onto a 64-bit signed vnode
#   token ring across many physical nodes (the ~128-bit MD5 space belonged only to
#   the deprecated RandomPartitioner); we use modulo placement on one process.
#   Replicas are chosen by walking the ring + rack/DC-aware strategy, not a flat
#   list. Timestamps are real microsecond clocks (client-supplied); we use a
#   logical counter for determinism.
# - Real SSTables are sorted files on disk with per-table Bloom filters and
#   partition-summary indexes so a read skips SSTables that can't contain the key
#   (we scan a list of dicts). Compaction has strategies (size-tiered, leveled)
#   with real I/O and space/write-amplification tradeoffs.
# - Aerospike's data path is genuinely on SSD/NVMe with a RAM primary index and a
#   custom log-structured device layer — we don't touch a disk at all; we only
#   model "index knows the location -> one hop to the record" conceptually.
# - Hinted handoff, gossip membership, tunable per-DC consistency (LOCAL_QUORUM),
#   lightweight transactions (Paxos CAS), and speculative retries are all out of
#   scope. The partitioning, LSM, and quorum SEMANTICS are what we capture.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Partition BY KEY: hash(partition_key) -> owning node; rows sharing a
#   partition key are co-located and sorted by clustering key. Choosing the
#   partition key wrong => hot partitions or unbounded partitions. That choice is
#   the whole data-modeling exercise in Cassandra.
# - Tunable consistency via quorums: R + W > N makes the read set overlap the
#   last write set => strong consistency while tolerating failures. Low R/W (ONE)
#   is faster but eventually consistent; conflicts resolve last-write-wins by ts.
# - LSM write path: append to a commit log + sorted memtable, flush to immutable
#   SSTables, merge-read newest->oldest with Bloom filters, compact in the
#   background. Cheap sequential writes, at the cost of read amplification.
# - Deletes are TOMBSTONES (markers), not in-place removals; compaction reclaims
#   them. This is why "delete-heavy" workloads can hurt an LSM store.
# - Aerospike's edge: PRIMARY INDEX in RAM, DATA on SSD => exactly one device
#   read per get, single-digit-ms predictable latency at massive scale without
#   holding all data in RAM. "Index in RAM, data on flash, one hop" is the line.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - O'Neil, P. et al., "The Log-Structured Merge-Tree (LSM-Tree)" (1996,
#   Acta Informatica) — the storage engine underneath both stores:
#   memtable + immutable SSTables + compaction, why writes are cheap —
#   https://www.cs.umb.edu/~poneil/lsmtree.pdf
# - Lakshman, A. & Malik, P., "Cassandra — A Decentralized Structured
#   Storage System" (2009, LADIS) — partition-by-key ring, gossip, and
#   tunable consistency straight from the source —
#   https://www.cs.cornell.edu/projects/ladis2009/papers/lakshman-ladis2009.pdf
# - Chang, F. et al., "Bigtable: A Distributed Storage System for
#   Structured Data" (2006, OSDI) — the wide-column data model Cassandra
#   descends from — https://research.google.com/archive/bigtable-osdi06.pdf
# - Apache Cassandra docs — Storage engine — how commit log, memtables and
#   SSTables map the LSM-tree onto the real implementation —
#   https://cassandra.apache.org/doc/latest/cassandra/architecture/storage-engine.html
# =============================================================================
