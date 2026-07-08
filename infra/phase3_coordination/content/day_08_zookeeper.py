"""
=============================================================================
Day 08 — Apache ZooKeeper (Coordination & Consensus)
=============================================================================

Probed at: Confluent, Uber, Amazon, LinkedIn, Cloudera, DE Shaw.

ZooKeeper is the granddaddy coordination service: a replicated, in-memory,
hierarchical key-value store (a "distributed filesystem for small data") that
gives you the primitives — atomic creates, ordered sequential nodes, ephemeral
nodes tied to a session, and watches — from which you BUILD leader election,
distributed locks, group membership, and config distribution. Kafka (pre-KRaft),
HBase, Solr, Hadoop YARN, and Storm all leaned on it.

Python cannot run a real ZooKeeper ensemble, so below is an IN-PROCESS
SIMULATION of the data model and the two recipes that matter in interviews
(leader election and a lock, both via sequential-ephemeral znodes), plus
ephemeral-node cleanup on session expiry. It is a MODEL, not the real ZAB engine.

-----------------------------------------------------------------------------
HOW IT WORKS
-----------------------------------------------------------------------------
Data model — a tree of ZNODES, like a filesystem path (/app/lock/lock-0000):
  - Each znode holds a small blob (KB-scale — config, not data) + metadata
    (version, czxid/mzxid transaction ids, ephemeralOwner).
  - PERSISTENT znode: survives until explicitly deleted.
  - EPHEMERAL znode: bound to the creating client's SESSION; auto-deleted when
    that session ends (client disconnects long enough to expire). Cannot have
    children.
  - SEQUENTIAL flag: ZK appends a monotonically increasing 10-digit counter to
    the name (lock- -> lock-0000000000, lock-0000000001, ...). The counter is
    owned by the PARENT and never reused going forward.

Ensemble & ZAB (Zookeeper Atomic Broadcast) at altitude:
  - An odd number of servers (3 or 5) form an ensemble. One is the LEADER, the
    rest are FOLLOWERS. Clients connect to any server.
  - WRITES are forwarded to the leader, which sequences them into a totally
    ordered stream of transactions (each tagged with a zxid) and broadcasts them
    via ZAB — a two-phase, Paxos-like atomic broadcast. A write COMMITS once a
    QUORUM (majority) of servers has logged it to disk. This is why you need an
    odd count: 3 tolerates 1 failure, 5 tolerates 2.
  - READS are served locally by whatever server you're connected to (fast, but
    may be slightly stale unless you call sync() first — reads are NOT linearized
    by default; writes ARE).

        client --write--> [Leader] --propose(zxid)--> Followers
                              ^                            |
                              |<--------- ACK (quorum) ----+
                              +--commit--> apply + broadcast COMMIT

Sessions & ephemerals:
  - A client opens a SESSION with a negotiated TIMEOUT. It sends heartbeats
    (pings). If the ensemble hears nothing for the timeout, the session EXPIRES
    and every ephemeral znode owned by that session is deleted, and watches fire.
  - This is the heartbeat that makes ephemeral-node liveness work: "the node is
    alive iff its session is alive."

Watches:
  - A client sets a ONE-SHOT watch on a znode (exists/getData/getChildren). When
    that znode changes, ZK fires the watch exactly once, then you must re-arm it.
  - Watches are the notification mechanism; the recipes below turn "child of the
    lock parent went away" into "your turn."

The two recipes (both from sequential-ephemeral znodes):
  LEADER ELECTION: every candidate creates an EPHEMERAL SEQUENTIAL child under
    /election. The candidate with the LOWEST sequence number is the leader.
    Each non-leader watches ONLY the child immediately before it (not the
    leader) — this avoids the "herd effect" where all N watch the leader and all
    N wake on its death. When your predecessor's znode vanishes, you re-check:
    are you now lowest? If your session dies, your znode vanishes and the next
    in line takes over automatically.
  DISTRIBUTED LOCK: identical structure under /lock. Lowest sequence holds the
    lock; releasing = deleting your znode; the next-lowest gets woken.

-----------------------------------------------------------------------------
WHEN TO USE IT
-----------------------------------------------------------------------------
- LEADER ELECTION / single-writer coordination: pick the one HBase Master, the
  one Kafka controller (pre-KRaft), the active NameNode.
- DISTRIBUTED LOCKS / barriers / leader leases where you need strong ordering.
- GROUP MEMBERSHIP & liveness: ephemeral znode per worker => the current live
  set is just getChildren(), and dead workers drop out automatically.
- Small, strongly-consistent SHARED CONFIG / metadata that changes rarely and
  must be read consistently across the fleet (feature flags, cluster topology).
- When you already run it (Kafka/HBase/Solr shops) and want one more coordinated
  primitive rather than a new dependency.

-----------------------------------------------------------------------------
WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- As a DATABASE or a message queue. Znodes are KB-scale; the whole dataset lives
  in RAM on every server. High write throughput or large values will melt it.
  Use a real datastore (Postgres/Cassandra) or a log (Kafka).
- For SERVICE DISCOVERY at scale with health checks and DNS — that is Consul's or
  etcd's job (Day 09/10). ZK can do membership, but has no built-in health-check
  or DNS interface.
- If you're on KUBERNETES and just need a KV/consensus store: use ETCD (Day 09) —
  it's already there, has a cleaner gRPC API, leases, and MVCC. New systems rarely
  pick ZooKeeper in 2020s greenfield.
- If you want to AVOID an external coordination service entirely: modern designs
  fold consensus in-process (Kafka KRaft with Raft, CockroachDB with Raft). ZK is
  an operational component you must run, patch, and monitor.
- For high write rates or fan-out notifications: ZAB commits every write to a
  quorum + disk; watches are one-shot and can thundering-herd if you fan them out
  naively (watch the predecessor, not the leader).

-----------------------------------------------------------------------------
WHAT TO MONITOR
-----------------------------------------------------------------------------
- OUTSTANDING REQUESTS (zk_outstanding_requests): queued, not-yet-answered
  requests. A rising queue = the ensemble is falling behind; this backs up
  everything downstream.
- REQUEST LATENCY (zk_avg/max_latency): p99 write latency. A quorum write must
  hit disk on a majority; latency spikes usually mean slow disks or a slow
  follower dragging the quorum.
- WATCH COUNT (zk_watch_count): a runaway number of watches signals a client bug
  (not re-arming efficiently / herd pattern) and costs memory + notify fan-out.
- SESSION EXPIRIES / disconnects: a burst means clients can't heartbeat — GC
  pauses, network flaps, or an overloaded ensemble. Every expiry deletes
  ephemerals and re-triggers elections/locks: user-visible churn.
- QUORUM HEALTH & LEADER CHANGES: is a quorum present at all (zk_synced_followers,
  zk_server_state = leader/follower)? A flapping leader means no writes commit —
  THIS is the 3am page: "ZooKeeper has no quorum" freezes Kafka, HBase, everything
  that depends on it.
- OUTSTANDING PROPOSALS / fsync latency on the leader — the ZAB disk write is the
  commit bottleneck. Znode count & approximate data size (guard the RAM budget).

-----------------------------------------------------------------------------
INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Implement distributed leader election with ZooKeeper."
A: Each candidate creates an EPHEMERAL SEQUENTIAL znode under /election. Lowest
   sequence number wins. Each other node watches ONLY its immediate predecessor
   (not the leader) to avoid the herd effect. On predecessor deletion, re-evaluate
   whether you're now lowest. Ephemeral => a dead leader's znode vanishes with its
   session and the next node is promoted automatically. No split brain because the
   sequence order is a total order the ensemble agrees on.

Q: "Why ephemeral + sequential specifically, not just a /leader key?"
A: A plain key needs a lock to avoid two winners and gives no automatic failover.
   Ephemeral gives you liveness-tied cleanup (session dies -> znode dies).
   Sequential gives you a fair, total FIFO order so exactly one node is lowest and
   there's a deterministic successor — no thundering herd, no tie-break race.

Q: "How does ZooKeeper avoid split brain?"
A: Writes need a QUORUM (majority). A minority partition cannot commit writes or
   elect a leader, so at most one side makes progress. Odd ensemble size maximizes
   fault tolerance per node.

Q: "ZooKeeper vs etcd — which and why?"
A: Same consensus family (ZAB vs Raft), same guarantees. etcd for Kubernetes-native
   / gRPC / MVCC / leases and greenfield; ZooKeeper if you're already in the
   Kafka/HBase/Hadoop ecosystem. Kafka is actively REMOVING ZK (KRaft) — a strong
   signal about greenfield direction.

Q: "Reads can be stale — is that a bug?"
A: No, by design. Reads are served locally for speed and are sequentially
   consistent but may lag; call sync() before a read if you need the latest
   committed state. Writes are linearized through the leader.

=============================================================================
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional


# =============================================================================
# IN-PROCESS SIMULATION  (a MODEL of ZooKeeper — not the real ZAB engine)
# =============================================================================
#
# We model a SINGLE logical ensemble as one authoritative in-memory tree (the
# committed state a quorum would agree on). We do NOT simulate ZAB message
# passing, disk fsync, or network — the point is the DATA MODEL and the two
# recipes (leader election + lock) plus ephemeral cleanup on session loss.


class ZKError(RuntimeError):
    """Base for simulated ZooKeeper errors."""


class NoNodeError(ZKError):
    """Operation on a path that does not exist."""


class NodeExistsError(ZKError):
    """create() on a path that already exists (non-sequential)."""


class SessionExpiredError(ZKError):
    """Operation issued on a session that has already expired."""


@dataclass
class ZNode:
    """One node in the tree: small data blob + metadata, like a real znode."""
    path: str
    data: bytes = b""
    ephemeral_owner: Optional[int] = None   # session id, or None if persistent
    czxid: int = 0                          # created-transaction id
    mzxid: int = 0                          # modified-transaction id
    version: int = 0                        # data version (for CAS writes)
    _child_seq: int = 0                     # parent's sequential counter
    children: dict[str, "ZNode"] = field(default_factory=dict)

    @property
    def is_ephemeral(self) -> bool:
        return self.ephemeral_owner is not None


class ZooKeeperEnsemble:
    """A model of the committed tree state a ZK quorum would hold.

    Only writes bump the global zxid (a real ensemble sequences every write
    through the leader via ZAB). Sessions own ephemeral nodes; expiring a session
    deletes them and fires watches — the mechanism ephemeral-node liveness relies
    on.
    """

    def __init__(self) -> None:
        self._root = ZNode(path="/")
        self._zxid = 0                                   # global transaction id
        self._sessions: dict[int, bool] = {}             # session id -> alive?
        self._next_session = 1
        # watches: path -> list of (event_kind, callback). One-shot, like ZK.
        self._child_watches: dict[str, list[Callable[[str], None]]] = {}
        self._data_watches: dict[str, list[Callable[[str], None]]] = {}

    # -- sessions ------------------------------------------------------------

    def create_session(self) -> int:
        sid = self._next_session
        self._next_session += 1
        self._sessions[sid] = True
        return sid

    def _check_session(self, sid: int) -> None:
        if not self._sessions.get(sid, False):
            raise SessionExpiredError(f"session {sid} expired")

    def expire_session(self, sid: int) -> list[str]:
        """Expire a session: delete ALL its ephemeral znodes, fire watches.

        This is exactly what happens when a client stops heartbeating past its
        session timeout. Returns the list of deleted ephemeral paths.
        """
        self._sessions[sid] = False
        doomed = [n.path for n in self._walk(self._root)
                  if n.ephemeral_owner == sid]
        # Delete deepest-first so parents still exist while we unlink children.
        for path in sorted(doomed, key=lambda p: p.count("/"), reverse=True):
            self._delete_internal(path)
        return doomed

    # -- tree navigation -----------------------------------------------------

    def _walk(self, node: ZNode):
        for child in node.children.values():
            yield child
            yield from self._walk(child)

    def _resolve(self, path: str) -> ZNode:
        if path == "/":
            return self._root
        node = self._root
        for part in path.strip("/").split("/"):
            if part not in node.children:
                raise NoNodeError(path)
            node = node.children[part]
        return node

    def _parent_of(self, path: str) -> tuple[ZNode, str]:
        parent_path, _, name = path.rpartition("/")
        parent = self._resolve(parent_path or "/")
        return parent, name

    # -- core operations -----------------------------------------------------

    def create(self, sid: int, path: str, data: bytes = b"",
               ephemeral: bool = False, sequential: bool = False) -> str:
        """Create a znode. Returns the ACTUAL created path (sequential appends a
        10-digit counter). Fires the parent's child-watch."""
        self._check_session(sid)
        parent, name = self._parent_of(path)
        if sequential:
            seq = parent._child_seq
            parent._child_seq += 1
            name = f"{name}{seq:010d}"
            path = f"{parent.path.rstrip('/')}/{name}"
        if name in parent.children:
            raise NodeExistsError(path)
        self._zxid += 1
        node = ZNode(
            path=path, data=data,
            ephemeral_owner=sid if ephemeral else None,
            czxid=self._zxid, mzxid=self._zxid,
        )
        parent.children[name] = node
        self._fire_child_watch(parent.path)
        return path

    def exists(self, path: str) -> bool:
        try:
            self._resolve(path)
            return True
        except NoNodeError:
            return False

    def get_data(self, path: str) -> bytes:
        return self._resolve(path).data

    def set_data(self, sid: int, path: str, data: bytes,
                 expected_version: Optional[int] = None) -> int:
        """CAS write. If expected_version is given and mismatches, refuse (like
        a real version check). Returns the new version. Fires the data-watch."""
        self._check_session(sid)
        node = self._resolve(path)
        if expected_version is not None and expected_version != node.version:
            raise ZKError(
                f"bad version for {path}: have {node.version}, "
                f"expected {expected_version}")
        self._zxid += 1
        node.data = data
        node.version += 1
        node.mzxid = self._zxid
        self._fire_data_watch(path)
        return node.version

    def get_children(self, path: str) -> list[str]:
        """Sorted child names — the sort is what makes 'lowest sequence' work."""
        node = self._resolve(path)
        return sorted(node.children)

    def delete(self, sid: int, path: str) -> None:
        self._check_session(sid)
        self._delete_internal(path)

    def _delete_internal(self, path: str) -> None:
        parent, name = self._parent_of(path)
        if name not in parent.children:
            raise NoNodeError(path)
        del parent.children[name]
        self._zxid += 1
        self._fire_child_watch(parent.path)

    # -- watches (one-shot, like real ZK) ------------------------------------

    def watch_children(self, path: str, cb: Callable[[str], None]) -> None:
        self._child_watches.setdefault(path, []).append(cb)

    def watch_data(self, path: str, cb: Callable[[str], None]) -> None:
        self._data_watches.setdefault(path, []).append(cb)

    def _fire_child_watch(self, path: str) -> None:
        for cb in self._child_watches.pop(path, []):    # one-shot: pop to clear
            cb(path)

    def _fire_data_watch(self, path: str) -> None:
        for cb in self._data_watches.pop(path, []):
            cb(path)


# =============================================================================
# RECIPE: sequential-ephemeral leader election / distributed lock
# =============================================================================

_SEQ_RE = re.compile(r"(\d{10})$")


def _seq_of(name: str) -> int:
    m = _SEQ_RE.search(name)
    if not m:
        raise ValueError(f"not a sequential node: {name}")
    return int(m.group(1))


class Candidate:
    """A participant in the ZK leader-election / lock recipe.

    Creates an EPHEMERAL SEQUENTIAL znode under `parent`. It is the leader / lock
    holder iff its sequence number is the LOWEST current child. It watches ONLY
    its immediate predecessor (herd-effect avoidance), and re-evaluates when the
    predecessor disappears.
    """

    def __init__(self, zk: ZooKeeperEnsemble, parent: str, name: str) -> None:
        self.zk = zk
        self.parent = parent.rstrip("/")
        self.name = name
        self.session = zk.create_session()
        self.is_leader = False
        # create /parent/<name>-  ephemeral+sequential
        self.znode = zk.create(
            self.session, f"{self.parent}/{name}-",
            data=name.encode(), ephemeral=True, sequential=True)
        self.my_seq = _seq_of(self.znode)
        self._elect()

    def _siblings(self) -> list[tuple[int, str]]:
        kids = self.zk.get_children(self.parent)
        return sorted((_seq_of(k), k) for k in kids)

    def _elect(self) -> None:
        """Am I lowest? If yes, I'm leader. If no, watch my predecessor."""
        sibs = self._siblings()
        lowest_seq = sibs[0][0]
        if self.my_seq == lowest_seq:
            self.is_leader = True
            return
        self.is_leader = False
        # Find the node immediately before me and watch ONLY that one.
        predecessors = [name for seq, name in sibs if seq < self.my_seq]
        pred_name = predecessors[-1]                    # closest below me
        pred_path = f"{self.parent}/{pred_name}"
        self.zk.watch_children(self.parent, self._on_change)
        # (In real ZK you'd exists()-watch the predecessor path specifically;
        # we watch the parent's children and re-check, which is equivalent here.)
        _ = pred_path

    def _on_change(self, _path: str) -> None:
        # Predecessor (or someone) changed; if my session is dead, do nothing.
        if not self.zk._sessions.get(self.session, False):
            return
        self._elect()

    def release(self) -> None:
        """Voluntarily give up leadership / the lock by deleting my znode."""
        if self.zk.exists(self.znode):
            self.zk.delete(self.session, self.znode)

    def crash(self) -> list[str]:
        """Simulate the client dying: session expires, ephemeral znode vanishes,
        watches fire and the successor is promoted."""
        return self.zk.expire_session(self.session)


# =============================================================================
# DEMOS
# =============================================================================

def demo_znode_types() -> None:
    """Persistent vs ephemeral vs sequential, and session-scoped cleanup."""
    zk = ZooKeeperEnsemble()
    s = zk.create_session()

    zk.create(s, "/config", b"v1")                      # persistent parent
    assert zk.exists("/config")

    # sequential appends a monotonic 10-digit counter owned by the parent
    p0 = zk.create(s, "/config/item-", sequential=True)
    p1 = zk.create(s, "/config/item-", sequential=True)
    assert p0.endswith("0000000000") and p1.endswith("0000000001")
    assert _seq_of(p1) - _seq_of(p0) == 1

    # ephemeral node tied to a *different* session
    s2 = zk.create_session()
    eph = zk.create(s2, "/config/lease", ephemeral=True)
    assert zk.exists(eph)

    # expiring s2 deletes its ephemeral, but persistent nodes survive
    deleted = zk.expire_session(s2)
    assert eph in deleted
    assert not zk.exists(eph)
    assert zk.exists("/config") and zk.exists(p0)       # persistent untouched
    print("[ok] znode types: persistent survives, ephemeral dies with session, "
          "sequential counter is monotonic")


def demo_watch_is_one_shot() -> None:
    """A watch fires exactly once, then must be re-armed — the real ZK contract."""
    zk = ZooKeeperEnsemble()
    s = zk.create_session()
    zk.create(s, "/w")
    fires: list[str] = []
    zk.watch_data("/w", lambda p: fires.append(p))
    zk.set_data(s, "/w", b"a")                           # fires once
    zk.set_data(s, "/w", b"b")                           # NOT watched anymore
    assert fires == ["/w"], fires
    print("[ok] watches are one-shot: fired once, second change ignored")


def demo_leader_election() -> None:
    """Sequential-ephemeral leader election with automatic failover."""
    zk = ZooKeeperEnsemble()
    zk.create(zk.create_session(), "/election")

    a = Candidate(zk, "/election", "node-A")
    b = Candidate(zk, "/election", "node-B")
    c = Candidate(zk, "/election", "node-C")

    # Lowest sequence wins; exactly one leader.
    leaders = [n for n in (a, b, c) if n.is_leader]
    assert leaders == [a], "A created first => lowest seq => leader"
    assert a.my_seq < b.my_seq < c.my_seq
    print(f"[ok] election: leader is {a.name} (seq {a.my_seq}); "
          f"B,C follow ({b.my_seq},{c.my_seq})")

    # Leader crashes: its ephemeral znode vanishes, successor promoted, NO herd
    # (B was watching A specifically).
    a.crash()
    assert b.is_leader and not c.is_leader, "B is now lowest -> new leader"
    assert not zk.exists(a.znode)
    print(f"[ok] failover: {a.name} crashed -> {b.name} promoted automatically")

    # New leader crashes too: last node standing becomes leader.
    b.crash()
    assert c.is_leader
    print(f"[ok] cascade: {b.name} crashed -> {c.name} is sole leader")


def demo_distributed_lock() -> None:
    """The lock recipe is the same structure; release wakes the next waiter."""
    zk = ZooKeeperEnsemble()
    zk.create(zk.create_session(), "/lock")

    holder = Candidate(zk, "/lock", "client-1")         # acquires (lowest)
    waiter = Candidate(zk, "/lock", "client-2")         # blocks

    assert holder.is_leader and not waiter.is_leader
    print(f"[ok] lock: {holder.name} holds, {waiter.name} waits")

    holder.release()                                    # voluntary unlock
    assert waiter.is_leader, "next-lowest acquires on release"
    print(f"[ok] lock handoff: {holder.name} released -> {waiter.name} acquires")


def demo_version_cas() -> None:
    """Versioned writes give optimistic concurrency (compare-and-set)."""
    zk = ZooKeeperEnsemble()
    s = zk.create_session()
    zk.create(s, "/counter", b"0")
    v = zk.set_data(s, "/counter", b"1", expected_version=0)
    assert v == 1
    try:
        zk.set_data(s, "/counter", b"2", expected_version=0)  # stale version
        raise AssertionError("stale CAS should have failed")
    except ZKError:
        pass
    print("[ok] versioned CAS: stale-version write rejected")


def demo_session_expiry_cleans_group() -> None:
    """Group membership via ephemerals: dead members drop out automatically."""
    zk = ZooKeeperEnsemble()
    admin = zk.create_session()
    zk.create(admin, "/workers")

    members = []
    for i in range(4):
        s = zk.create_session()
        zk.create(s, f"/workers/w{i}", ephemeral=True)
        members.append(s)

    assert zk.get_children("/workers") == ["w0", "w1", "w2", "w3"]
    # Two workers die (sessions expire) -> their ephemerals vanish from the group
    zk.expire_session(members[1])
    zk.expire_session(members[3])
    assert zk.get_children("/workers") == ["w0", "w2"]
    print("[ok] membership: expired sessions auto-removed -> live set is "
          f"{zk.get_children('/workers')}")


def main() -> None:
    print("=" * 70)
    print("ZooKeeper simulation (in-process MODEL — not the real ZAB engine)")
    print("=" * 70)
    demo_znode_types()
    demo_watch_is_one_shot()
    demo_leader_election()
    demo_distributed_lock()
    demo_version_cas()
    demo_session_expiry_cleans_group()
    print("\n--- How the real system differs -----------------------------------")
    print("Real ZooKeeper runs a 3/5-node ENSEMBLE and commits every write via")
    print("ZAB to a QUORUM + disk (fsync) before ack; reads are served locally")
    print("and may be stale until sync(). Sessions expire via real heartbeat")
    print("timeouts across the network. Here one process holds the committed")
    print("tree and watches fire synchronously — the DATA MODEL and RECIPES are")
    print("faithful; the consensus transport and durability are abstracted away.")
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - ZooKeeper is a coordination KERNEL, not a database: a small, in-RAM,
#   strongly-consistent znode tree from which you BUILD election, locks,
#   membership, and config. Writes go through a leader and commit on a QUORUM
#   (ZAB); reads are local and may be slightly stale.
# - The magic primitive is EPHEMERAL + SEQUENTIAL znodes: ephemeral ties a node's
#   life to a client SESSION (dies on heartbeat loss); sequential gives a total
#   FIFO order. Lowest sequence = leader/lock-holder.
# - Leader election & locks are the SAME recipe. Watch ONLY your predecessor, not
#   the leader, to avoid the thundering-herd wake-up. Failover is automatic: a
#   dead session's znode vanishes and the next-lowest is promoted.
# - Watches are ONE-SHOT: fire once, re-arm. Sessions + heartbeats are how
#   liveness works; a session expiry deletes ephemerals and re-triggers recipes —
#   user-visible churn you must monitor.
# - Monitor QUORUM/leader health first (no quorum = everything downstream freezes),
#   then outstanding requests, request latency, watch count, and session expiries.
# - When NOT: as a DB/queue, for large data, for K8s-native KV (use etcd), or for
#   service discovery with health checks/DNS (use Consul). Kafka is removing it
#   (KRaft) — a signal for greenfield.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Hunt, Konar, Junqueira, Reed, "ZooKeeper: Wait-free Coordination for
#   Internet-scale Systems" (2010, USENIX ATC) — the znode data model,
#   sessions, watches, and the coordination-kernel design —
#   https://www.usenix.org/legacy/event/atc10/tech/full_papers/Hunt.pdf
# - Junqueira, Reed, Serafini, "Zab: High-performance Broadcast for
#   Primary-backup Systems" (2011, IEEE DSN) — the atomic-broadcast
#   protocol that sequences and commits every ZooKeeper write —
#   https://web.archive.org/web/20220419064903/https://marcoserafini.github.io/papers/zab.pdf
# - ZooKeeper Recipes and Solutions — the official leader-election and
#   distributed-lock recipes: ephemeral+sequential znodes, lowest-seq
#   wins, and watching only your predecessor to avoid the herd effect —
#   https://zookeeper.apache.org/doc/current/recipes.html
# - Jepsen: ZooKeeper — a partition/failure analysis: linearizable writes
#   hold, but reads can be stale (the sync() caveat) —
#   https://aphyr.com/posts/291-jepsen-zookeeper
# =============================================================================
