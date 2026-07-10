"""
=============================================================================
Day 25 — Aerospike & Cassandra: Low-Latency KV, Wide-Column, Quorum, LSM
=============================================================================

Probed at: Uber, Discord, Netflix, Apple, ad-tech shops (Aerospike is huge in
real-time bidding). Also a favorite HFT-adjacent question: "how do you serve a
key in single-digit milliseconds at millions of QPS?"

Two systems, one lesson: how to scale writes and hit low, predictable latency by
PARTITIONING BY KEY, choosing an LSM write path, and dialing CONSISTENCY per
request with quorums. Cassandra is the wide-column reference and the main subject
of this file; Aerospike is the low-latency KV reference with its hybrid
RAM-index / SSD-data twist, and its internals (digest, sprigs, hybrid memory,
AP/SC) live in Day 25b — this file cross-references it rather than repeating it.

The one thing a candidate who has RUN Cassandra says that a reader doesn't: it is
brilliant at writes and merciless about two things — you must design the table
around the query (there are no ad-hoc queries and no joins), and you must run
`nodetool repair` on schedule or DELETED DATA COMES BACK. Everything below orbits
those two facts.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. No real cluster, no SSD, no
network. We model concretely: (1) partition-by-key placement, (2) an LSM memtable
-> SSTable flush + read merge with per-table Bloom filters, (3) a tunable quorum
read/write where R + W > N gives strong consistency, and (4) tombstone lifetime
with gc_grace_seconds and the zombie-resurrection failure.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) PARTITION BY KEY (both systems)

   hash(partition_key) -> a token -> an owning node (consistent hashing). All rows
   sharing a partition key live together on the same node(s) and are stored SORTED
   by the clustering key, so a range scan within a partition is a sequential read.
   Cassandra PRIMARY KEY = (partition_key, clustering_key...). The PARTITION key
   decides WHICH NODE; the CLUSTERING key decides ORDER within the partition.
   A query MUST supply the partition key (otherwise the coordinator would have to
   hit every node). Choosing the key wrong gives hot partitions or unbounded
   partition growth.

b) THE WRITE PATH (why Cassandra eats writes)

   Compare the baseline first. A B-TREE store (Postgres/MySQL) updates a page IN
   PLACE: locate the page, read-modify-write, random disk I/O. Great for reads,
   caps write throughput. Cassandra uses an LSM tree instead, and a write goes:
     1. Append the mutation to the COMMITLOG (sequential disk append = durability;
        this is what a restart replays).
     2. Insert into the MEMTABLE, an in-memory sorted structure. The write is
        acked once (1) and (2) are done — no random I/O, no seek.
     3. When the memtable is full it is FLUSHED to an immutable, sorted SSTABLE on
        disk (one big sequential write). The memtable is never updated in place.
     4. COMPACTION later merges SSTables in the background, keeping the newest
        cell per key and dropping superseded rows and expired tombstones.

c) THE READ PATH (and why LSM reads cost more than a B+ tree point read)

   A read for one key may have to consult the memtable AND several SSTables,
   because the key's history is spread across them (this is READ AMPLIFICATION).
   The read:
     1. Check the MEMTABLE (newest data).
     2. For each SSTable, newest-to-oldest, consult its per-table BLOOM FILTER
        first. The bloom answers "definitely not here" or "maybe here"; a
        "definitely not" lets the read SKIP that SSTable without touching it. A
        false positive costs one wasted lookup but never a wrong answer.
     3. For an SSTable the bloom didn't rule out, use the PARTITION INDEX (plus a
        sampled partition SUMMARY held in memory) to seek to the row, and consult
        the KEY CACHE / ROW CACHE.
     4. Merge the cells found, newest timestamp wins (last-write-wins).
   A B+ tree point read is one tree descent to one page; an LSM read is a
   bloom-gated merge across layers. That is the price LSM pays for cheap writes.

d) COMPACTION STRATEGIES (pick per table; this is a real interview question)

   - STCS (SizeTieredCompactionStrategy): merge SSTables of similar size. WRITE-
     FRIENDLY (low write amplification) but high SPACE amplification (up to ~2x
     during a major compaction) and bad for wide rows whose fragments scatter
     across many tiers. The default; fine for write-heavy, whole-partition reads.
   - LCS (LeveledCompactionStrategy): SSTables organized in size-tiered LEVELS,
     each level non-overlapping, so a read touches few SSTables. READ-FRIENDLY,
     low space amplification, at the cost of HIGH WRITE amplification (data is
     rewritten as it moves down levels). Use for read-heavy, update-heavy tables.
   - TWCS (TimeWindowCompactionStrategy): group data into time windows, compact
     only within a window. The RIGHT answer for time-series / TTL data: an entire
     window's SSTables age out together and are DROPPED whole when their TTL
     passes, with no per-row tombstone churn. Cross-reference Day 28 (time-series).

e) DATA MODELLING: ONE TABLE PER QUERY

   You do NOT normalize and join. You decide the queries first, then create one
   denormalized table per query, writing the same fact to several tables. Every
   query supplies the partition key and reads a single partition. `ALLOW
   FILTERING` — which lets you filter on a non-indexed column by scanning — is an
   ANTI-PATTERN: it turns a query into a cluster-wide scan and is a red flag in a
   design review. If you need to query by a second attribute, add a table (or a
   carefully-bounded materialized view / secondary index), don't filter.

f) CONSISTENCY: TUNABLE QUORUMS (Cassandra's headline feature)

   Replication factor N (copies per key). Each read/write names a CONSISTENCY
   LEVEL — how many replicas must acknowledge: ONE, QUORUM (floor(N/2)+1),
   LOCAL_QUORUM (a quorum within the local datacenter, the multi-DC default), ALL.

       If  R + W > N   then the read set and the write set OVERLAP by at least one
       replica, so a QUORUM read is guaranteed to see the latest QUORUM write =>
       STRONG consistency for that key, while still tolerating some failures.

       N=3: W=QUORUM(2) + R=QUORUM(2) = 4 > 3 -> strong, survives 1 node down.
       W=ONE + R=ONE = 2, NOT > 3 -> fast but EVENTUALLY consistent (may read stale).

   Conflicts resolve LAST-WRITE-WINS by timestamp. Keeping replicas convergent has
   three mechanisms: HINTED HANDOFF (a coordinator stores writes destined for a
   briefly-down replica and replays them when it returns), READ REPAIR (a read
   that sees divergent replicas pushes the newest cell back to the stale ones),
   and ANTI-ENTROPY REPAIR (`nodetool repair`, a Merkle-tree comparison run on a
   schedule). The last one is not optional — see the pathology below.

g) TOMBSTONES AND gc_grace_seconds

   A DELETE does not remove data; it writes a TOMBSTONE — a marker with a
   timestamp that shadows older cells. Tombstones must outlive any replica that
   might still hold the pre-delete value, so they are kept for
   `gc_grace_seconds` (default 864000 = 10 days) before compaction is allowed to
   purge them. During that window, `nodetool repair` propagates the tombstone to
   every replica. Purge the tombstone before all replicas learned of it and the
   delete can be undone — the named pathology below.

h) AEROSPIKE'S HYBRID MEMORY MODEL (the differentiator to name; depth in 25b)

   Aerospike keeps the PRIMARY INDEX (key -> record location) entirely IN RAM
   (~64 bytes/record) while the DATA lives on SSD/NVMe, read directly with its own
   I/O path. Result: exactly ONE SSD read per get (the index already knows the
   location) => single-digit-millisecond, predictable latency at massive scale,
   without paying to keep all data in RAM like pure in-memory stores. "Index in
   RAM, data on flash, one hop to the record" is the sentence to say out loud. The
   digest, sprig structure, deterministic succession (no election), and AP vs SC
   namespaces are Day 25b.

i) THE NAMED PATHOLOGIES

   Pathology #1 — ZOMBIE / RESURRECTED ROWS. A delete writes a tombstone that
   lives `gc_grace_seconds`. Suppose a replica is DOWN longer than gc_grace and you
   never ran repair. On the live replicas the tombstone eventually gets purged by
   compaction (its job is done, they think). When the down node rejoins it STILL
   HOLDS THE OLD VALUE and there is no tombstone anywhere to shadow it, so the
   deleted row is resurrected and read repair happily propagates it back. The rule:
   run `nodetool repair` on every table WITHIN gc_grace_seconds. This is the 3am
   page you cannot recover from after the fact.

   Pathology #2 — TOMBSTONE-HEAVY READS. Reads scan live cells AND the tombstones
   shadowing them. A query that walks thousands of tombstones — classic when
   Cassandra is abused as a QUEUE (write rows, delete them, repeat, and the
   partition fills with delete markers) or over a TTL'd wide partition — blows
   `tombstone_failure_threshold` (default 100000) and the read simply FAILS
   (`tombstone_warn_threshold`, default 1000, warns first). "Do not use Cassandra
   as a queue" is the one-liner.

   Pathology #3 — WIDE / HOT PARTITION. An unbounded partition key (one partition
   per day, and every write today lands in today's partition) makes one node a
   write hotspot now and leaves an unqueryable multi-GB partition later. The fix is
   to BUCKET the key (e.g. day + bucket number) so the partition stays bounded and
   load spreads.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- High, sustained WRITE throughput with predictable latency: event ingestion,
  time-series (with TWCS), audit logs, IoT/telemetry, messaging history.
- A known, fixed set of queries you can design tables around, each reading a
  single partition by its partition key.
- Horizontal scale and multi-DC replication where you want to tune consistency
  per query (LOCAL_QUORUM for latency, QUORUM/ALL where you need it) and survive
  node/DC loss with no single point of failure.
- Aerospike specifically: single-digit-ms KV lookups at millions of QPS on a
  dataset far larger than RAM (real-time bidding, user profiles, session stores).

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As a QUEUE or any delete-heavy, read-the-remainder workload. Tombstones pile up
  and reads blow the tombstone threshold. Use a real queue/log: Kafka, SQS, or
  Redis streams.
- When you need ad-hoc queries, filtering on arbitrary columns, or JOINs. There
  are none; `ALLOW FILTERING` is a trap. Use a relational or analytical database
  (Postgres, a warehouse) for exploratory or join-heavy access.
- When you need strong consistency AND low latency across regions. R+W>N gives
  strong consistency for a key, but cross-region ALL/QUORUM is slow and there is
  no cross-row transaction; if you need serializable multi-key transactions reach
  for a NewSQL store (Spanner, CockroachDB, YugabyteDB).
- Small datasets. The operational cost (repairs, compaction tuning, multi-node
  ops) is not worth it below the scale where partitioning pays off — a single
  Postgres will be simpler and faster.
- Any workload you cannot model as "query supplies the partition key." If you
  cannot design the table around the query, Cassandra is the wrong tool.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- p99 READ / WRITE LATENCY per table (Cassandra exposes per-table histograms).
  Latency is per-table because compaction health is per-table.
- PENDING COMPACTIONS. Rising = compaction is falling behind writes; SSTables
  accumulate and read amplification climbs. A LEADING indicator of latency pain.
- SSTABLES-PER-READ. Should be low (single digits). High means compaction isn't
  keeping up and reads are merging too many layers.
- TOMBSTONES SCANNED PER READ (and warn/failure threshold breaches). A rising
  count is the tell of queue-like misuse before reads start failing.
- HINTS STORED and DROPPED MUTATIONS. Dropped mutations mean the cluster is
  overloaded and silently losing writes to be reconciled later by repair.
- HEAP USAGE and GC PAUSE (JVM). A long stop-the-world GC looks exactly like a
  dead node to the rest of the cluster.
- `nodetool status` for DOWN nodes, and — THE 3AM PAGE — REPAIR AGE per table vs
  `gc_grace_seconds`. Exceed it and you get resurrected data (Pathology #1);
  this is the one metric whose breach causes silent, unrecoverable corruption.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "R + W > N gives me linearizability, right?"
   The common misconception. It gives STRONG consistency for a SINGLE key under
   non-concurrent writes: a quorum read overlaps the last quorum write, so you see
   it. It is NOT linearizable and there is NO transaction isolation. Concurrent
   writes are resolved LAST-WRITE-WINS by timestamp, so one silently overwrites
   the other, and CLOCK SKEW between coordinators can make an older write win and
   lose data. The escape hatch is a LIGHTWEIGHT TRANSACTION (LWT), which runs
   Paxos for compare-and-set — correct, but several times slower, so you use it
   sparingly.

Q: "Why is Cassandra bad at deletes?"
   A delete is a WRITE (a tombstone), not a removal, so it adds data and read cost
   rather than reclaiming it. Tombstones linger for gc_grace_seconds, reads must
   scan them, and a delete-heavy pattern (a queue) makes reads slow then fail. And
   if you skip repair, purged tombstones let deleted rows come back.

Q: "Why can't I query by a non-partition column?"
   Because placement is by hash(partition_key). Without it the coordinator would
   have to scan every node. Supply the partition key; if you need another access
   path, make another table. `ALLOW FILTERING` forces the scan and is an
   anti-pattern.

Q: "STCS vs LCS vs TWCS?"
   STCS is write-friendly, high space amplification — the default for write-heavy
   whole-partition reads. LCS is read-friendly, low space amplification, high
   write amplification — for read/update-heavy tables. TWCS is for time-series /
   TTL data, where whole time windows age out and drop without tombstone churn.

Q: "What breaks first at scale?"
   Compaction falling behind (pending compactions and SSTables-per-read climb,
   latency follows), a hot/wide partition pinning one node, or tombstone buildup
   from delete-heavy use. All three show up in per-table metrics before an outage.

Q: "When would you NOT pick Cassandra?"
   Queues, ad-hoc/analytical queries, joins, strong-consistency-with-low-latency
   across regions, and small datasets. Reach for Kafka, a warehouse, a relational
   DB, or a NewSQL store respectively.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code below models: deterministic partition-by-key placement; an LSM engine
with a commitlog, memtable, immutable SSTables and read-amplification counting;
tombstone-and-compaction semantics; a tunable quorum cluster where R+W>N is
strong and low R/W is eventually consistent, with read repair; per-SSTable BLOOM
FILTERS that let a read skip layers (with a forced false positive to show it
never gives a wrong answer); and a gc_grace tombstone model that RESURRECTS a
deleted row when a replica is down past gc_grace without repair, and prevents it
when repair runs in time. It omits the network, the JVM, real Murmur3/vnode
rings, on-disk SSTable formats, and LWT/Paxos.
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


# --- Per-SSTable Bloom filter (lets a read SKIP a table it can't contain) ----

@dataclass
class BloomFilter:
    """A tiny, deterministic Bloom filter: a bit set plus `num_hashes` hash
    functions. `might_contain` answers "definitely absent" (False) or "maybe
    present" (True). It never says absent for a key that was added, so it never
    causes a wrong answer; a false positive only costs a wasted lookup.
    """
    size: int
    num_hashes: int
    bits: set[int] = None   # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.bits is None:
            self.bits = set()

    def _positions(self, key: str) -> list[int]:
        out = []
        for i in range(self.num_hashes):
            h = hashlib.sha1(f"{i}:{key}".encode()).digest()
            out.append(int.from_bytes(h[:4], "big") % self.size)
        return out

    def add(self, key: str) -> None:
        self.bits.update(self._positions(key))

    def might_contain(self, key: str) -> bool:
        return all(p in self.bits for p in self._positions(key))


@dataclass
class BloomedSSTable:
    """An immutable SSTable plus the Bloom filter built over its keys."""
    data: dict[str, int]
    bloom: BloomFilter

    @classmethod
    def build(cls, data: dict[str, int], size: int = 256, num_hashes: int = 3
              ) -> "BloomedSSTable":
        bloom = BloomFilter(size=size, num_hashes=num_hashes)
        for k in data:
            bloom.add(k)
        return cls(dict(data), bloom)


def read_sstables(tables: list["BloomedSSTable"], key: str,
                  use_bloom: bool) -> tuple[Optional[int], int]:
    """Read `key` from a newest->oldest list of SSTables, returning
    (value, sstables_actually_read). With `use_bloom`, a table whose filter says
    "definitely absent" is skipped WITHOUT a data lookup.
    """
    reads = 0
    for t in tables:
        if use_bloom and not t.bloom.might_contain(key):
            continue                     # bloom ruled it out: no data read
        reads += 1                       # we open/scan this SSTable
        if key in t.data:
            return t.data[key], reads
    return None, reads


# --- Tombstones + gc_grace_seconds (the zombie-resurrection model) ----------

class GcGraceCluster:
    """Replicas storing value/tombstone cells, with gc_grace_seconds governing
    when a tombstone may be purged. Models Cassandra's delete lifecycle closely
    enough to reproduce resurrected rows.

    Time is an injected integer (logical seconds). A node that is `down` misses
    every write and delete until it comes back up.
    """

    def __init__(self, node_names: list[str], gc_grace: int):
        self.gc_grace = gc_grace
        self.nodes: dict[str, dict[str, _Cell]] = {n: {} for n in node_names}
        self.down: set[str] = set()

    def _live(self) -> list[str]:
        return [n for n in self.nodes if n not in self.down]

    def bring_down(self, name: str) -> None:
        self.down.add(name)

    def bring_up(self, name: str) -> None:
        self.down.discard(name)

    def write(self, key: str, value: Any, ts: int) -> None:
        for n in self._live():
            self.nodes[n][key] = _Cell(value, ts)

    def delete(self, key: str, ts: int) -> None:
        # A delete is a tombstone WRITE on every currently-live replica.
        for n in self._live():
            self.nodes[n][key] = _Cell(_TOMBSTONE, ts)

    def compact(self, name: str, now: int) -> None:
        """Purge tombstones older than gc_grace on one node (compaction's job)."""
        store = self.nodes[name]
        for k in list(store):
            c = store[k]
            if c.value is _TOMBSTONE and now - c.ts > self.gc_grace:
                del store[k]             # tombstone forgotten — the danger point

    def repair(self, key: str) -> None:
        """Anti-entropy repair: newest cell (by ts) across LIVE replicas wins and
        is propagated to the others — including a tombstone."""
        live = self._live()
        cells = [(n, self.nodes[n].get(key)) for n in live]
        present = [(n, c) for n, c in cells if c is not None]
        if not present:
            return
        best = max(present, key=lambda nc: nc[1].ts)[1]
        for n in live:
            self.nodes[n][key] = _Cell(best.value, best.ts)

    def read(self, key: str) -> Optional[Any]:
        """Read all live replicas; newest timestamp wins (last-write-wins). A
        tombstone as the newest cell reads as absent."""
        cells = [self.nodes[n].get(key) for n in self._live()]
        cells = [c for c in cells if c is not None]
        if not cells:
            return None
        best = max(cells, key=lambda c: c.ts)
        return None if best.value is _TOMBSTONE else best.value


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


def demo_bloom_filter_skips_sstables() -> None:
    print("\nDemo 6: per-SSTable Bloom filters cut the SSTables a read must open")
    # Three SSTables, newest first; 'target' lives ONLY in the oldest.
    tables = [
        BloomedSSTable.build({"a": 1, "b": 2}),        # newest
        BloomedSSTable.build({"c": 3, "d": 4}),
        BloomedSSTable.build({"target": 9}),           # oldest
    ]
    # Without blooms, a read opens each table newest->oldest until it hits 'target'.
    val_no, reads_no = read_sstables(tables, "target", use_bloom=False)
    assert val_no == 9 and reads_no == 3

    # With blooms, the two newer tables say "definitely absent" and are skipped.
    val_yes, reads_yes = read_sstables(tables, "target", use_bloom=True)
    assert val_yes == 9
    assert reads_yes < reads_no, "blooms must reduce the SSTables actually read"

    # A false positive: a saturated 1-bit filter says "maybe" for everything.
    fp = BloomedSSTable.build({"present": 1}, size=1, num_hashes=1)
    assert fp.bloom.might_contain("absent")            # false positive
    # ...yet the answer is still correct: the data lookup finds nothing.
    val_fp, reads_fp = read_sstables([fp], "absent", use_bloom=True)
    assert val_fp is None and reads_fp == 1            # one wasted read, right answer
    print(f"  reads for 'target': no-bloom={reads_no}, bloom={reads_yes}; "
          f"false positive cost 1 wasted read but returned the correct absent")
    print("  [ok] bloom filters skip SSTables; a false positive never lies")


def demo_tombstone_resurrection() -> None:
    print("\nDemo 7: a node down past gc_grace resurrects a deleted row")
    GC = 10
    # --- Resurrection: delete, node stays down past gc_grace, no repair. ---
    cl = GcGraceCluster(["n1", "n2"], gc_grace=GC)
    cl.write("k", "v", ts=1)                 # both replicas hold v
    cl.bring_down("n2")                      # n2 goes offline (misses the delete)
    cl.delete("k", ts=2)                     # tombstone on n1 only
    assert cl.read("k") is None              # from the live view, k is deleted
    cl.compact("n1", now=2 + GC + 1)         # gc_grace elapsed -> n1 purges the
    assert cl.nodes["n1"].get("k") is None   #    tombstone; n1 now knows nothing
    cl.bring_up("n2")                        # n2 rejoins STILL holding ("v", ts=1)
    assert cl.read("k") == "v", "the deleted row came back — a zombie"

    # --- Prevention: run repair WITHIN gc_grace, before the purge. ---
    ok = GcGraceCluster(["n1", "n2"], gc_grace=GC)
    ok.write("k", "v", ts=1)
    ok.bring_down("n2")
    ok.delete("k", ts=2)                     # tombstone on n1
    ok.bring_up("n2")                        # n2 back BEFORE gc_grace elapses
    ok.repair("k")                           # anti-entropy pushes the tombstone
    ok.compact("n1", now=2 + GC + 1)         # now safe to purge on both nodes
    ok.compact("n2", now=2 + GC + 1)
    assert ok.read("k") is None, "repaired in time -> the delete sticks"
    print("  no repair: n2 offline past gc_grace -> 'k' resurrected as 'v'; "
          "repair inside gc_grace -> delete stays deleted")
    print("  [ok] run nodetool repair within gc_grace_seconds or lose deletes")


def demo_how_real_cassandra_differs() -> None:
    print(
        "\n[note] How the real system differs: real Cassandra hashes partition "
        "keys with Murmur3 onto a 64-bit vnode token ring across many nodes and "
        "datacenters; SSTables are on-disk sorted files with real per-table Bloom "
        "filters, partition indexes and summaries (we scan dicts). Timestamps are "
        "client-supplied microsecond clocks, so real clock skew — not our logical "
        "counter — is what makes last-write-wins lose data. Compaction (STCS/LCS/"
        "TWCS), hinted handoff, gossip membership, LOCAL_QUORUM per-DC tuning, and "
        "Paxos-based lightweight transactions are all real subsystems here reduced "
        "to their decisions. gc_grace_seconds defaults to 10 days, not our small "
        "integer. Aerospike's digest/sprig/hybrid-memory internals are Day 25b. "
        "This file models the placement, LSM, quorum, bloom and tombstone "
        "SEMANTICS, not the wire protocol, the disk format, or the JVM."
    )


def main() -> None:
    demo_partition_by_key()
    demo_lsm_flush_and_merge()
    demo_tombstone_and_compaction()
    demo_quorum_strong_consistency()
    demo_eventual_consistency_window()
    demo_bloom_filter_skips_sstables()
    demo_tombstone_resurrection()
    demo_how_real_cassandra_differs()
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
# - READ PATH is bloom-gated merge: memtable, then SSTables newest->oldest with a
#   per-table Bloom filter to skip the ones that can't hold the key (a false
#   positive costs a wasted read, never a wrong answer). That merge is why LSM
#   point reads cost more than a B+ tree's single tree descent.
# - COMPACTION strategy is a per-table choice: STCS (write-friendly, high space
#   amp), LCS (read-friendly, high write amp), TWCS (time-series/TTL — whole
#   windows age out and drop with no tombstone churn).
# - ZOMBIE ROWS: a delete is a tombstone kept gc_grace_seconds (default 10 days).
#   A replica down longer than that with no repair keeps the old value, and once
#   the tombstone is purged the delete is UNDONE. Run nodetool repair within
#   gc_grace; repair age vs gc_grace is the metric whose breach corrupts silently.
# - R+W>N is strong consistency for ONE key, NOT linearizability: no isolation,
#   concurrent writes resolve last-write-wins by (skewable) timestamp; LWT/Paxos
#   is the slow escape hatch. And never use Cassandra as a queue.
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
# - Apache Cassandra docs — Compaction — STCS, LCS and TWCS, their space/write
#   amplification trade-offs and when each is the right strategy —
#   https://cassandra.apache.org/doc/latest/cassandra/operating/compaction/
# - The Last Pickle, "About Deletes and Tombstones in Cassandra" — gc_grace_seconds,
#   why repair must run within it, and how deleted data resurrects otherwise —
#   https://thelastpickle.com/blog/2016/07/27/about-deletes-and-tombstones.html
# =============================================================================
