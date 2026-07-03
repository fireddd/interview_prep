"""
Exercise — Day 08: ZooKeeper (znodes, watches, leader election, locks)

Asked (in various forms) at: Confluent, Uber, Amazon, LinkedIn, DE Shaw.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Extend the in-process ZooKeeper MODEL (data model + sequential-ephemeral
recipes) with a READ-WRITE LOCK. A read-write lock lets MANY readers hold the
lock simultaneously OR one writer hold it exclusively — never both. This is the
classic ZooKeeper recipe beyond the plain mutex from the content file.

You will implement `RWLock` on top of the provided ZooKeeperEnsemble primitives
(create ephemeral+sequential, get_children, delete, sessions). No changes to the
ensemble class are allowed — prove the primitives are sufficient (the same
"closed for modification" seam the content file stresses).

The ZooKeeper read-write lock recipe (from the ZK docs):
  - Under a lock parent, each participant creates an ephemeral+sequential child
    named either "read-<seq>" or "write-<seq>".
  - A READER may proceed if there is NO "write-" znode with a LOWER sequence than
    its own (readers don't block each other, only earlier writers).
  - A WRITER may proceed only if it has the LOWEST sequence of ALL children
    (blocks behind any earlier reader or writer).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why must the leader-election znodes be EPHEMERAL and SEQUENTIAL, not just a
    single persistent "/leader" key?
Q2. In the election recipe, why does each node watch ONLY its immediate
    predecessor instead of watching the current leader?
Q3. Watches in ZooKeeper are ONE-SHOT. What bug appears if a client forgets to
    re-arm its watch after it fires, and how do the recipes avoid it?
Q4. WHEN WOULD YOU NOT USE ZooKeeper, and WHAT WOULD YOU MONITOR to catch its
    worst failure mode? (name the alternative + the 3am metric)
Q5. In the read-write lock, why can many readers hold the lock at once but a
    writer needs the globally lowest sequence?

--- ANSWERS ---
A1. A single persistent key gives you neither mutual exclusion nor automatic
    failover: two clients could both create/own it via races, and if the holder
    dies the key lingers forever (stale leader). EPHEMERAL ties the znode's life
    to the client's SESSION, so a dead leader's znode disappears automatically
    and a successor takes over. SEQUENTIAL imposes a total FIFO order so exactly
    one node is "lowest" (the leader) with a deterministic successor — no tie
    races, no split brain.
A2. Watching the leader creates a THUNDERING HERD: when the leader dies, all N-1
    followers wake and stampede ZooKeeper simultaneously, and only one can win.
    Watching only your immediate predecessor means exactly ONE node wakes when a
    node leaves, re-evaluates, and (if now lowest) becomes leader — O(1) wakeups
    per failure instead of O(N).
A3. If you don't re-arm, you MISS subsequent changes: you get notified once, act,
    and then go permanently deaf to further updates (e.g., you never learn the
    next predecessor died). The recipes avoid it by re-setting the watch every
    time they re-evaluate their position, so there is always exactly one live
    watch pointing at the current predecessor.
A4. NOT for: a database/queue, large data (it's all in RAM on every server), high
    write throughput, service discovery with health checks/DNS (use Consul), or
    greenfield K8s-native coordination (use etcd). MONITOR quorum/leader health
    first — "ZooKeeper has no quorum / flapping leader" freezes every dependent
    system (Kafka, HBase) and is the 3am page; then outstanding requests, request
    latency, watch count, and session expiries.
A5. Reads don't conflict with each other, so any number of readers can hold the
    lock concurrently — a reader only has to wait for WRITERS that came before it
    (lower sequence). A writer needs exclusivity, so it must be ahead of everyone
    (the globally lowest sequence): if any earlier reader or writer exists, the
    writer waits.

=============================================================================
YOUR IMPLEMENTATION (fill in the stub)
=============================================================================
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional


# ---- Provided: a trimmed ZooKeeperEnsemble (same model as the content file) --
# You may USE these primitives but must NOT modify the class.

class ZKError(RuntimeError):
    pass


class NoNodeError(ZKError):
    pass


class NodeExistsError(ZKError):
    pass


class SessionExpiredError(ZKError):
    pass


@dataclass
class ZNode:
    path: str
    data: bytes = b""
    ephemeral_owner: Optional[int] = None
    czxid: int = 0
    version: int = 0
    _child_seq: int = 0
    children: dict[str, "ZNode"] = field(default_factory=dict)


class ZooKeeperEnsemble:
    def __init__(self) -> None:
        self._root = ZNode(path="/")
        self._zxid = 0
        self._sessions: dict[int, bool] = {}
        self._next_session = 1

    def create_session(self) -> int:
        sid = self._next_session
        self._next_session += 1
        self._sessions[sid] = True
        return sid

    def expire_session(self, sid: int) -> list[str]:
        self._sessions[sid] = False
        doomed = [n.path for n in self._walk(self._root)
                  if n.ephemeral_owner == sid]
        for path in sorted(doomed, key=lambda p: p.count("/"), reverse=True):
            self._delete_internal(path)
        return doomed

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
        return self._resolve(parent_path or "/"), name

    def create(self, sid: int, path: str, data: bytes = b"",
               ephemeral: bool = False, sequential: bool = False) -> str:
        if not self._sessions.get(sid, False):
            raise SessionExpiredError(sid)
        parent, name = self._parent_of(path)
        if sequential:
            seq = parent._child_seq
            parent._child_seq += 1
            name = f"{name}{seq:010d}"
            path = f"{parent.path.rstrip('/')}/{name}"
        if name in parent.children:
            raise NodeExistsError(path)
        self._zxid += 1
        parent.children[name] = ZNode(
            path=path, data=data,
            ephemeral_owner=sid if ephemeral else None, czxid=self._zxid)
        return path

    def exists(self, path: str) -> bool:
        try:
            self._resolve(path)
            return True
        except NoNodeError:
            return False

    def get_children(self, path: str) -> list[str]:
        return sorted(self._resolve(path).children)

    def delete(self, sid: int, path: str) -> None:
        if not self._sessions.get(sid, False):
            raise SessionExpiredError(sid)
        self._delete_internal(path)

    def _delete_internal(self, path: str) -> None:
        parent, name = self._parent_of(path)
        if name not in parent.children:
            raise NoNodeError(path)
        del parent.children[name]
        self._zxid += 1


_SEQ_RE = re.compile(r"(\d{10})$")


def seq_of(name: str) -> int:
    m = _SEQ_RE.search(name)
    if not m:
        raise ValueError(f"not sequential: {name}")
    return int(m.group(1))


# ---- YOUR TASK: implement RWLock using only the primitives above -------------

class RWLock:
    """A ZooKeeper read-write lock. Create with a role of "read" or "write".

    You must implement:
      - __init__(zk, parent, role): create the ephemeral+sequential child named
        "<role>-<seq>" under `parent`, then evaluate whether you hold the lock.
      - self.held: bool -> whether this participant currently holds the lock.
      - reevaluate(): recompute self.held from the current children (call this
        after someone releases/crashes).
      - release(): delete this participant's znode.
      - crash(): expire the session (ephemeral znode vanishes).

    Rules:
      - a READER holds the lock iff no "write-" child has a LOWER seq than it.
      - a WRITER holds the lock iff it has the LOWEST seq of ALL children.
    """

    def __init__(self, zk: ZooKeeperEnsemble, parent: str, role: str) -> None:
        # TODO(you): validate role, open a session, create the ephemeral+
        # sequential child "<role>-", record your seq, then call reevaluate().
        raise NotImplementedError

    def reevaluate(self) -> None:
        # TODO(you): recompute self.held per the read/write rules above.
        raise NotImplementedError

    def release(self) -> None:
        # TODO(you): delete your znode if it still exists.
        raise NotImplementedError

    def crash(self) -> list[str]:
        # TODO(you): expire the session; return the deleted paths.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

class _RefRWLock:
    def __init__(self, zk: ZooKeeperEnsemble, parent: str, role: str) -> None:
        if role not in ("read", "write"):
            raise ValueError("role must be 'read' or 'write'")
        self.zk = zk
        self.parent = parent.rstrip("/")
        self.role = role
        self.session = zk.create_session()
        self.znode = zk.create(self.session, f"{self.parent}/{role}-",
                               ephemeral=True, sequential=True)
        self.my_seq = seq_of(self.znode)
        self.held = False
        self.reevaluate()

    def _children(self) -> list[tuple[int, str]]:
        # (seq, role) for every child currently under the parent
        out = []
        for name in self.zk.get_children(self.parent):
            role = "write" if name.startswith("write-") else "read"
            out.append((seq_of(name), role))
        return sorted(out)

    def reevaluate(self) -> None:
        if not self.zk.exists(self.znode):
            self.held = False
            return
        kids = self._children()
        if self.role == "read":
            # blocked only by an EARLIER writer
            earlier_writer = any(seq < self.my_seq and r == "write"
                                 for seq, r in kids)
            self.held = not earlier_writer
        else:  # write: must be globally lowest
            self.held = kids[0][0] == self.my_seq

    def release(self) -> None:
        if self.zk.exists(self.znode):
            self.zk.delete(self.session, self.znode)
            self.held = False

    def crash(self) -> list[str]:
        self.held = False
        return self.zk.expire_session(self.session)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- readers share; a later writer waits behind them ---------------------
    zk = ZooKeeperEnsemble()
    zk.create(zk.create_session(), "/rwlock")

    r1 = _RefRWLock(zk, "/rwlock", "read")
    r2 = _RefRWLock(zk, "/rwlock", "read")
    w1 = _RefRWLock(zk, "/rwlock", "write")

    # both readers hold concurrently (they came before the writer)
    assert r1.held and r2.held, "concurrent readers must both hold"
    # writer is blocked behind the readers (not globally lowest)
    assert not w1.held, "writer must wait behind earlier readers"

    # readers release -> writer becomes globally lowest -> acquires
    r1.release()
    w1.reevaluate()
    assert not w1.held, "still an earlier reader (r2) present"
    r2.release()
    w1.reevaluate()
    assert w1.held, "writer acquires once all earlier readers are gone"

    # --- a writer blocks a later reader --------------------------------------
    zk2 = ZooKeeperEnsemble()
    zk2.create(zk2.create_session(), "/rw")
    wa = _RefRWLock(zk2, "/rw", "write")
    rb = _RefRWLock(zk2, "/rw", "read")
    assert wa.held and not rb.held, "writer holds; later reader waits"
    # writer crashes -> its ephemeral znode vanishes -> reader can proceed
    wa.crash()
    rb.reevaluate()
    assert rb.held, "reader proceeds after the earlier writer's session dies"

    # --- crash-driven failover for writers -----------------------------------
    zk3 = ZooKeeperEnsemble()
    zk3.create(zk3.create_session(), "/w")
    w_first = _RefRWLock(zk3, "/w", "write")
    w_second = _RefRWLock(zk3, "/w", "write")
    assert w_first.held and not w_second.held
    w_first.crash()
    w_second.reevaluate()
    assert w_second.held, "second writer takes over after first crashes"

    print("All tests passed.")


if __name__ == "__main__":
    tests()
