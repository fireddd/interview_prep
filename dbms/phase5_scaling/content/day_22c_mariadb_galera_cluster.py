"""
=============================================================================
Day 22c — Scaling ONE engine: MariaDB from a single node to a Galera cluster
=============================================================================

Probed at: fintechs and shops running the MySQL/MariaDB family (a huge share of
the industry), and anyone who asks "how is multi-primary different from Postgres?"

Day 22b scaled Postgres: SINGLE primary + streaming replicas + orchestrated
failover. MariaDB can be run the same async way — but it also ships a genuinely
different clustering model, GALERA, that is VIRTUALLY SYNCHRONOUS and
MULTI-PRIMARY: every node accepts writes and there is no failover step at all.
("Virtually", not fully, synchronous — see STEP 2; the distinction is the single
most common Galera interview trap.) Knowing *why* you'd pick one over the other
is the interview payoff.

Same rules as the rest of the phase: this is a clearly-labeled IN-PROCESS
SIMULATION. "write-sets", "certification", and "quorum" are Python objects;
MariaDB/Galera is not running. We reproduce the mechanism and its failure modes.

-----------------------------------------------------------------------------
STEP 0 — ONE NODE.  MariaDB on InnoDB.
-----------------------------------------------------------------------------
A single mariadbd with the InnoDB storage engine: redo/undo logs for crash
recovery and MVCC, and a BINLOG (binary log) that records committed changes for
replication. Scale vertically first (buffer pool = InnoDB's shared_buffers),
exactly like Postgres.

-----------------------------------------------------------------------------
STEP 1 — ASYNC PRIMARY/REPLICA (the classic MySQL topology)
-----------------------------------------------------------------------------
The primary writes the BINLOG; replicas connect, pull binlog events, and apply
them. Positions are tracked by GTID (global transaction id) so a replica can be
repointed at a new primary without hand-counting log offsets.

      writes                                   reads
        |                                       ^        ^
        v      binlog events (GTIDs)            |        |
   +----------+ ----------------------> +----------+  +----------+
   | PRIMARY  |                         | REPLICA  |  | REPLICA  |
   +----------+                         +----------+  +----------+

This is Day 19 / Day 22b again: async = fast but replicas lag and failover can
lose the un-shipped binlog tail; a SEMI-SYNC plugin makes the primary wait for
one replica to ACK receipt. Failover still needs external orchestration
(MHA/Orchestrator) and still risks split-brain — same problem as Postgres.

-----------------------------------------------------------------------------
STEP 2 — GALERA: synchronous, multi-primary, certification-based replication
-----------------------------------------------------------------------------
Galera turns N nodes into one logical database where EVERY node accepts writes.
It is "virtually synchronous": a transaction is not truly applied everywhere
before commit, but its effects are REPLICATED and a cluster-wide COMMIT/ABORT
decision is made before the client is told "committed" — so no committed
transaction is ever lost and every node makes the SAME decision.

   client --write--> [ NODE A ] --write-set (rows+keys, seqno)--> broadcast
                         |                                          |
                     certify locally                      [ NODE B ] [ NODE C ]
                         |                                 certify     certify
                    commit or ABORT  <---- same verdict on every node ---->

HOW CERTIFICATION WORKS (the heart of it):
  - On commit, a node bundles the transaction's changes into a WRITE-SET (the
    modified rows + their primary keys) and broadcasts it with a global SEQNO.
  - Every node CERTIFIES each write-set deterministically: does it conflict (same
    key) with another transaction that committed concurrently (between this txn's
    snapshot and its seqno)? Lower seqno wins; the loser is ABORTED.
  - Because the input (ordered write-sets) is identical on every node, every node
    reaches the IDENTICAL verdict with no further coordination. That is why it
    scales better than a chatty lock-based protocol.
  - A losing transaction returns a DEADLOCK error to the client, who RETRIES.
    So Galera pushes conflict handling to the app — optimistic, like Day 16b's
    optimistic concurrency, but cluster-wide.

-----------------------------------------------------------------------------
STEP 3 — QUORUM & SPLIT-BRAIN.  Why you need an odd number of nodes.
-----------------------------------------------------------------------------
On a network partition, only a component holding a QUORUM (> half the votes)
stays "Primary Component" and keeps serving; a minority goes non-primary and
REFUSES writes rather than diverge. So a 2-node cluster split 1|1 has NO majority
and both halves stop — useless for HA. You run 3 nodes (or 2 nodes + `garbd`, an
arbitrator that votes but stores no data) so a split always has a majority side.

-----------------------------------------------------------------------------
STEP 4 — THE COSTS (say these or you sound like a brochure)
-----------------------------------------------------------------------------
- HOT ROWS: writing the SAME rows on multiple nodes maximizes certification
  conflicts -> rollbacks -> retries. Fix: route writes for a hot entity to ONE
  node. Multi-primary is for spreading UNRELATED writes, not contended ones.
- SLOWEST NODE SETS THE PACE: FLOW CONTROL pauses the whole cluster when any
  node's apply (receive) queue grows, so one slow node throttles everyone.
- BIG/LONG TRANSACTIONS replicate as one large write-set and hurt; keep them small.
- STALE READS ON A PEER: writesets are DELIVERED in total order synchronously but
  APPLIED asynchronously. Commit on node A, read immediately from node B, and you
  may not see your own write. `wsrep_sync_wait=1` makes B drain its apply queue
  before serving the read — read-your-writes, paid for in latency.
- Contrast with Day 22b: Galera = no failover, virtually synchronous, any-node
  writes, but hot-key rollbacks + slowest-node pacing. Postgres = single primary
  + Patroni failover, but a clean uncontended write path. Pick by write pattern,
  not hype.

-----------------------------------------------------------------------------
STEP 5 — HOW A NODE REJOINS: GCACHE, IST vs SST
-----------------------------------------------------------------------------
A node that was down missed some writesets. On rejoin, Galera picks one of two
paths — and which one it picks is an operational cliff, not a detail.

  GCACHE   Each node keeps recent writesets in a fixed-size ring buffer (a
           memory-mapped file, `gcache.size`, default 128M).
  IST      Incremental State Transfer. The joiner's last seqno is still in a
           donor's GCache -> stream just the missing writesets. Seconds.
  SST      State Snapshot Transfer. The joiner is new, or its seqno has aged out
           of every GCache -> copy the ENTIRE database from a donor
           (mariabackup/rsync/mysqldump). Minutes to hours, and the donor is
           degraded while it serves the transfer.

The rule: size `gcache.size` >= write throughput x your worst expected node
downtime (a reboot, a deploy, a long GC). Undersize it and a two-minute restart
turns into an hour-long SST that also slows the donor. This is exactly the
Redis replication-backlog trade in Day 24b — partial sync vs full RDB resync —
and the Aerospike XDR retry queue in Day 25b. Same idea, three systems.

-----------------------------------------------------------------------------
STEP 6 — SCHEMA CHANGES: TOI vs RSU  (`wsrep_OSU_method`)
-----------------------------------------------------------------------------
DDL cannot be certified like a row write, so Galera gives you two Online Schema
Upgrade methods — and neither is free:

  TOI  Total Order Isolation (default). The DDL is injected into the SAME total
       order as every writeset and runs on ALL nodes at the same position.
       Consistent and simple — but it holds a cluster-wide lock for the whole
       ALTER. A 40-minute ALTER TABLE freezes writes cluster-wide for 40 minutes.
  RSU  Rolling Schema Upgrade. You desync one node from the cluster, run the DDL
       locally, resync it, then repeat node by node. The cluster stays writable
       — but the schema is temporarily DIFFERENT across nodes, so the change must
       be backward compatible (add a nullable column, never drop/rename one).

TOI for fast, safe DDL. RSU for long ALTERs on a live cluster. Note TOI is *not*
the same thing as the total order broadcast used for writesets — it is the name
of the DDL execution mode that reuses it.

-----------------------------------------------------------------------------
STEP 7 — WHAT TO MONITOR (the `wsrep_*` counters that page you)
-----------------------------------------------------------------------------
- wsrep_local_recv_queue_avg   apply queue on this node. Rising = this node is
                               the slow one and is about to throttle the cluster.
- wsrep_flow_control_paused    fraction of time replication was paused by flow
                               control. Must be ~0. This is THE Galera SLI.
- wsrep_flow_control_sent      how often WE asked the cluster to slow down.
                               Non-zero on one node names the culprit.
- wsrep_local_send_queue_avg   outbound backlog: network or slow peers.
- wsrep_local_cert_failures    certification conflicts = hot rows being written
  + wsrep_local_bf_aborts      on multiple nodes. Route those writes to one node.
- wsrep_cert_deps_distance     how much apply parallelism is available. Low =
                               applier threads underutilized (`wsrep_slave_threads`).
- wsrep_cluster_size /         membership and quorum. `_status` must be Primary;
  wsrep_cluster_status         Non-Primary means this partition lost quorum.
- wsrep_ready                  ON, or the node refuses queries.
Plus the ordinary MySQL set: Threads_running, Slow_queries, Aborted_connects,
InnoDB row lock waits, and disk headroom for the binlogs and GCache.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# --- STEP 2: certification-based replication ---------------------------------

@dataclass
class WriteSet:
    """One transaction's replicated payload: which keys it modified, plus the
    snapshot it read from and the global seqno it was assigned."""
    node: str
    keys: frozenset[str]
    snapshot_seqno: int        # last seqno this txn had seen when it started
    seqno: int = 0             # assigned when it enters the global order


class GaleraCluster:
    """Deterministic model of Galera certification-based replication.

    Transactions are submitted with the keys they touch and the snapshot they
    began from. The cluster assigns a global seqno (total order) and certifies:
    a write-set is ABORTED if any already-certified transaction with a HIGHER
    snapshot (i.e. committed after this txn began) touched an overlapping key.
    Every node would run this identical check and reach the identical verdict.
    """

    def __init__(self, nodes: list[str]) -> None:
        self.nodes = list(nodes)
        self._global_seqno = 0
        # Committed history: seqno -> set of keys (the certification index).
        self._committed: dict[int, frozenset[str]] = {}

    def submit(self, ws: WriteSet) -> bool:
        """Certify one transaction. Return True if it COMMITS, False if ABORTED."""
        self._global_seqno += 1
        ws.seqno = self._global_seqno
        # Conflict iff a transaction committed AFTER our snapshot touched our keys.
        for committed_seqno, keys in self._committed.items():
            if committed_seqno > ws.snapshot_seqno and keys & ws.keys:
                return False                      # someone else won -> abort+retry
        self._committed[ws.seqno] = ws.keys
        return True

    @property
    def seqno(self) -> int:
        return self._global_seqno


# --- STEP 3: quorum / primary-component membership ---------------------------

def has_quorum(partition_votes: int, total_votes: int) -> bool:
    """A component stays PRIMARY (serves writes) only with a strict majority."""
    return partition_votes * 2 > total_votes


# --- STEP 4: flow control (the cluster runs at the slowest node's pace) -------

@dataclass
class FlowControl:
    """Cluster pauses replication when any node's receive queue exceeds a limit."""
    limit: int
    queues: dict[str, int] = field(default_factory=dict)

    def enqueue(self, node: str, n: int = 1) -> None:
        self.queues[node] = self.queues.get(node, 0) + n

    def paused(self) -> bool:
        """True if ANY node is over the limit -> whole cluster throttles."""
        return any(depth > self.limit for depth in self.queues.values())


# --- Demos ------------------------------------------------------------------

def demo_certification_conflict() -> None:
    print("Demo 1: two nodes write the SAME row concurrently -> one is rolled back")
    cluster = GaleraCluster(["A", "B", "C"])
    # Both transactions START from the same snapshot (seqno 0) and touch key 'x'.
    txA = WriteSet(node="A", keys=frozenset({"acct:1"}), snapshot_seqno=0)
    txB = WriteSet(node="B", keys=frozenset({"acct:1"}), snapshot_seqno=0)
    okA = cluster.submit(txA)                     # enters order first -> commits
    okB = cluster.submit(txB)                     # conflicts with A -> aborts
    print(f"  A (seqno {txA.seqno}) -> {'COMMIT' if okA else 'ABORT'}; "
          f"B (seqno {txB.seqno}) -> {'COMMIT' if okB else 'ABORT'} (retry as deadlock)")
    assert okA is True and okB is False


def demo_no_conflict_scales() -> None:
    print("Demo 2: writes to DIFFERENT rows all commit (multi-primary scale-out)")
    cluster = GaleraCluster(["A", "B", "C"])
    results = []
    for i in range(6):                            # unrelated keys, spread over nodes
        node = ["A", "B", "C"][i % 3]
        ws = WriteSet(node=node, keys=frozenset({f"acct:{i}"}), snapshot_seqno=0)
        results.append(cluster.submit(ws))
    print(f"  6 unrelated writes across A/B/C -> commits: {sum(results)}/6")
    assert all(results)                            # no shared keys -> no conflicts

    # A later txn that read the up-to-date snapshot does NOT falsely conflict.
    fresh = WriteSet(node="A", keys=frozenset({"acct:0"}), snapshot_seqno=cluster.seqno)
    assert cluster.submit(fresh) is True
    print("  a txn reading the current snapshot re-writes acct:0 cleanly")


def demo_quorum_split_brain() -> None:
    print("Demo 3: quorum stops split-brain (and why 2 nodes is not enough)")
    # 3-node cluster splits 2 | 1: the majority keeps serving, the minority stops.
    assert has_quorum(2, 3) is True and has_quorum(1, 3) is False
    print("  3-node split 2|1 -> majority(2) serves, minority(1) goes read-only")
    # 2-node cluster splits 1 | 1: NO majority anywhere -> both halves freeze.
    assert has_quorum(1, 2) is False
    print("  2-node split 1|1 -> neither side has a majority -> run 3 nodes or garbd")


def demo_flow_control() -> None:
    print("Demo 4: flow control — one slow node throttles the whole cluster")
    fc = FlowControl(limit=100)
    fc.enqueue("A", 10)
    fc.enqueue("B", 10)
    assert fc.paused() is False                    # everyone keeping up
    fc.enqueue("C", 250)                           # node C's apply queue backs up
    assert fc.paused() is True
    print("  C's receive queue exceeds the limit -> cluster pauses (slowest-node pace)")


def main() -> None:
    demo_certification_conflict()
    print()
    demo_no_conflict_scales()
    print()
    demo_quorum_split_brain()
    print()
    demo_flow_control()
    print("\nAll MariaDB/Galera demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - MariaDB (MySQL family, InnoDB engine) scales two ways. ASYNC primary/replica
#   via the BINLOG + GTID is Day 19/22b all over again: fast, lagging replicas,
#   split-brain-prone failover needing external orchestration (semi-sync bounds loss).
# - GALERA is the differentiator: VIRTUALLY SYNCHRONOUS, MULTI-PRIMARY,
#   certification-based. Every node takes writes; on commit a WRITE-SET
#   (rows+keys) is broadcast with a global seqno and every node CERTIFIES it
#   identically. No committed txn is lost and there is NO failover step — any
#   surviving node already serves writes. But writesets are DELIVERED
#   synchronously and APPLIED asynchronously, so a read on another node right
#   after your commit can still be stale; set `wsrep_sync_wait` to force that
#   node to drain its apply queue first (read-your-writes, at a latency cost).
# - Certification = optimistic concurrency cluster-wide (cf. Day 16b): concurrent
#   writes to the SAME key -> lower seqno commits, the other ABORTS with a deadlock
#   error and the app RETRIES. Unrelated writes never conflict, so they scale out.
# - QUORUM prevents split-brain: only a strict-majority component serves; a
#   minority goes read-only. A 2-node cluster split 1|1 has no majority and both
#   halves stop -> run 3 nodes (or 2 + garbd arbitrator).
# - Costs to name: HOT ROWS across nodes -> certification rollbacks (route a hot
#   entity to one node); FLOW CONTROL makes the cluster run at the slowest node's
#   pace; big transactions replicate as one large write-set and hurt.
# - Choose by write pattern: Galera for spread-out, low-contention writes with
#   zero-failover HA; Postgres+Patroni (Day 22b) for a clean single-primary write
#   path where you accept an orchestrated failover. Not hype — the write shape decides.
# - Cross-links: Day 19 (async lag/loss), Day 16b (optimistic concurrency), Day 21
#   (CAP — Galera favors consistency, refusing writes without quorum), Day 22b
#   (Postgres single-primary contrast), infra/phase3_coordination (quorum/consensus).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Galera Cluster docs — "Certification-Based Replication" — exactly how the
#   write-set certification test decides commit vs abort deterministically —
#   https://galeracluster.com/library/documentation/certification-based-replication.html
# - Galera Cluster docs — "Technical Description" — write-sets, group
#   communication, flow control, and quorum in one place —
#   https://galeracluster.com/library/documentation/technical-description.html
# - Percona — "Multi-node writing conflict metrics in PXC/Galera" — hot-row
#   certification conflicts and rollbacks as they show up in production —
#   https://www.percona.com/blog/understanding-multi-node-writing-conflict-metrics-in-percona-xtradb-cluster-and-galera/
# - MariaDB Knowledge Base — "Galera Cluster" — the MariaDB-specific setup and
#   operations guide — https://mariadb.com/kb/en/galera-cluster/
# =============================================================================
