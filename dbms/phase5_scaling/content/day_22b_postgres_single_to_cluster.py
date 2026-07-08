"""
=============================================================================
Day 22b — Scaling ONE engine: PostgreSQL from a single node to a cluster
=============================================================================

Probed at: Uber, Stripe, Zerodha, any "we run Postgres, how do you scale it?"

Day 19 taught the *generic* leader/follower tradeoff. This file grounds it in a
REAL engine you will be asked about by name. We take a single PostgreSQL box and
walk it, step by step, into a multi-node cluster — and at each step we name the
actual Postgres mechanism, not an abstraction:

    single node -> streaming replica -> quorum sync commit -> automatic
    failover (Patroni) -> read scaling -> partitioning / sharding (Citus)

As always this is a clearly-labeled IN-PROCESS SIMULATION: the "WAL", the
"replication slot", the "standby", and the "DCS leader lease" are plain Python
objects. Postgres itself is not running. The point is to make the *mechanism and
its failure modes* reproducible, because those are what an interviewer probes.

-----------------------------------------------------------------------------
STEP 0 — ONE NODE.  Vertical first, and know its ceiling.
-----------------------------------------------------------------------------
A single primary handles writes AND reads. You scale it by making the box bigger
(more RAM for shared_buffers, faster NVMe, more cores) and by tuning — this is
the cheapest scaling and you do it first. The ceiling: one machine's write
throughput, its disk, and the blast radius when it dies. Everything below is
about pushing past that ceiling.

-----------------------------------------------------------------------------
STEP 1 — STREAMING REPLICATION.  The WAL is the replication log.
-----------------------------------------------------------------------------
Every change in Postgres is first written to the WAL (write-ahead log) as records
addressed by an LSN (log sequence number — a monotonically increasing byte
offset). Replication is literally: SHIP THE WAL.

      client writes                              read-only queries
           |                                         ^         ^
           v         WAL stream (walsender)          |         |
      +----------+  --- LSN 0/1A .. 0/2F --->  +-----------+  +-----------+
      | PRIMARY  |                             | STANDBY 1 |  | STANDBY 2 |
      +----------+  <-- "applied up to 0/2A" --+-----------+  +-----------+
        walsender          (feedback)             walreceiver   (hot standby)

- The primary's `walsender` streams WAL; the standby's `walreceiver` applies it.
- A "hot standby" can serve READ-ONLY queries while it replays — that is your
  read-scaling knob, at the cost of replica lag (Day 19's stale-read problem).

REPLICATION SLOTS — the sharp edge. A slot makes the primary REMEMBER the last
LSN a standby confirmed, and REFUSE to recycle WAL the standby hasn't consumed.
That stops a briefly-disconnected standby from "falling off the end" of the WAL
and needing a full rebuild. The trap: if that standby stays DOWN, the primary
keeps every WAL segment forever and the primary's DISK FILLS UP. `max_slot_wal_
keep_size` bounds it (Postgres 13+). Slots are a top-3 real-world Postgres outage.

-----------------------------------------------------------------------------
STEP 2 — SYNC vs ASYNC, done the Postgres way (quorum commit)
-----------------------------------------------------------------------------
`synchronous_commit` + `synchronous_standby_names` control durability:
  - async (default): commit returns as soon as WAL hits the primary's disk.
    Fast; a standby can be behind; failover can lose the un-shipped tail.
  - `ANY 1 (s1, s2, s3)`: QUORUM commit — the transaction waits until ANY ONE of
    the three standbys confirms. Bounds data loss to "we lost the primary AND the
    one standby that had it," without paying the slowest-standby tax every time.
  - `remote_apply`: the standby must have APPLIED (not just received) the WAL
    before commit returns -> a read on that standby is read-your-writes safe.
This is exactly Day 19's sync/async/semi-sync, but with the real knobs.

-----------------------------------------------------------------------------
STEP 3 — AUTOMATIC FAILOVER.  The hard part is NOT promoting; it's fencing.
-----------------------------------------------------------------------------
Promoting a standby is one command (`pg_promote()`). The danger is SPLIT-BRAIN:
the old primary was only network-partitioned, not dead, and now TWO nodes accept
writes and diverge. You cannot solve this inside Postgres — you need an external
source of truth. Patroni stores a LEADER LEASE in a DCS (etcd/Consul/ZooKeeper,
Raft-backed — see infra/phase3_coordination). Only the lease holder is primary;
a node that loses the lease demotes itself (and a hardware watchdog kills it if
it can't). On failover the new primary starts a new TIMELINE so the old one's
divergent WAL can never be replayed by mistake. Async failover can lose the
old primary's un-replicated tail (RPO > 0); quorum sync makes RPO = 0.

-----------------------------------------------------------------------------
STEP 4 — SHARDING.  Core Postgres does NOT shard writes. Be honest about this.
-----------------------------------------------------------------------------
- DECLARATIVE PARTITIONING splits ONE big table into partitions BY RANGE/HASH/
  LIST — but all partitions live on ONE node. It buys pruning, cheaper VACUUM,
  and fast partition drop for time-series. It does NOT scale writes across nodes.
- To shard across MACHINES you reach for CITUS (an extension): a COORDINATOR
  hashes the distribution key into shards spread over WORKER nodes and routes
  each query to the worker(s) holding the relevant shards. Now writes scale out —
  at the cost of cross-shard joins/transactions and a distribution-key choice you
  live with (same hot-key and resharding pain as Day 20).
=============================================================================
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


def main() -> None:
    demo_streaming_and_slots()
    print()
    demo_quorum_commit()
    print()
    demo_failover_fencing()
    print()
    demo_partitioning_and_sharding()
    print("\nAll Postgres single->cluster demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Scale a single Postgres in this order: tune/enlarge the box -> add streaming
#   replicas for reads & HA -> quorum sync for RPO=0 -> automate failover ->
#   only then shard. Say the steps in this order and you sound operational.
# - Streaming replication ships the WAL by LSN; a hot standby serves reads but
#   lags. A REPLICATION SLOT stops a reconnecting standby from falling off the
#   WAL, but a DEAD standby's slot pins WAL and fills the primary's disk — bound
#   it with max_slot_wal_keep_size. This is a classic real Postgres outage.
# - synchronous_standby_names='ANY k (...)' is quorum commit: durable once k
#   standbys confirm, so one slow standby can't stall writes. remote_apply makes
#   a standby read read-your-writes safe. This is Day 19's sync/async with real knobs.
# - Failover's hard problem is FENCING, not promotion. Split-brain is solved
#   OUTSIDE Postgres: Patroni keeps a leader lease in a DCS (etcd/Consul, Raft) so
#   only one primary exists; the new primary bumps the TIMELINE. Async failover
#   has RPO>0 (lost tail); quorum sync gives RPO=0.
# - Core Postgres does NOT shard writes. Declarative partitioning splits one table
#   on ONE node (pruning/VACUUM/drop wins). Citus distributes shards across worker
#   nodes for real write scale-out — with cross-shard joins and hot-key/resharding
#   costs (Day 20). Being honest about this boundary is a senior signal.
# - Cross-links: Day 19 (leader/follower & read-your-writes), Day 20 (sharding &
#   hot keys), Day 21 (CAP), infra/phase3_coordination (etcd/Raft under Patroni),
#   Day 22c (MariaDB/Galera — the synchronous MULTI-primary contrast to this).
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
# =============================================================================
