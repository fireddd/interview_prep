"""
=============================================================================
Day 22b — Scaling ONE engine: PostgreSQL from a single node to a cluster
       (the WAL, MVCC, XID wraparound, and how a slot fills your disk)
=============================================================================

Probed at: Uber, Stripe, Zerodha, Instacart, Datadog — any "we run Postgres,
how do you scale it, and what breaks it at 3am?" round.

Day 19 taught the *generic* leader/follower tradeoff. This file grounds it in a
REAL engine you will be asked about by name. We take a single PostgreSQL box and
walk it, step by step, into a multi-node cluster — and at each step we name the
actual Postgres mechanism, not an abstraction: streaming replication, quorum
`synchronous_commit`, Patroni failover, declarative partitioning, and Citus.

The thing a candidate who has actually operated Postgres says — and a candidate
who has only read about it does not — is that Postgres's two defining internals
are the WAL and MVCC, and that its two signature outages both fall straight out
of them: an abandoned replication SLOT fills the disk with retained WAL, and an
un-frozen transaction-ID horizon marches toward WRAPAROUND until the database
refuses writes. Neither shows up in a feature list; both are what pages you.

This is a clearly-labeled IN-PROCESS SIMULATION. There is no disk, no network,
no cluster. The "WAL" is a Python list addressed by an integer LSN; the
"replication slot", the "standby", the "DCS leader lease", and the freeze
horizon are plain objects. Postgres itself is not running. We model the state
machine and its failure modes — the part an interviewer actually probes.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE WAL IS THE SOURCE OF TRUTH (write-ahead logging). Before Postgres
   changes a heap page (a table's actual data page in shared_buffers), it first
   writes a WAL record describing that change. "Write-ahead" is literal: the log
   record is durable before the data page it describes. On crash, redo replays
   the WAL forward from the last checkpoint to reconstruct pages that never made
   it to disk. `wal_level` controls how much goes in: `replica` (enough for
   physical streaming + crash recovery) or `logical` (enough to DECODE row-level
   changes, the basis of logical replication / CDC).

   THE WRITE PATH, step by step:
     1. A statement modifies a row; the change is applied to the heap page in
        shared_buffers (the page is now "dirty", not yet on disk).
     2. A WAL record for that change is appended to `wal_buffers` in memory.
     3. At COMMIT, the WAL up to this transaction's commit record is flushed
        (fsync) to the WAL files on disk. `synchronous_commit` controls exactly
        how much waiting this fsync — and any standby — imposes (see (d)).
     4. The `walsender` process streams those WAL bytes to each standby's
        `walreceiver`, which writes them and hands them to the startup process,
        which APPLIES them (redo) to the standby's own pages.
     5. Dirty heap pages are written back lazily by the checkpointer/bgwriter —
        NOT at commit. Durability comes from the WAL fsync, not the page write.

   FULL PAGE WRITES. The very first change to a given page AFTER a checkpoint is
   logged as a FULL PAGE IMAGE — the entire 8KB page, not just the delta
   (`full_page_writes=on`). This protects against TORN PAGES: if the OS crashes
   mid-write and only part of an 8KB page reached disk, redo can restore the
   whole page from the WAL image instead of applying a delta to a half-written
   page. The cost: WAL volume SPIKES right after every checkpoint, because every
   touched page pays a full-image toll once per checkpoint cycle.

   CHECKPOINTS. A checkpoint flushes all dirty pages and records "everything up
   to LSN X is safely on disk", so redo never has to start earlier than X.
   `checkpoint_timeout` (time-based) and `max_wal_size` (WAL-volume-based)
   trigger them. Checkpoints too frequent = constant full-page-write overhead
   and I/O; too rare = a huge WAL to replay after a crash and a longer recovery.
   A CHECKPOINT STORM (many dirty pages flushed at once because max_wal_size was
   hit) shows up in monitoring as a periodic I/O spike — that is the checkpointer,
   not your query load.

b) MVCC — MULTI-VERSION CONCURRENCY CONTROL. Postgres never overwrites a row in
   place. Every row version (tuple) carries two system columns: `xmin` (the xid
   that CREATED this version) and `xmax` (the xid that DELETED/superseded it, or
   0 if live). A transaction's SNAPSHOT is (xmin, xmax, list of in-progress
   xids): a tuple is visible if its creator committed before the snapshot and it
   was not deleted by anyone visible to the snapshot. Readers never block
   writers and writers never block readers, because they simply see different
   versions.

   The bill for that: an UPDATE writes a NEW tuple and marks the old one dead;
   the old versions are DEAD TUPLES that pile up (BLOAT). `VACUUM` reclaims dead
   tuples for reuse (and `autovacuum` runs it in the background); `ANALYZE`
   refreshes the planner's statistics. The HOT (Heap-Only Tuple) optimization is
   the escape hatch: if no INDEXED column changed AND the new version fits on the
   SAME page, Postgres chains the new version off the old on that one page and
   does NOT touch any index — cheap update, no index bloat. HOT is why "don't
   index columns you update constantly" is real advice.

   There is a consequence people miss: Postgres has NO CLUSTERED INDEX. The heap
   is a heap. A secondary (or even primary-key) index entry points at a `ctid` —
   the physical (page, offset) location of a tuple. When a non-HOT UPDATE moves a
   row to a new tuple, every index must be updated to the new ctid. This is why
   UPDATEs can be surprisingly expensive and why VACUUM exists at all.

c) STREAMING REPLICATION — physical, and the SLOT trap.

      client writes                              read-only queries
           |                                         ^         ^
           v         WAL stream (walsender)          |         |
      +----------+  --- LSN 0/1A .. 0/2F --->  +-----------+  +-----------+
      | PRIMARY  |                             | STANDBY 1 |  | STANDBY 2 |
      +----------+  <-- "applied up to 0/2A" --+-----------+  +-----------+
        walsender          (feedback)             walreceiver   (hot standby)

   A HOT STANDBY serves READ-ONLY queries while it replays, at the cost of
   replica lag (Day 19's stale-read problem). A REPLICATION SLOT makes the
   primary REMEMBER the last LSN a standby confirmed and REFUSE to recycle WAL
   the standby hasn't consumed — so a briefly-disconnected standby can resume
   with an incremental stream instead of a full rebuild.

   THE SECOND SIGNATURE OUTAGE: an INACTIVE slot retains WAL FOREVER. If the
   standby (or a logical consumer like a Debezium connector) stays down, its slot
   pins every WAL segment since its last confirmed LSN, and the primary's disk
   FILLS UP until writes fail. `max_slot_wal_keep_size` (Postgres 13+) bounds
   how much WAL a slot may pin before Postgres invalidates the slot instead of
   running the primary out of disk. Monitoring inactive slots is not optional.

d) SYNCHRONOUS COMMIT LEVELS — what each one actually promises.
   `synchronous_commit` (with `synchronous_standby_names` to name the sync set):
     - `off`         : commit returns before even the LOCAL WAL fsync. A small
                       window of committed-but-lost writes on a primary crash —
                       but never corruption. Fastest.
     - `local`       : wait for the LOCAL WAL fsync only; ignore standbys.
                       Durable on the primary, no standby wait.
     - `remote_write`: additionally wait until a sync standby has RECEIVED the
                       WAL into its OS (not necessarily fsync'd). Survives the
                       standby's postgres crashing, not its OS crashing.
     - `on` (default): wait until a sync standby has FLUSHED (fsync) the WAL to
                       its disk. Durable on the standby's disk.
     - `remote_apply`: wait until a sync standby has APPLIED (replayed) the WAL,
                       so a query on THAT standby will see the write. This is the
                       ONLY level that gives read-your-writes on a replica — and
                       it is the slowest.
   With `synchronous_standby_names = 'ANY k (...)'` you get QUORUM commit: the
   commit waits for ANY k of the named standbys, so one slow standby cannot stall
   writes. This is exactly Day 19's sync/async/semi-sync, spelled with the real
   knobs.

e) LOGICAL vs PHYSICAL REPLICATION.
     - PHYSICAL (streaming) ships WAL BYTES. The replica is byte-for-byte
       identical, must run the SAME major version, and replicates the WHOLE
       cluster. This is what streaming replication and Patroni use.
     - LOGICAL DECODES the WAL into ROW CHANGES (insert/update/delete on tables
       you select) and publishes them. It works ACROSS major versions, can
       replicate a SUBSET of tables into a differently-shaped target, and is the
       foundation of CDC pipelines (Debezium) and zero-downtime major upgrades.
   Same WAL, two consumers: one wants the bytes, one wants the meaning.

f) FAILOVER — the hard part is FENCING, not promoting. Promoting a standby is one
   command (`pg_promote()`). The danger is SPLIT-BRAIN: the old primary was only
   network-partitioned, not dead, and now TWO nodes accept writes and diverge.
   You cannot solve this inside Postgres — you need an external source of truth.
   Patroni stores a LEADER LEASE in a DCS (etcd/Consul/ZooKeeper, Raft-backed —
   see infra/phase3_coordination). Only the lease holder is primary; a node that
   loses the lease demotes itself (a hardware watchdog kills it if it can't). On
   failover the new primary starts a new TIMELINE so the old one's divergent WAL
   can never be replayed by mistake. Async failover can lose the old primary's
   un-replicated tail (RPO > 0); quorum sync makes RPO = 0.

g) SHARDING — core Postgres does NOT shard writes; be honest about this.
     - DECLARATIVE PARTITIONING splits ONE big table into partitions BY
       RANGE/HASH/LIST, but all partitions live on ONE node. It buys pruning,
       cheaper VACUUM, and fast partition drop for time-series. It does NOT scale
       writes across machines.
     - CITUS (an extension) shards across MACHINES: a COORDINATOR hashes the
       distribution key into shards spread over WORKER nodes and routes each
       query to the worker(s) holding the relevant shards. Writes scale out — at
       the cost of cross-shard joins/transactions and a distribution-key choice
       you live with (the same hot-key and resharding pain as Day 20).

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- General-purpose OLTP with real transactions, rich SQL, constraints, and joins:
  Postgres is the sensible default and scales vertically a very long way.
- Read-heavy workloads: add hot standbys and route reads to them (accepting lag,
  or paying `remote_apply` for read-your-writes on a specific replica).
- Mixed workloads that want strong single-node consistency plus HA: one primary
  + quorum sync + Patroni gives RPO=0 with an automated, fenced failover.
- Time-series / retention-heavy tables: declarative partitioning by range makes
  "drop last month" an instant metadata operation instead of a giant DELETE.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- VERY high write throughput concentrated on ONE table beyond a single box:
  Postgres has a single writer per shard. Reach for Citus (shard the write) or a
  purpose-built distributed store; do not expect core Postgres to write-scale
  horizontally.
- MASSIVE analytical scans (aggregate billions of rows): a row store re-reads
  whole tuples to touch one column. Reach for a COLUMNAR engine — ClickHouse,
  DuckDB, or a warehouse (see Day 31 columnar storage / Day 30 OLAP vs OLTP).
- CONNECTION-PER-REQUEST at scale with no pooler: every Postgres backend is a
  full OS PROCESS (~10MB), and `max_connections` is a hard ceiling. Put PgBouncer
  in front (cross-ref Day 22d) rather than letting each app instance open
  hundreds of direct connections.
- Anything that treats an abandoned replication slot or an idle-in-transaction
  session as harmless — on Postgres those are how you run out of disk and how you
  march toward XID wraparound, respectively.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- REPLICATION LAG IN BYTES, not seconds: `pg_current_wal_lsn() - replay_lsn` per
  standby (from `pg_stat_replication`). Seconds-of-lag lies when write rate
  changes; bytes is the honest backlog. This is the LEADING indicator of a
  standby falling behind.
- `age(datfrozenxid)` per database (and `age(relfrozenxid)` per table): how close
  you are to transaction-ID WRAPAROUND. THIS IS THE 3AM PAGE. Autovacuum starts
  emergency freezing at `autovacuum_freeze_max_age` (default 200M); alert WELL
  before that, and never let it climb toward the ~2^31 wall.
- INACTIVE / UNUSED replication slots (`pg_replication_slots.active = false` with
  a growing `restart_lsn` gap): an abandoned slot silently pins WAL and fills the
  disk. Pair with free disk headroom on the WAL volume.
- DEAD TUPLE ratio and autovacuum lag (`pg_stat_user_tables.n_dead_tup`,
  `last_autovacuum`): rising dead tuples = bloat and slowing scans; autovacuum
  falling behind is the leading indicator.
- `idle in transaction` sessions and their age (`pg_stat_activity`): a session
  that BEGAN a transaction and walked away pins the oldest xmin, blocks VACUUM
  from freezing, and is a common root cause of both bloat and wraparound.
- BUFFER CACHE HIT RATIO (`pg_statio_*`): a sudden drop means the working set no
  longer fits in shared_buffers/OS cache.
- CHECKPOINT frequency and `checkpoints_req` vs `checkpoints_timed`
  (`pg_stat_bgwriter`): lots of REQUESTED checkpoints means max_wal_size is too
  small and you are storming.
- WAL GENERATION RATE (bytes/sec of LSN advance): capacity-plans slots, archiving,
  and standby bandwidth.
- CONNECTION COUNT vs `max_connections`: each backend is a process; running out
  is an outage (see Day 22d).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Postgres has no clustered index. What does a secondary index point at?"
   A `ctid` — the physical (page, offset) location of a tuple in the heap. The
   heap is unordered. That is why a non-HOT UPDATE (which writes a new tuple)
   must update every index to the new ctid, and why VACUUM exists: to reclaim the
   dead tuples MVCC leaves behind. (COMMON MISCONCEPTION: "the primary key
   physically orders the table like InnoDB." It does not — InnoDB is
   index-organized; Postgres is a heap.)

Q: "The disk filled up on a healthy primary with no traffic spike. Why?"
   Almost always one of two things. (1) An INACTIVE replication slot — a dead
   standby or a stopped Debezium connector — pinned WAL that could not be
   recycled; bound it with `max_slot_wal_keep_size` and drop dead slots. (2)
   BLOAT: dead tuples that autovacuum could not reclaim, often because something
   was pinning the oldest xmin.

Q: "What is `idle in transaction` and why does it hurt?"
   A connection that ran BEGIN, did some work, and then sat there without
   COMMIT/ROLLBACK. It holds locks, and it pins the oldest xmin — so VACUUM
   cannot freeze or reclaim anything newer than that transaction started. Left
   long enough it causes bloat and, combined with churn, drives XID wraparound.
   `idle_in_transaction_session_timeout` reaps them.

Q: "Explain transaction-ID wraparound and how you'd prevent the outage."
   XIDs are 32-bit and compared MODULO 2^31, so "older/newer" is a rolling
   window. VACUUM must FREEZE old tuples (mark them as permanently-in-the-past)
   before their creating xid gets ~2^31 transactions old. If autovacuum can't
   keep up — because a long transaction, an abandoned slot, or an idle prepared
   transaction pins the oldest xmin so nothing can be frozen — Postgres first
   warns, then REFUSES writes, then requires a single-user-mode VACUUM to
   recover. Prevention: alert on `age(datfrozenxid)`, kill idle-in-transaction
   sessions, and never leave slots or prepared transactions abandoned.

Q: "Sync replication is on. Does a read on the standby see my just-committed
    write?"
   Only with `synchronous_commit = remote_apply`. `on` and `remote_write`
   guarantee the WAL is DURABLE on the standby, but the standby may not have
   APPLIED it yet, so a read there can still be stale. remote_apply is the only
   level that waits for apply — and it's the slowest. (This is the same
   delivered-vs-applied gap as Galera's virtually-synchronous model in Day 22c.)

Q: "Physical vs logical replication — when would you pick logical?"
   Physical ships WAL bytes: identical replica, same major version, whole
   cluster — use it for HA/read replicas. Logical decodes WAL into row changes:
   cross-version, selective tables, reshaped targets — use it for CDC/Debezium
   and for zero-downtime major-version upgrades.

Q: "When would you NOT reach for Postgres?"
   For write throughput on one entity beyond a single box (shard with Citus or
   pick a distributed store), for billion-row analytical scans (columnar engine —
   Day 31), and for connection-per-request at scale without PgBouncer in front
   (Day 22d). Being explicit about these boundaries is the senior signal.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models the MECHANISMS, not the bytes: the WAL is a list keyed by an
integer LSN; a replication slot is the last confirmed LSN per standby and pins
what may be recycled; quorum commit is a count of standbys that reached a write
LSN; failover is a single leader lease in a tiny DCS plus an RPO computed from
LSN gaps; the freeze horizon is an integer `datfrozenxid` that VACUUM can only
advance up to the oldest running xid; and `synchronous_commit` levels are
modeled purely by what each level PROMISES. It deliberately omits: real WAL
records and full-page images, actual fsync/checkpoints, on-disk page layout,
MVCC visibility rules beyond the freeze horizon, and Citus's real query router.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Optional


# --- STEP 1: the WAL, a streaming standby, and a replication slot ------------

@dataclass
class Standby:
    """A hot standby that replays the primary's WAL up to some LSN."""
    name: str
    applied_lsn: int = 0
    connected: bool = True

    def receive(self, upto_lsn: int) -> None:
        """Apply streamed WAL up to `upto_lsn` (only while connected)."""
        if self.connected:
            self.applied_lsn = upto_lsn


class Primary:
    """A single Postgres primary that streams its WAL to standbys.

    The WAL is modeled as a list of records addressed by LSN (here just an
    integer index). Replication slots track, per standby, the last confirmed
    LSN and pin WAL so it cannot be recycled until every slot has consumed it.
    """

    def __init__(self) -> None:
        self._wal: list[tuple[int, str, object]] = []   # (lsn, key, value)
        self._lsn = 0
        self._earliest_lsn = 1          # oldest WAL record still retained
        self.standbys: list[Standby] = []
        self.slots: dict[str, int] = {}  # standby name -> confirmed LSN (a slot)

    @property
    def lsn(self) -> int:
        return self._lsn

    def add_standby(self, s: Standby, *, slot: bool = True) -> None:
        self.standbys.append(s)
        if slot:
            self.slots[s.name] = 0       # a persistent replication slot

    def write(self, key: str, value: object) -> int:
        """Append one WAL record and return its LSN (commit is async here)."""
        self._lsn += 1
        self._wal.append((self._lsn, key, value))
        return self._lsn

    def stream(self) -> None:
        """Push WAL to every connected standby; advance their slots."""
        for s in self.standbys:
            s.receive(self._lsn)
            if s.name in self.slots:
                self.slots[s.name] = s.applied_lsn

    def recycle_wal(self) -> int:
        """Trim WAL that every SLOT has already consumed; return retained count.

        Without slots we could trim up to what standbys applied. WITH slots we
        may only trim past min(slot LSNs) — so a down standby's slot pins WAL and
        the retained segment count grows without bound (the disk-fill outage).
        """
        floor = min(self.slots.values()) if self.slots else self._lsn
        # Keep everything strictly after `floor`.
        keep_from = floor + 1
        self._wal = [rec for rec in self._wal if rec[0] >= keep_from]
        self._earliest_lsn = keep_from
        return len(self._wal)

    def wal_retained(self) -> int:
        return len(self._wal)

    def drop_slot(self, name: str) -> None:
        """Drop a replication slot so the WAL it was pinning can be recycled.

        This is the fix for an abandoned slot filling the disk: once the slot is
        gone, `recycle_wal()` is no longer floored by that standby's stale LSN.
        """
        self.slots.pop(name, None)


# --- STEP 2: quorum synchronous commit (`ANY k`) -----------------------------

def quorum_commit_ok(applied_lsns: list[int], write_lsn: int, k: int) -> bool:
    """True if at least `k` standbys have applied `write_lsn` (synchronous ANY k).

    Models `synchronous_standby_names = 'ANY k (...)'`: the commit is durable
    once ANY k of the listed standbys confirm — one slow standby cannot block it.
    """
    confirmed = sum(1 for lsn in applied_lsns if lsn >= write_lsn)
    return confirmed >= k


# --- STEP 3: failover with a DCS leader lease (split-brain fencing) ----------

class DCS:
    """A tiny distributed config store holding the single leader lease.

    Stands in for etcd/Consul under Patroni: exactly one node can hold the lease
    at a time, so at most one primary exists even under a network partition.
    """

    def __init__(self) -> None:
        self._leader: Optional[str] = None

    def acquire(self, node: str) -> bool:
        if self._leader is None:
            self._leader = node
            return True
        return self._leader == node

    def release(self, node: str) -> None:
        if self._leader == node:
            self._leader = None

    @property
    def leader(self) -> Optional[str]:
        return self._leader


@dataclass
class FailoverResult:
    promoted: str
    new_timeline: int
    lost_writes: int          # RPO: writes the old primary had but the new one didn't


def failover(dcs: DCS, old_primary_lsn: int, candidate: Standby,
             old_leader_name: str, timeline: int) -> FailoverResult:
    """Promote `candidate` under a fresh lease; report data loss and new timeline.

    The old primary is fenced by losing the lease (it can no longer be leader).
    lost_writes = LSNs the old primary committed that the candidate never
    received (0 under quorum sync; > 0 under async if the tail wasn't shipped).
    """
    dcs.release(old_leader_name)
    assert dcs.acquire(candidate.name), "lease must be grantable after release"
    lost = max(0, old_primary_lsn - candidate.applied_lsn)
    return FailoverResult(candidate.name, timeline + 1, lost)


# --- STEP 4: partitioning (within-node) and Citus sharding (cross-node) ------

@dataclass
class RangePartitioned:
    """Declarative RANGE partitioning of ONE table on ONE node.

    `bounds` are the exclusive upper edges; a row routes to the first partition
    whose bound it falls under. Pruning = only the matching partition is scanned.
    """
    bounds: list[int]
    names: list[str] = field(default_factory=list)

    def partition_for(self, value: int) -> str:
        i = bisect_right(self.bounds, value)
        i = min(i, len(self.names) - 1)
        return self.names[i]


def citus_shard_for(distribution_key: str, n_shards: int) -> int:
    """Which Citus shard (0..n_shards-1) a key hashes to — spread over workers.

    Deterministic, stdlib hash so the demo is reproducible. Real Citus hashes the
    distribution column and a coordinator routes the query to the owning worker.
    """
    h = 2166136261
    for ch in distribution_key.encode():          # tiny FNV-1a, deterministic
        h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    return h % n_shards


# --- MVCC freeze horizon: the transaction-ID wraparound model ----------------

@dataclass
class XidHorizon:
    """Models the freeze horizon that VACUUM must keep advancing.

    `next_xid` is the counter Postgres hands out to new transactions.
    `oldest_running_xid` is the oldest transaction still in progress (or an idle-
    in-transaction session, or a slot/prepared txn) — NOTHING older than it can
    be frozen, because a still-running transaction might yet need to see those
    tuples. `datfrozenxid` is the oldest un-frozen xid in the database; its AGE
    (`next_xid - datfrozenxid`) is exactly what the wraparound alarms watch. When
    that age approaches ~2^31 Postgres starts refusing writes — the outage this
    models the pressure toward.
    """
    next_xid: int = 100
    oldest_running_xid: Optional[int] = None
    datfrozenxid: int = 1

    def begin_txn(self) -> int:
        """Start a transaction; the first open one becomes the pinning xmin."""
        xid = self.next_xid
        self.next_xid += 1
        if self.oldest_running_xid is None:
            self.oldest_running_xid = xid
        return xid

    def end_oldest_txn(self) -> None:
        """The long-running transaction finally commits/rolls back and releases
        its hold on the oldest xmin."""
        self.oldest_running_xid = None

    def vacuum_freeze(self) -> int:
        """Autovacuum freezes what it can: advance `datfrozenxid` up to — but not
        past — the oldest thing still pinning tuples. Returns the new age. A long
        transaction caps how far this can go, which is the whole trap."""
        horizon = (self.oldest_running_xid
                   if self.oldest_running_xid is not None else self.next_xid)
        self.datfrozenxid = max(self.datfrozenxid, horizon)
        return self.age()

    def age(self) -> int:
        """`age(datfrozenxid)`: distance to the wraparound wall (the 3am metric)."""
        return self.next_xid - self.datfrozenxid


# --- synchronous_commit levels: what each one actually PROMISES ---------------

SYNC_COMMIT_LEVELS = ("off", "local", "remote_write", "on", "remote_apply")


def waits_for_standby(level: str) -> bool:
    """True if commit BLOCKS on a synchronous standby confirming.

    `off`/`local` return once the WAL is (or isn't) on the PRIMARY's disk and
    never wait for a standby. `remote_write`/`on`/`remote_apply` all hold the
    commit until a sync standby confirms — progressively more of it: received
    into the OS, fsync'd to disk, then actually replayed.
    """
    return level in ("remote_write", "on", "remote_apply")


def read_your_writes_on_replica(level: str) -> bool:
    """True only if a read on the sync standby is GUARANTEED to see the write.

    Only `remote_apply` waits for the standby to APPLY (redo) the WAL, making the
    change visible to queries there. Every weaker level can have the WAL durable
    on the standby yet not-yet-applied, so a peer read can still be stale.
    """
    return level == "remote_apply"


# --- Demos ------------------------------------------------------------------

def demo_streaming_and_slots() -> None:
    print("Demo 1: streaming replication + a replication slot pinning WAL")
    p = Primary()
    live = Standby("standby-live")
    down = Standby("standby-down")
    p.add_standby(live, slot=True)
    p.add_standby(down, slot=True)

    for i in range(5):
        p.write(f"row:{i}", i)
    p.stream()                                   # both standbys caught up
    assert live.applied_lsn == 5 and down.applied_lsn == 5
    assert p.recycle_wal() == 0                  # every slot consumed all WAL

    # The 'down' standby disconnects, then the primary keeps writing.
    down.connected = False
    for i in range(5, 9):
        p.write(f"row:{i}", i)
    p.stream()                                   # only 'live' advances
    retained = p.recycle_wal()
    print(f"  live applied LSN={live.applied_lsn}, down stuck at LSN={down.applied_lsn}")
    print(f"  slot for 'down' PINS WAL -> primary still retains {retained} record(s)")
    assert live.applied_lsn == 9 and down.applied_lsn == 5
    assert retained == 4                          # LSNs 6..9 cannot be recycled
    print("  (this is how a dead standby's slot fills the primary's disk)")


def demo_quorum_commit() -> None:
    print("Demo 2: ANY-1 quorum sync commit tolerates one slow standby")
    # Three standbys; one is lagging. A write at LSN 100 is durable once ANY 1
    # of them confirms, so the slow one cannot block commits.
    applied = [100, 100, 42]                      # two current, one lagging
    assert quorum_commit_ok(applied, write_lsn=100, k=1) is True
    # Requiring ALL THREE (ANY 3) would block on the lagging standby.
    assert quorum_commit_ok(applied, write_lsn=100, k=3) is False
    print("  ANY 1 -> committed; ANY 3 -> blocked on the lagging standby")


def demo_failover_fencing() -> None:
    print("Demo 3: automatic failover — lease fencing + RPO")
    dcs = DCS()
    assert dcs.acquire("primary-A")               # A holds the leader lease
    # Async replication: standby is 2 writes behind when A dies.
    standby = Standby("standby-B", applied_lsn=8)
    old_primary_lsn = 10
    res = failover(dcs, old_primary_lsn, standby, "primary-A", timeline=1)
    print(f"  promoted {res.promoted}, new timeline {res.new_timeline}, "
          f"lost {res.lost_writes} write(s) (async RPO>0)")
    assert res.promoted == "standby-B" and res.new_timeline == 2
    assert res.lost_writes == 2
    # Split-brain guard: the old primary cannot re-acquire the lease B now holds.
    assert dcs.acquire("primary-A") is False
    assert dcs.leader == "standby-B"
    print("  old primary is fenced: it cannot reclaim the lease -> no split-brain")


def demo_partitioning_and_sharding() -> None:
    print("Demo 4: within-node partitioning vs cross-node Citus sharding")
    # Declarative range partitioning by year — pruning, still ONE node.
    parts = RangePartitioned(bounds=[2023, 2024, 2025],
                             names=["p2022", "p2023", "p2024", "p2025plus"])
    assert parts.partition_for(2022) == "p2022"
    assert parts.partition_for(2024) == "p2024"
    assert parts.partition_for(2030) == "p2025plus"
    # Citus: distribution key hashes to a shard living on a worker node.
    shards = {citus_shard_for(f"tenant:{t}", n_shards=4) for t in range(100)}
    print(f"  range partition for 2024 -> {parts.partition_for(2024)} (same node)")
    print(f"  100 tenants spread across shards {sorted(shards)} (worker nodes)")
    assert shards == {0, 1, 2, 3}                 # keys fan out across all shards


def demo_xid_wraparound_pressure() -> None:
    print("Demo 5: transaction-ID wraparound pressure (THE Postgres 3am outage)")
    h = XidHorizon()
    # A long transaction opens and STAYS open — an analytics query, or an idle-
    # in-transaction session, or an abandoned slot pinning the oldest xmin.
    long_txn = h.begin_txn()
    for _ in range(50):                           # heavy churn behind it
        h.begin_txn()
    h.vacuum_freeze()                             # autovacuum tries to freeze...
    # ...but cannot advance the frozen horizon PAST the pinned oldest xmin.
    assert h.datfrozenxid == long_txn, (h.datfrozenxid, long_txn)
    age_pinned = h.age()

    for _ in range(50):                           # more churn, txn STILL open
        h.begin_txn()
    age_grown = h.vacuum_freeze()
    assert h.datfrozenxid == long_txn             # still stuck at the pin
    assert age_grown > age_pinned                 # age marches toward the wall

    # The instant the long transaction ends, VACUUM can freeze and the horizon
    # jumps forward — the age collapses. This is the fix: end the pin.
    h.end_oldest_txn()
    age_after = h.vacuum_freeze()
    assert age_after < age_pinned
    print(f"  long txn pinned datfrozenxid at {long_txn}; age grew to {age_grown}"
          f" while it stayed open, then dropped to {age_after} once it ended")


def demo_replication_slot_retains_wal() -> None:
    print("Demo 6: an inactive slot pins WAL until it advances or is dropped")
    p = Primary()
    live, dead = Standby("live"), Standby("dead")
    p.add_standby(live, slot=True)
    p.add_standby(dead, slot=True)
    for i in range(10):
        p.write(f"r{i}", i)

    dead.connected = False                        # this standby is gone
    p.stream()                                    # only 'live' advances its slot
    assert live.applied_lsn == 10 and dead.applied_lsn == 0
    # The dead slot (confirmed LSN 0) pins EVERY WAL record: nothing is freed.
    assert p.recycle_wal() == 10

    # Fix path 1 — the slot advances: bring the standby back and it catches up.
    dead.connected = True
    p.stream()
    assert p.recycle_wal() == 0                   # both slots caught up -> WAL freed
    print("  dead slot pinned all 10 WAL records; advancing it drained the disk")

    # Fix path 2 — drop the abandoned slot entirely (the standby is never coming
    # back). WAL beyond the surviving slots' floor can now be recycled.
    p2 = Primary()
    only_live, gone = Standby("only_live"), Standby("gone")
    p2.add_standby(only_live, slot=True)
    p2.add_standby(gone, slot=True)
    for i in range(10):
        p2.write(f"r{i}", i)
    gone.connected = False
    p2.stream()
    assert p2.recycle_wal() == 10                 # 'gone' slot pins everything
    p2.drop_slot("gone")
    assert p2.recycle_wal() == 0                  # dropping it releases the WAL
    print("  a permanently-dead slot must be DROPPED (max_slot_wal_keep_size)")


def demo_sync_commit_levels() -> None:
    print("Demo 7: synchronous_commit — only remote_apply is read-your-writes")
    # Only remote_apply waits for the standby to APPLY the WAL, so only there is
    # a follow-up read on that standby guaranteed to see the write.
    assert read_your_writes_on_replica("remote_apply") is True
    for weaker in ("off", "local", "remote_write", "on"):
        assert read_your_writes_on_replica(weaker) is False
    # off/local don't wait for a standby at all; remote_write/on/remote_apply do.
    assert waits_for_standby("off") is False and waits_for_standby("local") is False
    for waiting in ("remote_write", "on", "remote_apply"):
        assert waits_for_standby(waiting) is True
    # The five levels, weakest durability -> strongest, are all accounted for.
    assert set(SYNC_COMMIT_LEVELS) == {"off", "local", "remote_write",
                                       "on", "remote_apply"}
    print("  off/local: no standby wait; remote_write/on: durable on standby; "
          "remote_apply: applied -> the ONLY read-your-writes level")


def demo_how_real_postgres_differs() -> None:
    """One honest print about the gap between this model and real Postgres."""
    print(
        "[note] How the real system differs: real Postgres writes WAL records "
        "through wal_buffers and fsyncs at commit; the first change to a page "
        "after a checkpoint is logged as a FULL PAGE IMAGE (full_page_writes) to "
        "survive torn pages, so WAL volume spikes right after each checkpoint. A "
        "secondary index entry points at a ctid (physical tuple location), so a "
        "non-HOT UPDATE writes a new tuple and touches every index; VACUUM "
        "reclaims the dead versions and advances datfrozenxid. Autovacuum, the "
        "checkpointer, bgwriter, and walsender are real background processes "
        "racing your write load — none of which this integer-LSN model runs. "
        "Wraparound and slot-retention here are modeled as counters, not the "
        "actual single-user-mode-VACUUM recovery or on-disk WAL segments."
    )


def main() -> None:
    demo_streaming_and_slots()
    print()
    demo_quorum_commit()
    print()
    demo_failover_fencing()
    print()
    demo_partitioning_and_sharding()
    print()
    demo_xid_wraparound_pressure()
    print()
    demo_replication_slot_retains_wal()
    print()
    demo_sync_commit_levels()
    print()
    demo_how_real_postgres_differs()
    print("\nAll Postgres single->cluster demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The WAL is the source of truth: a change is logged before its heap page is
#   written, commit is durable at the WAL fsync (not the page write), and the
#   first change to a page after a checkpoint is a FULL PAGE IMAGE (torn-page
#   protection) — which is why WAL volume spikes right after every checkpoint.
# - MVCC never overwrites: each tuple carries xmin/xmax, UPDATEs write new
#   versions, and dead tuples pile up until VACUUM reclaims them. Postgres has NO
#   clustered index — a secondary index points at a ctid (physical location), so
#   a non-HOT UPDATE touches every index. HOT updates avoid that when no indexed
#   column changed and the new version fits on the same page.
# - THE signature outage is transaction-ID WRAPAROUND: XIDs are 32-bit compared
#   mod 2^31; if a long transaction, an abandoned slot, or an idle prepared txn
#   pins the oldest xmin, VACUUM can't freeze, age(datfrozenxid) climbs, and
#   Postgres warns -> refuses writes -> demands a single-user-mode VACUUM. Alert
#   on age(datfrozenxid) well before 200M. The second outage: an INACTIVE
#   replication slot retains WAL forever and fills the disk (bound it with
#   max_slot_wal_keep_size; drop dead slots).
# - synchronous_commit levels, weakest->strongest: off / local / remote_write /
#   on / remote_apply. off/local never wait for a standby; remote_write/on make
#   the standby DURABLE; only remote_apply waits for APPLY, so it is the ONLY
#   level giving read-your-writes on a replica. 'ANY k (...)' = quorum commit so
#   one slow standby can't stall writes.
# - Physical replication ships WAL bytes (identical replica, same major version,
#   whole cluster); logical decodes WAL into row changes (cross-version,
#   selective tables — the basis of CDC/Debezium and zero-downtime upgrades).
#   Failover's hard part is FENCING: Patroni keeps a leader lease in a DCS
#   (etcd/Consul, Raft), the new primary bumps the TIMELINE; async failover has
#   RPO>0, quorum sync gives RPO=0. Core Postgres does NOT shard writes — Citus
#   does (with cross-shard-join and hot-key costs, Day 20).
# - Cross-links: Day 19 (leader/follower & read-your-writes), Day 20 (sharding &
#   hot keys), Day 21 (CAP), Day 22c (Galera's delivered-vs-applied gap mirrors
#   remote_apply), Day 22d (PgBouncer; per-request connections), Day 31 (columnar
#   for scans), infra/phase3_coordination (etcd/Raft under Patroni).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - PostgreSQL manual — "Streaming Replication Slots" — exactly how a slot pins
#   WAL for a standby (and the disk-fill trap this lesson warns about) —
#   https://www.postgresql.org/docs/current/warm-standby.html#STREAMING-REPLICATION-SLOTS
# - PostgreSQL manual — "Synchronous Replication" — synchronous_standby_names,
#   the ANY-k quorum-commit syntax, and the durability knobs —
#   https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION
# - Patroni docs — how automatic failover & leader election run over a DCS
#   (the split-brain fencing described here) —
#   https://patroni.readthedocs.io/en/latest/README.html
# - Citus — "Choosing the distribution column" — how sharding across worker
#   nodes actually routes queries —
#   https://docs.citusdata.com/en/stable/sharding/data_modeling.html
# - PostgreSQL manual — "Routine Vacuuming" — MVCC dead tuples, freezing, and the
#   transaction-ID wraparound failure (age(datfrozenxid), the outage above) —
#   https://www.postgresql.org/docs/current/routine-vacuuming.html
# - PostgreSQL manual — "Write-Ahead Logging (WAL)" — full_page_writes,
#   checkpoints, and why durability comes from the WAL fsync, not the page write —
#   https://www.postgresql.org/docs/current/wal-intro.html
# =============================================================================
