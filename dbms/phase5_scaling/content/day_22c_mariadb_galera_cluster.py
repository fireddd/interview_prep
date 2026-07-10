"""
=============================================================================
Day 22c — Scaling ONE engine: MariaDB from a single node to a Galera cluster
     (certification is a computation, not a vote; virtually synchronous)
=============================================================================

Probed at: PayPal, Shopify, Booking.com, Percona customers, and the huge share
of fintechs and shops running the MySQL/MariaDB family — plus anyone who asks
"how is multi-primary different from Postgres, and from 2PC?"

Day 22b scaled Postgres: SINGLE primary + streaming replicas + orchestrated
failover. MariaDB can be run the same async way — but it also ships a genuinely
different clustering model, GALERA, that is VIRTUALLY SYNCHRONOUS and
MULTI-PRIMARY: every node accepts writes and there is no failover step at all.

The one thing a candidate who has actually run Galera says: certification is a
DETERMINISTIC LOCAL COMPUTATION over an identically-ordered stream of writesets,
NOT a voting round. Every node independently reaches the same commit/abort
verdict with zero extra coordination — that is the crisp difference from
two-phase commit (Day 18b), which pays a network round of votes. And "virtually
synchronous" is structural, not a footnote: writesets are DELIVERED
synchronously (before commit returns) but APPLIED asynchronously on the peers, so
a read on another node right after your commit can be stale. Missing either point
is the classic Galera interview tell.

This is a clearly-labeled IN-PROCESS SIMULATION. There is no group-communication
layer, no network, no InnoDB. "write-sets", "certification", "quorum", and "flow
control" are plain Python objects; MariaDB/Galera is not running. We reproduce
the mechanism and its failure modes — the part being examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE BASELINE — ONE NODE, then ASYNC PRIMARY/REPLICA. A single mariadbd on the
   InnoDB engine has redo/undo logs (crash recovery + MVCC) and a BINLOG (binary
   log) of committed changes for replication. The classic MySQL topology: the
   primary writes the binlog; replicas pull binlog events and apply them,
   tracking position by GTID. This is Day 19 / Day 22b again — async is fast but
   replicas lag, failover can lose the un-shipped binlog tail, a SEMI-SYNC plugin
   makes the primary wait for one replica's ACK, and failover still needs
   external orchestration (MHA/Orchestrator) and still risks split-brain.

b) GALERA — synchronous, multi-primary, CERTIFICATION-BASED replication. Galera
   turns N nodes into one logical database where EVERY node accepts writes.

     client --write--> [ NODE A ] --writeset (GTID, key image, rows)--> TOTAL
                          |                        ORDER BROADCAST         |
                     certify locally                        [ NODE B ] [ NODE C ]
                          |                                  certify     certify
                     commit or ABORT  <--- SAME verdict on every node, no vote --->

   On commit, a node bundles the transaction into a WRITESET and hands it to the
   group communication layer, which assigns a global position and broadcasts it
   in TOTAL ORDER (every node sees writesets in the identical sequence). A
   writeset carries three things:
     - the GTID `<cluster_uuid>:<seqno>` — a CLUSTER-WIDE, totally-ordered
       position. This is NOT MySQL async replication's `<server_uuid>:<n>` GTID,
       which is per-origin-server; the Galera seqno is one global sequence for
       the whole cluster.
     - a KEY IMAGE: hashes of the rows the transaction touched, used for conflict
       detection (not the full rows — just enough to detect key overlap).
     - the ROW CHANGES themselves, to actually apply on the other nodes.

c) CERTIFICATION IS A COMPUTATION, NOT A VOTE. Given the totally-ordered writeset
   stream, EACH node runs the identical deterministic test locally: does this
   writeset's key image overlap a transaction that committed AFTER this one's
   snapshot but with a lower position? If so, the LATER one loses and is ABORTED;
   the earlier one commits. Because the input (the ordered stream) is byte-for-
   byte identical on every node, every node reaches the IDENTICAL verdict with NO
   further messages. Contrast Day 18b's two-phase commit, which broadcasts a
   PREPARE, collects a round of VOTES, then broadcasts the decision — a network
   round trip and a coordinator that can block. Galera has neither: total order
   broadcast + a local function. A losing transaction returns a DEADLOCK error;
   the app RETRIES. This is optimistic concurrency (Day 16b), cluster-wide.

d) "VIRTUALLY SYNCHRONOUS" — DELIVERED sync, APPLIED async. The writeset is
   delivered to every node (and certified) BEFORE commit returns to the client,
   so no committed transaction is lost and every node agrees. But applying the
   row changes happens on the peers' own applier threads AFTERWARD. Consequence:
   commit on node A, immediately read the same row from node B, and B may not have
   applied it yet — a STALE read of your own write. `wsrep_sync_wait` (a bitmask;
   `=1` covers reads) makes B drain its apply queue up to the cluster's current
   position before serving the read — read-your-writes, paid for in latency. This
   is the same delivered-vs-applied gap as Postgres `remote_apply` in Day 22b.

e) QUORUM & SPLIT-BRAIN. On a partition, only a component holding a QUORUM
   (> half the votes) stays the PRIMARY COMPONENT and keeps serving; a minority
   goes `wsrep_cluster_status = Non-Primary` and REFUSES both reads and writes
   rather than diverge (to the application this looks like the database rejecting
   queries — fail fast, not silently split). A 2-node cluster split 1|1 has NO
   majority and BOTH halves stop — useless for HA. You run 3 nodes, or 2 nodes +
   `garbd` (the Galera arbitrator: it votes for quorum but stores no data), so a
   split always has a majority side. `pc.weight` lets you weight votes (e.g. give
   a primary-DC node more weight) so a chosen side wins a symmetric split.

f) HOW A NODE REJOINS — GCACHE, IST vs SST. A node that was down missed writesets.
     GCACHE  Each node keeps recent writesets in a fixed-size ring buffer (a
             memory-mapped file, `gcache.size`, default 128M).
     IST     Incremental State Transfer: the joiner's last seqno is still in a
             donor's GCache, so stream just the missing writesets. Seconds.
     SST     State Snapshot Transfer: the joiner is new, or its seqno aged out of
             every GCache, so copy the ENTIRE database from a donor
             (mariabackup/rsync). Minutes to hours, and the donor is degraded
             while it serves the transfer.
   Size `gcache.size` >= write throughput x worst expected node downtime (reboot,
   deploy, long GC). Undersize it and a two-minute restart becomes an hour-long
   SST that also slows the donor. Same trade as Redis's replication backlog
   (partial vs full resync, Day 24b) and Aerospike's XDR retry queue (Day 25b).

g) SCHEMA CHANGES — TOI vs RSU (`wsrep_OSU_method`). DDL can't be certified like a
   row write, so Galera offers two Online Schema Upgrade methods:
     TOI  Total Order Isolation (default): the DDL is injected into the SAME total
          order as writesets and runs on ALL nodes at that position — consistent
          and simple, but it holds a cluster-wide lock for the WHOLE ALTER. A
          40-minute ALTER freezes writes cluster-wide for 40 minutes.
     RSU  Rolling Schema Upgrade: desync one node, run the DDL locally, resync,
          repeat node by node. The cluster stays writable — but the schema is
          temporarily DIFFERENT across nodes, so the change must be BACKWARD
          COMPATIBLE (add a nullable column; never drop/rename one mid-roll).
   (TOI the DDL mode is not the same thing as the total-order broadcast used for
   writesets — it just reuses that ordering.)

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- MySQL/MariaDB shops that want synchronous, no-data-loss HA WITHOUT building a
  Patroni-style failover orchestrator: any surviving node already serves writes.
- Workloads whose writes SPREAD across many unrelated rows/entities (per-user,
  per-tenant) so certification conflicts are rare — that is Galera's sweet spot.
- Read scaling where you can tolerate slightly stale peer reads (or pay
  `wsrep_sync_wait` on the few queries that need read-your-writes).
- Multi-AZ within a region (low-latency LAN links) where the total-order round
  trip per commit is cheap.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- WRITE-HEAVY, CONTENDED workloads (the same hot rows written on many nodes):
  certification conflicts explode into rollbacks. Route the hot entity to ONE
  node (single-writer behind a VIP — cross-ref Day 22d) or pick a different store.
- VERY LARGE transactions: a writeset is one unit bounded by `wsrep_max_ws_size`;
  a giant transaction replicates as one big blob and stalls appliers. Keep
  transactions small.
- WAN / cross-region links: total order broadcast costs a round trip PER COMMIT,
  so commit latency tracks the slowest inter-node RTT. Prefer async replication
  across regions and Galera within a region.
- Anything needing MyISAM or another non-transactional engine — Galera requires
  InnoDB (it certifies and rolls back, which MyISAM cannot do).
- Workloads that need read-your-writes on ANY node for EVERY query without paying
  `wsrep_sync_wait`'s latency — the delivered-vs-applied gap is inherent.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR (the `wsrep_*` counters that page you)
-----------------------------------------------------------------------------
- wsrep_flow_control_paused — fraction of time replication was paused by flow
  control. Must be ~0. THIS IS THE 3AM PAGE and the single Galera SLI: non-zero
  means the cluster is running at the slowest node's pace.
- wsrep_local_recv_queue_avg — the apply queue on THIS node. Rising is the
  LEADING indicator that this node is the slow one about to throttle everyone
  (it fires before flow_control_paused climbs).
- wsrep_flow_control_sent — how often WE asked the cluster to slow down; non-zero
  on one node names the culprit.
- wsrep_local_send_queue_avg — outbound backlog: a slow network or slow peers.
- wsrep_local_cert_failures + wsrep_local_bf_aborts — certification conflicts and
  brute-force aborts. Climbing = HOT ROWS being written on multiple nodes; route
  those writes to one node.
- wsrep_cert_deps_distance — available apply parallelism. Low = applier threads
  underutilized (tune `wsrep_slave_threads`).
- wsrep_cluster_size / wsrep_cluster_status — membership and quorum. `_status`
  must be Primary; Non-Primary means this partition lost quorum and is refusing
  queries.
- wsrep_ready — must be ON, or the node refuses queries entirely.
Plus the ordinary MySQL set: Threads_running, Slow_queries, Aborted_connects,
InnoDB row-lock waits, and disk headroom for the binlogs and GCache.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "How is Galera certification different from two-phase commit?"
   2PC (Day 18b) broadcasts PREPARE, collects a ROUND OF VOTES, then broadcasts
   the decision — a network round trip and a coordinator that blocks if it dies
   mid-protocol. Galera has NO voting round: the group communication layer
   delivers writesets in TOTAL ORDER, and each node runs the IDENTICAL
   deterministic certification function locally, reaching the same verdict with
   zero extra messages. It's a computation over an agreed sequence, not a vote.

Q: "Is Galera synchronous?"
   VIRTUALLY synchronous. Writesets are DELIVERED (and certified) synchronously
   before commit returns, so nothing committed is lost and every node agrees —
   but they are APPLIED asynchronously on the peers. (COMMON MISCONCEPTION:
   "every node has applied the change when my commit returns." It has been
   DELIVERED everywhere, not APPLIED — a peer read right after your commit can be
   stale until you pay `wsrep_sync_wait`.)

Q: "You have a 500M-row ALTER TABLE to run on a live cluster. TOI or RSU?"
   TOI (the default) runs it in total order on all nodes but holds a
   cluster-wide lock for the entire ALTER — 500M rows means writes are frozen
   cluster-wide for however long that takes, unacceptable on a live system. RSU
   rolls it node-by-node with the cluster staying writable, but the schema is
   temporarily different across nodes, so the change MUST be backward compatible
   (add a nullable column — never drop/rename mid-roll). For a big live ALTER:
   RSU, or an external online-DDL tool (gh-ost/pt-online-schema-change).

Q: "Galera is multi-primary. Why do most shops run it single-writer behind a
    VIP?"
   Because writing the same hot rows on multiple nodes maximizes certification
   conflicts — the later transaction loses and gets a deadlock error to retry
   (`wsrep_local_cert_failures` / `wsrep_local_bf_aborts` climb). Pinning all
   writes for a contended entity to ONE node makes conflicts impossible while
   keeping the other nodes as synchronous hot standbys. Multi-primary is for
   spreading UNRELATED writes, not for contending on the same rows.

Q: "One node's disk is degraded but it's still up. What happens to the cluster?"
   FLOW CONTROL happens: when that node's apply queue grows, it signals the
   cluster to PAUSE replication so it can catch up — so the slowest node PACES
   every writer. `wsrep_flow_control_paused` goes non-zero and throughput
   collapses cluster-wide. The fix is to evict the sick node, not to wait.

Q: "Why exactly is a 2-node Galera cluster a bad idea?"
   On a 1|1 partition neither half has a strict majority, so BOTH go Non-Primary
   and refuse queries — zero availability from a single link failure. Run 3 nodes
   (or 2 + garbd arbitrator, or weight one side with `pc.weight`) so a split
   always leaves a serving majority.

Q: "When would you NOT choose Galera?"
   Write-heavy contended workloads (hot-row cert conflicts), very large
   transactions (`wsrep_max_ws_size`), cross-region WAN links (a round trip per
   commit), MyISAM needs, and per-query read-your-writes on any node without
   paying `wsrep_sync_wait`. For those, single-primary Postgres+Patroni (Day 22b)
   or a purpose-built distributed store fits better.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models the DECISION LOGIC, not the transport: `GaleraCluster.submit`
assigns a global seqno and runs the deterministic certification test against a
committed-key history; `has_quorum` is the strict-majority rule; `FlowControl`
flags when any node's receive queue exceeds a limit. Writesets carry frozensets
of keys, not real key-image hashes or row images. It deliberately omits: the
group communication layer and total-order transport, applier-thread parallelism
and the delivered-vs-applied timing, GCache/IST/SST state transfer, real GTIDs,
and the TOI/RSU DDL machinery. The certification VERDICT — the examined part — is
reproduced exactly, and two independent cluster objects fed the same ordered
stream reach identical verdicts (see `demo_certification_is_deterministic...`).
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


def demo_certification_is_deterministic_not_a_vote() -> None:
    print("Demo 5: certification is a deterministic LOCAL computation, not a vote")

    # The SAME totally-ordered writeset stream, delivered independently to two
    # nodes that NEVER communicate with each other. (Fresh WriteSet objects per
    # node, because submit() stamps a seqno on them.)
    def ordered_stream() -> list[WriteSet]:
        return [
            WriteSet("A", frozenset({"acct:1"}), snapshot_seqno=0),
            WriteSet("B", frozenset({"acct:1"}), snapshot_seqno=0),  # conflicts w/ #1
            WriteSet("C", frozenset({"acct:2"}), snapshot_seqno=0),  # disjoint -> ok
            WriteSet("A", frozenset({"acct:1"}), snapshot_seqno=3),  # fresh snapshot
        ]

    node1 = GaleraCluster(["A", "B", "C"])
    node2 = GaleraCluster(["A", "B", "C"])
    verdicts1 = [node1.submit(ws) for ws in ordered_stream()]
    verdicts2 = [node2.submit(ws) for ws in ordered_stream()]

    # Identical verdicts, reached with ZERO messages between the two nodes —
    # that is the difference from 2PC's voting round (Day 18b).
    assert verdicts1 == verdicts2
    assert verdicts1 == [True, False, True, True]
    print(f"  two independent nodes, same ordered stream -> identical verdicts "
          f"{verdicts1} with no coordination (unlike 2PC's PREPARE/vote round)")


def demo_how_real_galera_differs() -> None:
    """One honest print about the gap between this model and real Galera."""
    print(
        "[note] How the real system differs: a real writeset carries the GTID "
        "<cluster_uuid>:<seqno> (cluster-wide, totally ordered by the group "
        "communication layer -- NOT MySQL async replication's per-server "
        "<server_uuid>:<n>), plus a KEY IMAGE (row hashes) and the row changes, "
        "not the plain Python frozensets modeled here. Writesets are DELIVERED "
        "synchronously but APPLIED by background applier threads asynchronously, "
        "so a peer read can be stale until wsrep_sync_wait drains its apply "
        "queue; certification runs against the finite GCache window; and DDL "
        "takes the TOI/RSU path instead of certification. Flow control, SST/IST "
        "donor selection, pc.weight quorum weighting, and the real "
        "deadlock-on-abort retry loop are all live moving parts this "
        "deterministic model omits."
    )


def main() -> None:
    demo_certification_conflict()
    print()
    demo_no_conflict_scales()
    print()
    demo_quorum_split_brain()
    print()
    demo_flow_control()
    print()
    demo_certification_is_deterministic_not_a_vote()
    print()
    demo_how_real_galera_differs()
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
# - Certification is a DETERMINISTIC LOCAL COMPUTATION, not a vote: the group
#   communication layer delivers writesets in TOTAL ORDER and every node runs the
#   identical check to reach the same verdict with NO extra messages. That is the
#   crisp difference from 2PC (Day 18b), which pays a PREPARE/vote round trip and
#   can block on a dead coordinator. A writeset carries the cluster-wide GTID
#   <cluster_uuid>:<seqno>, a key image, and the row changes.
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
