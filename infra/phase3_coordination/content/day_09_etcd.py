"""
=============================================================================
Day 09 — etcd (Raft Consensus, MVCC KV, Leases)
=============================================================================

Probed at: Google, CoreOS/Red Hat, Amazon (EKS), HashiCorp-style infra roles,
Databricks, DE Shaw.

etcd is a strongly-consistent, distributed key-value store built on the RAFT
consensus algorithm. It is the brain of Kubernetes: every object (Pods,
Deployments, Secrets, ConfigMaps, the entire cluster state) is stored in etcd,
and the API server is essentially a typed, validating front end over an etcd
watch + KV. It also powers CoreDNS, and is the reference "how do I store cluster
state consistently" answer.

Python cannot run a real etcd cluster, so below is an IN-PROCESS SIMULATION of
(1) a small Raft-ish leader election + log replication that commits on a MAJORITY,
(2) the MVCC/revision KV model, and (3) lease TTL expiry. It is a MODEL — real
etcd fsyncs the Raft WAL to disk on a quorum before acking.

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
RAFT consensus (the core):
  - A cluster is an odd number of members (3 or 5). Each is a FOLLOWER,
    CANDIDATE, or LEADER. Exactly one leader per TERM (a monotonic election epoch).
  - LEADER ELECTION: a follower that hears no heartbeat within its randomized
    election timeout becomes a CANDIDATE, bumps the term, votes for itself, and
    requests votes. A node grants at most one vote per term. Win a MAJORITY =>
    become leader and start sending heartbeats (empty AppendEntries).
  - LOG REPLICATION: all writes go to the LEADER. It appends the command to its
    log and replicates via AppendEntries. Once a MAJORITY has the entry in their
    logs, the leader marks it COMMITTED, APPLIES it to the state machine (the KV
    store), and tells followers the new commit index. Followers apply in order.
  - SAFETY: an entry is committed only when a majority stores it, so any future
    leader (which needs a majority of votes) is guaranteed to have it. A minority
    partition can neither elect a leader nor commit — no split brain.

      write --> [Leader term=T] --append--> local log[idx]
                      |  AppendEntries(idx) -> Followers
                      |<---- ACK from majority ----+
                      +--commit idx--> APPLY to KV, advance commitIndex

MVCC / revisions:
  - etcd keeps a global, monotonically increasing REVISION. Every write (put or
    delete) bumps the revision by 1. A key stores its create_revision,
    mod_revision, and version (# of writes to that key).
  - You can read a key AT a past revision, and WATCH from a revision forward to
    get every change since — this is how the K8s API server does reliable,
    resumable watches (the resourceVersion you see in kubectl).
  - Old revisions are periodically COMPACTED to bound history size.

Leases & TTL keepalive:
  - A LEASE is a TTL-bearing object. Keys attached to a lease are auto-deleted
    when the lease expires. Clients send periodic KeepAlive to refresh the TTL.
  - This is the etcd equivalent of ZooKeeper's ephemeral nodes and is how
    service registration / leader locks (etcd's Lock/Election API) express
    liveness: hold a lease, keep it alive; die and your keys vanish.

Watches:
  - Clients watch a key or prefix from a revision; etcd streams every subsequent
    event (PUT/DELETE) with its revision. Unlike ZooKeeper's one-shot watches,
    etcd watches are STREAMING and resumable from a revision — no missed events.

Why Kubernetes stores all state here:
  - K8s needs ONE consistent source of truth for desired vs actual state, with
    watches so every controller reacts to changes, and atomic compare-and-swap
    (guaranteed_update / optimistic concurrency on resourceVersion). etcd gives
    exactly that: linearizable reads/writes, MVCC watches, and leases.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- CLUSTER / CONTROL-PLANE STATE that must be strongly consistent and watched:
  Kubernetes, service registries, feature-flag/config stores where correctness
  beats throughput.
- LEADER ELECTION & DISTRIBUTED LOCKS via lease + txn (etcd ships Election and
  Lock APIs — cleaner than rolling your own on ZooKeeper for new systems).
- SMALL, CRITICAL METADATA read consistently across a fleet: cluster membership,
  shard assignments, distributed coordination flags.
- When you want a MODERN gRPC API, MVCC watches, and leases — especially in a
  Kubernetes/cloud-native stack where etcd is already present.

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As a GENERAL DATABASE or for large values / high write throughput. etcd has a
  default DB SIZE QUOTA (~2 GiB, sometimes raised to 8) and every write is a Raft
  round-trip + fsync. Blowing the quota puts the cluster into a read-only
  maintenance mode. Use Postgres/Cassandra for real data.
- For BULK or high-churn data (metrics, events, logs, per-request state). The
  Raft log and MVCC history balloon; you'll fight compaction and defrag. Use a
  TSDB (Prometheus) or a log (Kafka).
- For SERVICE DISCOVERY with rich health checks + DNS + multi-datacenter: CONSUL
  (Day 10) is purpose-built for that; etcd gives you the KV but not the health-
  check/mesh machinery.
- For very large clusters or wide-area replication: Raft wants low-latency links
  between members (all writes cross a quorum). Stretching a single etcd cluster
  across regions kills write latency — keep it in one AZ-cluster / low-RTT zone.
- If you already run ZooKeeper for a Kafka/HBase estate and just need one more
  primitive, adding etcd is a second thing to operate. Pick per ecosystem.

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
- HAS-LEADER (etcd_server_has_leader) and LEADER CHANGES
  (etcd_server_leader_changes_seen_total): no leader => NO writes commit => the
  whole K8s control plane stalls. Frequent leader changes = instability (slow
  disk, network flaps, overload). This is the 3am page.
- fsync / WAL LATENCY (etcd_disk_wal_fsync_duration_seconds) and backend commit
  duration (etcd_disk_backend_commit_duration_seconds): Raft acks a write only
  after fsyncing the WAL on a quorum. Slow disks => every write slows => leader
  election flapping. etcd is BRUTALLY sensitive to disk latency; use SSDs.
- PROPOSAL COMMIT/APPLY: proposals committed vs applied vs FAILED
  (etcd_server_proposals_committed_total / _applied_total / _failed_total) and
  pending proposals. Rising failed/pending = the cluster can't make progress.
- DB SIZE (etcd_mvcc_db_total_size_in_bytes vs the quota) and defrag health.
  Approaching the quota = imminent read-only alarm; needs compaction + defrag.
- ROUND-TRIP between peers (etcd_network_peer_round_trip_time_seconds): high RTT
  between members inflates commit latency and triggers elections.
- GRPC request rate/latency and number of watchers/leases as capacity signals.

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Explain how Raft commits a write."
A: The write goes to the leader, which appends it to its log and sends
   AppendEntries to followers. Once a MAJORITY has the entry persisted, the leader
   advances its commit index, applies the entry to the state machine, and returns
   success; followers apply once they learn the commit index. Majority-commit is
   what makes it durable and what prevents split brain — a minority can't commit.

Q: "Why an ODD number of nodes?"
A: Fault tolerance is (N-1)/2. 3 tolerates 1 failure, 5 tolerates 2. A 4th node
   raises the quorum to 3 without improving tolerance over 3 — you pay latency for
   no gain. Odd sizes maximize tolerance per node.

Q: "etcd vs ZooKeeper?"
A: Same consensus family (Raft vs ZAB), same guarantees. etcd: gRPC, MVCC/revisioned
   streaming watches, leases, K8s-native, greenfield default. ZooKeeper: older, one-
   shot watches, entrenched in Kafka/HBase/Hadoop. New systems lean etcd.

Q: "What's a lease and how does it give you leader election?"
A: A lease is a TTL object; keys attached to it die when it expires unless the
   holder KeepAlives it. Leader election: candidates try to create a key under a
   lease with a txn (put-if-absent); the winner holds it while it keeps the lease
   alive, and if it dies the lease lapses, the key is deleted, and the next
   candidate wins. That's etcd's Election API in one sentence.

Q: "You put etcd in a stretched multi-region cluster and writes got slow — why?"
A: Every write must be fsynced by a majority, so commit latency ~ the RTT to the
   slowest node in the quorum. Cross-region RTT (tens of ms) makes every write
   crawl. Keep etcd low-latency (single region) and replicate app data another way.

=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a MODEL of etcd/Raft — not the real engine)
# =============================================================================
#
# We simulate a small cluster of RaftNode objects in ONE process, driven by an
# explicit scheduler (no threads, no real timers, no disk). We model the parts
# that get asked about: term-based leader election with majority votes, log
# replication that commits on a MAJORITY, an MVCC/revision KV applied from the
# committed log, and lease TTL expiry against an injected logical clock.


@dataclass
class LogEntry:
    term: int
    command: tuple                    # ("put", key, value, lease_id) or ("del", key)


class RaftNode:
    """One member of the cluster. Holds a term, a log, and (if leader) drives
    replication. State machine (the KV) is applied from committed log entries."""

    def __init__(self, node_id: str) -> None:
        self.id = node_id
        self.term = 0
        self.role = "follower"                 # follower | candidate | leader
        self.voted_for: Optional[str] = None
        self.log: list[LogEntry] = []
        self.commit_index = -1                 # highest committed log index
        self.alive = True

    def last_index(self) -> int:
        return len(self.log) - 1


class RaftCluster:
    """A model of an etcd/Raft cluster: leader election + majority-commit log
    replication feeding an MVCC KV store with leases.

    This is deterministic and single-threaded. `partition`/`heal` and node
    liveness let us demonstrate that a minority cannot commit (no split brain).
    """

    def __init__(self, node_ids: list[str]) -> None:
        if len(node_ids) < 3:
            raise ValueError("Raft needs >= 3 members for a meaningful quorum")
        self.nodes: dict[str, RaftNode] = {nid: RaftNode(nid) for nid in node_ids}
        self.leader_id: Optional[str] = None
        # applied state machine (shared committed view for the demo)
        self._kv: dict[str, dict] = {}         # key -> {value, create_rev, mod_rev, version, lease}
        self._revision = 0                     # global MVCC revision
        self._leases: dict[int, float] = {}    # lease_id -> expires_at (logical)
        self._next_lease = 1
        self._clock = 0.0                      # injected logical time

    # -- membership helpers --------------------------------------------------

    def _live(self) -> list[RaftNode]:
        return [n for n in self.nodes.values() if n.alive]

    def _majority(self) -> int:
        return len(self.nodes) // 2 + 1        # quorum of the FULL cluster

    # -- leader election (term-based, majority vote) -------------------------

    def elect_leader(self, candidate_id: str) -> bool:
        """Run one election with `candidate_id` as candidate. Returns True if it
        won a majority. Models RequestVote: each live node grants one vote per
        term to a candidate whose log is at least as up to date."""
        cand = self.nodes[candidate_id]
        if not cand.alive:
            return False
        cand.term += 1
        cand.role = "candidate"
        cand.voted_for = cand.id
        votes = 1                              # votes for itself
        for other in self._live():
            if other.id == cand.id:
                continue
            # grant vote if candidate's term is >= and candidate log is at least
            # as up-to-date (last index) — simplified Raft up-to-date check.
            if other.term <= cand.term and cand.last_index() >= other.last_index():
                other.term = cand.term
                other.voted_for = cand.id
                other.role = "follower"
                votes += 1
        if votes >= self._majority():
            cand.role = "leader"
            self.leader_id = cand.id
            # a new leader's term is now the cluster term
            for n in self._live():
                n.term = max(n.term, cand.term)
            return True
        cand.role = "follower"
        return False

    # -- log replication (commit on MAJORITY) --------------------------------

    def _replicate(self, entry: LogEntry) -> bool:
        """Leader appends `entry` and replicates. Commits + applies iff a MAJORITY
        of the FULL cluster stores it. Returns whether it committed."""
        leader = self.nodes[self.leader_id]
        leader.log.append(entry)
        idx = leader.last_index()
        stored = 1                             # leader has it
        for other in self._live():
            if other.id == leader.id:
                continue
            # follower accepts if its term is not ahead of the leader
            if other.term <= leader.term:
                other.term = leader.term
                # bring follower log up to leader's (simplified AppendEntries)
                while other.last_index() < idx - 1:
                    other.log.append(LogEntry(leader.term, ("noop",)))
                if other.last_index() < idx:
                    other.log.append(entry)
                stored += 1
        if stored >= self._majority():
            self._advance_commit(idx)
            return True
        return False                           # minority -> NOT committed

    def _advance_commit(self, up_to: int) -> None:
        leader = self.nodes[self.leader_id]
        for i in range(leader.commit_index + 1, up_to + 1):
            self._apply(leader.log[i])
            for n in self._live():
                n.commit_index = max(n.commit_index, i)

    def _apply(self, entry: LogEntry) -> None:
        """Apply a committed entry to the MVCC KV state machine."""
        kind = entry.command[0]
        if kind == "noop":
            return
        self._revision += 1
        if kind == "put":
            _, key, value, lease = entry.command
            if key in self._kv:
                rec = self._kv[key]
                rec["value"] = value
                rec["mod_rev"] = self._revision
                rec["version"] += 1
                rec["lease"] = lease
            else:
                self._kv[key] = {
                    "value": value, "create_rev": self._revision,
                    "mod_rev": self._revision, "version": 1, "lease": lease,
                }
        elif kind == "del":
            _, key = entry.command
            self._kv.pop(key, None)

    # -- client-facing KV API (linearizable via the leader) ------------------

    def put(self, key: str, value: Any, lease_id: Optional[int] = None) -> int:
        """Propose a put; returns the committed revision. Raises if no leader or
        the proposal can't reach a majority (minority partition)."""
        if self.leader_id is None:
            raise RuntimeError("no leader: cluster cannot commit writes")
        entry = LogEntry(self.nodes[self.leader_id].term,
                         ("put", key, value, lease_id))
        if not self._replicate(entry):
            raise RuntimeError("proposal failed: no majority (split brain avoided)")
        return self._revision

    def delete(self, key: str) -> int:
        if self.leader_id is None:
            raise RuntimeError("no leader")
        entry = LogEntry(self.nodes[self.leader_id].term, ("del", key))
        if not self._replicate(entry):
            raise RuntimeError("proposal failed: no majority")
        return self._revision

    def get(self, key: str) -> Optional[Any]:
        rec = self._kv.get(key)
        return None if rec is None else rec["value"]

    def revision_of(self, key: str) -> dict:
        """MVCC metadata for a key (create_rev, mod_rev, version)."""
        return dict(self._kv[key])

    def revision(self) -> int:
        return self._revision

    # -- leases & TTL --------------------------------------------------------

    def grant_lease(self, ttl: float) -> int:
        lease_id = self._next_lease
        self._next_lease += 1
        self._leases[lease_id] = self._clock + ttl
        return lease_id

    def keep_alive(self, lease_id: int, ttl: float) -> None:
        """Refresh a lease's TTL (client heartbeat)."""
        if lease_id in self._leases:
            self._leases[lease_id] = self._clock + ttl

    def advance_clock(self, seconds: float) -> list[str]:
        """Advance logical time; expire lapsed leases and delete their keys
        (this is how lease-backed ephemeral keys disappear). Returns keys removed.
        """
        self._clock += seconds
        expired = [lid for lid, exp in self._leases.items() if self._clock >= exp]
        removed: list[str] = []
        for lid in expired:
            del self._leases[lid]
            for key in [k for k, r in self._kv.items() if r.get("lease") == lid]:
                # a real lease expiry is itself a committed delete; commit it.
                if self.leader_id is not None:
                    self.delete(key)
                removed.append(key)
        return removed

    # -- fault injection -----------------------------------------------------

    def kill(self, node_id: str) -> None:
        self.nodes[node_id].alive = False
        if self.leader_id == node_id:
            self.leader_id = None

    def revive(self, node_id: str) -> None:
        self.nodes[node_id].alive = True


# =============================================================================
# DEMOS
# =============================================================================

def demo_leader_election() -> None:
    """A candidate wins with a majority; term advances."""
    c = RaftCluster(["n1", "n2", "n3"])
    assert c.leader_id is None
    won = c.elect_leader("n1")
    assert won and c.leader_id == "n1"
    assert c.nodes["n1"].role == "leader" and c.nodes["n1"].term == 1
    print(f"[ok] election: n1 won term {c.nodes['n1'].term} with a majority")


def demo_majority_commit() -> None:
    """A write commits and applies once a MAJORITY has it; revision advances."""
    c = RaftCluster(["n1", "n2", "n3"])
    c.elect_leader("n1")
    rev1 = c.put("/svc/a", "10.0.0.1")
    rev2 = c.put("/svc/b", "10.0.0.2")
    assert c.get("/svc/a") == "10.0.0.1"
    assert rev2 == rev1 + 1, "each write bumps the global revision by 1"
    # followers received & committed the entries too
    assert all(n.commit_index == c.nodes["n1"].commit_index for n in c._live())
    print(f"[ok] replication: 2 writes committed on majority, revision={c.revision()}")


def demo_mvcc_revisions() -> None:
    """MVCC metadata: create_rev fixed, mod_rev + version bump on each write."""
    c = RaftCluster(["n1", "n2", "n3"])
    c.elect_leader("n1")
    c.put("/k", "v1")
    meta1 = c.revision_of("/k")
    c.put("/k", "v2")
    meta2 = c.revision_of("/k")
    assert meta1["create_rev"] == meta2["create_rev"]      # create rev is stable
    assert meta2["mod_rev"] > meta1["mod_rev"]             # mod rev advances
    assert meta2["version"] == 2                            # 2nd write to key
    print(f"[ok] MVCC: create_rev={meta2['create_rev']} stable, "
          f"mod_rev={meta2['mod_rev']}, version={meta2['version']}")


def demo_minority_cannot_commit() -> None:
    """Kill a majority: the lone survivor cannot commit — split brain avoided."""
    c = RaftCluster(["n1", "n2", "n3"])
    c.elect_leader("n1")
    c.put("/before", "ok")                                  # commits (3 alive)
    c.kill("n2")
    c.kill("n3")                                            # only n1 alive => minority
    # n1 is still alive and marked leader, but it can no longer reach a quorum
    # (needs 2 of 3). A fresh election also fails, and writes cannot commit.
    won = c.elect_leader("n1")
    assert not won, "one node of three cannot win a majority"
    try:
        c.put("/after", "nope")
        raise AssertionError("minority must not commit")
    except RuntimeError:
        pass
    assert c.get("/before") == "ok" and c.get("/after") is None
    print("[ok] safety: minority partition cannot elect or commit (no split brain)")


def demo_lease_expiry() -> None:
    """Lease-backed keys vanish on TTL expiry unless kept alive (ephemeral-like)."""
    c = RaftCluster(["n1", "n2", "n3"])
    c.elect_leader("n1")
    lease = c.grant_lease(ttl=10)
    c.put("/members/worker-1", "up", lease_id=lease)
    assert c.get("/members/worker-1") == "up"

    # keep-alive before expiry keeps it
    c.advance_clock(8)
    c.keep_alive(lease, ttl=10)
    c.advance_clock(8)
    assert c.get("/members/worker-1") == "up"               # refreshed in time

    # stop keeping it alive -> lease lapses -> key auto-deleted
    removed = c.advance_clock(11)
    assert "/members/worker-1" in removed
    assert c.get("/members/worker-1") is None
    print("[ok] lease: key survived while kept alive, auto-deleted on TTL lapse")


def demo_leader_failover() -> None:
    """Kill the leader; a survivor is elected and writes resume."""
    c = RaftCluster(["n1", "n2", "n3"])
    c.elect_leader("n1")
    c.put("/x", 1)
    c.kill("n1")
    assert c.leader_id is None
    won = c.elect_leader("n2")                              # 2 of 3 alive -> quorum
    assert won and c.leader_id == "n2"
    assert c.nodes["n2"].term >= 2                          # new term
    c.put("/y", 2)
    assert c.get("/y") == 2
    print(f"[ok] failover: n1 died, n2 elected (term {c.nodes['n2'].term}), writes resume")


def main() -> None:
    print("=" * 70)
    print("etcd / Raft simulation (in-process MODEL — not the real engine)")
    print("=" * 70)
    demo_leader_election()
    demo_majority_commit()
    demo_mvcc_revisions()
    demo_minority_cannot_commit()
    demo_lease_expiry()
    demo_leader_failover()
    print("\n--- How the real system differs -----------------------------------")
    print("Real etcd runs each member as a process that fsyncs the Raft WAL to")
    print("disk BEFORE acking, exchanges AppendEntries/RequestVote over gRPC, and")
    print("uses randomized election timers + heartbeats to drive elections. Reads")
    print("are linearizable (optionally via a quorum read), watches STREAM from a")
    print("revision, and old revisions are compacted. Here time is logical, there")
    print("is no disk or network, and one shared KV holds the applied state — the")
    print("ELECTION, MAJORITY-COMMIT, MVCC, and LEASE mechanics are faithful.")
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - etcd = strongly-consistent KV on RAFT. Writes go to the leader, replicate via
#   AppendEntries, and COMMIT once a MAJORITY has the entry; then they apply to the
#   state machine. A minority can neither elect nor commit => no split brain.
# - Use an ODD cluster (3 or 5). Fault tolerance is (N-1)/2; a 4th node raises the
#   quorum without raising tolerance. Quorum + fsync is why etcd is disk-latency
#   sensitive — put it on SSDs in ONE low-RTT region.
# - MVCC: a global revision bumps on every write; keys carry create_rev/mod_rev/
#   version; watches stream from a revision (resumable, no missed events). This is
#   how the K8s API server does reliable watches (resourceVersion).
# - LEASES are TTL objects; attached keys auto-delete on expiry unless KeepAlive'd.
#   That's etcd's ephemeral-key / leader-election / lock primitive — the analog of
#   ZooKeeper ephemeral znodes.
# - Kubernetes stores ALL cluster state in etcd because it needs one linearizable
#   source of truth + watches + optimistic concurrency. Correctness over throughput.
# - When NOT: as a database, for big/high-churn values (mind the ~2-8 GiB quota),
#   for rich service discovery/DNS (use Consul), or stretched across regions (Raft
#   commit latency ~ quorum RTT). Monitor has-leader, leader changes, WAL fsync
#   latency, proposal commit/apply, and DB size vs quota.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Ongaro, Ousterhout, "In Search of an Understandable Consensus
#   Algorithm (Extended Version)" (2014, USENIX ATC) — Raft: leader
#   election, log replication, and majority-commit safety —
#   https://raft.github.io/raft.pdf
# - etcd — Data model — the MVCC revision model: a global revision,
#   create_rev/mod_rev/version per key, historical reads, and compaction —
#   https://etcd.io/docs/v3.5/learning/data_model/
# - etcd — API — the KV, watch (streaming from a revision, resumable), and
#   lease/keepalive primitives that back service registration and locks —
#   https://etcd.io/docs/v3.5/learning/api/
# - Jepsen: etcd 3.4.3 — a fault-injection analysis confirming strict-
#   serializable KV reads/writes and multi-key transactions —
#   https://jepsen.io/analyses/etcd-3.4.3
# =============================================================================
