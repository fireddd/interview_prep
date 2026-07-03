"""
Exercise — Day 09: etcd (Raft, MVCC, leases)

Asked (in various forms) at: Google, Amazon (EKS), Databricks, DE Shaw,
HashiCorp-style infra roles.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Extend the in-process etcd/Raft MODEL with a COMPARE-AND-SWAP transaction (the
`Txn` primitive etcd exposes) and use it to build LEADER ELECTION via a lease.

etcd's real Election/Lock APIs are built on exactly two things:
  1. A TRANSACTION: "if key K has create_revision == 0 (i.e., does not exist),
     THEN put K=me (attached to my lease), ELSE report the current holder."
     This is an atomic put-if-absent — the winner of the race becomes leader.
  2. A LEASE: the leader holds the key under a TTL lease it keeps alive. If the
     leader dies and stops KeepAlive, the lease lapses, the key is deleted, and
     the next candidate's txn succeeds.

You will implement `txn_put_if_absent` on the cluster and an `elect` helper.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Walk through how Raft COMMITS a write. What exactly has to happen before the
    leader tells the client "success"?
Q2. Why must an etcd cluster have an ODD number of members? What does a 4th node
    buy you over 3?
Q3. What is an etcd LEASE, and how do a lease + a compare-and-swap txn give you
    leader election with automatic failover?
Q4. WHEN WOULD YOU NOT store data in etcd, and WHICH metric would page you at 3am
    for its worst failure mode? (name the alternative + the metric)
Q5. You stretched a single etcd cluster across three regions and every write got
    slow. Why — and what determines the write latency floor?

--- ANSWERS ---
A1. The client's write goes to the LEADER, which appends it to its own log and
    sends AppendEntries to followers. Once a MAJORITY (quorum) of members have
    persisted the entry (fsynced the WAL), the leader advances its commit index,
    APPLIES the entry to the state machine (the KV), and only then returns success.
    Followers apply once they learn the new commit index. Majority-persist-then-
    apply is what makes it durable and split-brain-proof.
A2. Fault tolerance is (N-1)/2, so 3 tolerates 1 failure and 5 tolerates 2. A 4th
    node raises the quorum to 3 (same as 5) WITHOUT improving tolerance over 3 —
    you just pay more replication/latency. Odd sizes maximize tolerance per node.
A3. A lease is a TTL-bearing object; keys attached to it are auto-deleted when the
    lease expires unless the holder sends KeepAlive. Leader election: candidates
    run a txn "put leader-key if absent, attached to my lease." Exactly one wins
    and becomes leader; it keeps the lease alive to stay leader. If it crashes,
    KeepAlive stops, the lease lapses, the key is deleted, and the next candidate's
    txn succeeds — automatic failover, no stale leader.
A4. NOT for: a general database, large or high-churn values (metrics/logs/events),
    or anything near the ~2-8 GiB DB quota — blowing it forces a read-only alarm.
    Use Postgres/Cassandra for data, a TSDB for metrics, a log for events. The 3am
    page is etcd_server_has_leader == 0 (or a storm of leader changes): no leader
    means no writes commit and the whole K8s control plane stalls; watch WAL fsync
    latency as the usual root cause.
A5. Every write must be persisted by a MAJORITY before it commits, so commit
    latency is bounded below by the round-trip to the slowest member IN the quorum.
    Cross-region RTT is tens of milliseconds, so every write pays that on the hot
    path. Keep etcd in one low-RTT region; replicate app data by other means.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


# ---- Provided: a trimmed RaftCluster (same model as the content file) --------
# You may USE these primitives but must NOT modify the class internals other than
# the two methods you are asked to add at the bottom (txn_put_if_absent, elect).

@dataclass
class LogEntry:
    term: int
    command: tuple


class RaftNode:
    def __init__(self, node_id: str) -> None:
        self.id = node_id
        self.term = 0
        self.role = "follower"
        self.log: list[LogEntry] = []
        self.commit_index = -1
        self.alive = True

    def last_index(self) -> int:
        return len(self.log) - 1


class RaftCluster:
    def __init__(self, node_ids: list[str]) -> None:
        if len(node_ids) < 3:
            raise ValueError("need >= 3 members")
        self.nodes = {nid: RaftNode(nid) for nid in node_ids}
        self.leader_id: Optional[str] = None
        self._kv: dict[str, dict] = {}
        self._revision = 0
        self._leases: dict[int, float] = {}
        self._next_lease = 1
        self._clock = 0.0

    def _live(self):
        return [n for n in self.nodes.values() if n.alive]

    def _majority(self) -> int:
        return len(self.nodes) // 2 + 1

    def elect_leader(self, candidate_id: str) -> bool:
        cand = self.nodes[candidate_id]
        if not cand.alive:
            return False
        cand.term += 1
        cand.role = "candidate"
        votes = 1
        for other in self._live():
            if other.id == cand.id:
                continue
            if other.term <= cand.term and cand.last_index() >= other.last_index():
                other.term = cand.term
                other.role = "follower"
                votes += 1
        if votes >= self._majority():
            cand.role = "leader"
            self.leader_id = cand.id
            for n in self._live():
                n.term = max(n.term, cand.term)
            return True
        cand.role = "follower"
        return False

    def _replicate(self, entry: LogEntry) -> bool:
        leader = self.nodes[self.leader_id]
        leader.log.append(entry)
        idx = leader.last_index()
        stored = 1
        for other in self._live():
            if other.id == leader.id:
                continue
            if other.term <= leader.term:
                other.term = leader.term
                while other.last_index() < idx - 1:
                    other.log.append(LogEntry(leader.term, ("noop",)))
                if other.last_index() < idx:
                    other.log.append(entry)
                stored += 1
        if stored >= self._majority():
            for i in range(leader.commit_index + 1, idx + 1):
                self._apply(leader.log[i])
                for n in self._live():
                    n.commit_index = max(n.commit_index, i)
            return True
        return False

    def _apply(self, entry: LogEntry) -> None:
        kind = entry.command[0]
        if kind == "noop":
            return
        self._revision += 1
        if kind == "put":
            _, key, value, lease = entry.command
            if key in self._kv:
                rec = self._kv[key]
                rec.update(value=value, mod_rev=self._revision, lease=lease)
                rec["version"] += 1
            else:
                self._kv[key] = dict(value=value, create_rev=self._revision,
                                     mod_rev=self._revision, version=1, lease=lease)
        elif kind == "del":
            self._kv.pop(entry.command[1], None)

    def put(self, key: str, value: Any, lease_id: Optional[int] = None) -> int:
        if self.leader_id is None:
            raise RuntimeError("no leader")
        if not self._replicate(LogEntry(self.nodes[self.leader_id].term,
                                        ("put", key, value, lease_id))):
            raise RuntimeError("no majority")
        return self._revision

    def delete(self, key: str) -> int:
        if self.leader_id is None:
            raise RuntimeError("no leader")
        if not self._replicate(LogEntry(self.nodes[self.leader_id].term,
                                        ("del", key))):
            raise RuntimeError("no majority")
        return self._revision

    def get(self, key: str) -> Optional[Any]:
        rec = self._kv.get(key)
        return None if rec is None else rec["value"]

    def create_revision(self, key: str) -> int:
        """0 if the key does not exist (etcd semantics), else its create_revision."""
        rec = self._kv.get(key)
        return 0 if rec is None else rec["create_rev"]

    def grant_lease(self, ttl: float) -> int:
        lid = self._next_lease
        self._next_lease += 1
        self._leases[lid] = self._clock + ttl
        return lid

    def keep_alive(self, lease_id: int, ttl: float) -> None:
        if lease_id in self._leases:
            self._leases[lease_id] = self._clock + ttl

    def advance_clock(self, seconds: float) -> list[str]:
        self._clock += seconds
        expired = [lid for lid, exp in self._leases.items() if self._clock >= exp]
        removed = []
        for lid in expired:
            del self._leases[lid]
            for key in [k for k, r in self._kv.items() if r.get("lease") == lid]:
                if self.leader_id is not None:
                    self.delete(key)
                removed.append(key)
        return removed

    def kill(self, node_id: str) -> None:
        self.nodes[node_id].alive = False
        if self.leader_id == node_id:
            self.leader_id = None


# ---- YOUR TASK ---------------------------------------------------------------

def txn_put_if_absent(cluster: RaftCluster, key: str, value: Any,
                      lease_id: Optional[int] = None) -> tuple[bool, Any]:
    """Atomic compare-and-swap: IF key does not exist (create_revision == 0),
    THEN put key=value (attached to lease_id) and return (True, value).
    ELSE return (False, <current holder value>).

    This is the put-if-absent etcd Txn on which leader election is built.
    """
    # TODO(you): use cluster.create_revision(...) to decide, then cluster.put(...)
    raise NotImplementedError


def elect(cluster: RaftCluster, leader_key: str, candidate: str,
          ttl: float) -> tuple[bool, Any, int]:
    """Try to become leader by writing `candidate` to `leader_key` under a fresh
    lease via txn_put_if_absent. Returns (won, current_leader_value, lease_id).
    The lease_id is what the winner would KeepAlive to stay leader.
    """
    # TODO(you): grant a lease, attempt the txn, return the outcome.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_txn_put_if_absent(cluster, key, value, lease_id=None):
    if cluster.create_revision(key) == 0:
        cluster.put(key, value, lease_id=lease_id)
        return True, value
    return False, cluster.get(key)


def _ref_elect(cluster, leader_key, candidate, ttl):
    lease = cluster.grant_lease(ttl)
    won, holder = _ref_txn_put_if_absent(cluster, leader_key, candidate,
                                         lease_id=lease)
    return won, holder, lease


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- txn put-if-absent: first wins, second observes the holder -----------
    c = RaftCluster(["n1", "n2", "n3"])
    c.elect_leader("n1")
    ok, val = _ref_txn_put_if_absent(c, "/leader", "A")
    assert ok and val == "A"
    ok2, holder = _ref_txn_put_if_absent(c, "/leader", "B")
    assert not ok2 and holder == "A", "second candidate must lose and see A"

    # --- leader election via lease + txn -------------------------------------
    c2 = RaftCluster(["n1", "n2", "n3"])
    c2.elect_leader("n1")
    won_a, holder_a, lease_a = _ref_elect(c2, "/svc/leader", "A", ttl=10)
    won_b, holder_b, _ = _ref_elect(c2, "/svc/leader", "B", ttl=10)
    assert won_a and holder_a == "A"
    assert not won_b and holder_b == "A", "B loses; A is leader"

    # A keeps its lease alive across time -> stays leader
    c2.advance_clock(8)
    c2.keep_alive(lease_a, ttl=10)
    c2.advance_clock(8)
    assert c2.get("/svc/leader") == "A", "kept-alive leader retains the key"

    # A crashes: stops KeepAlive -> lease lapses -> key deleted -> B can win
    removed = c2.advance_clock(11)
    assert "/svc/leader" in removed, "lease lapse deletes the leader key"
    won_b2, holder_b2, _ = _ref_elect(c2, "/svc/leader", "B", ttl=10)
    assert won_b2 and holder_b2 == "B", "failover: B becomes leader after lapse"

    # --- minority cannot run the election txn (no split brain) ---------------
    c3 = RaftCluster(["n1", "n2", "n3"])
    c3.elect_leader("n1")
    c3.kill("n2")
    c3.kill("n3")
    try:
        _ref_txn_put_if_absent(c3, "/x", "nope")
        raise AssertionError("minority must not commit the election write")
    except RuntimeError:
        pass

    print("All tests passed.")


if __name__ == "__main__":
    tests()
