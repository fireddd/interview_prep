"""
Exercise — Day 15: Consensus, Replication & Quorums

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build an N-replica leaderless quorum store and PROVE the R+W>N inequality by
making a read go stale when the quorums are allowed to be disjoint, and fresh
when they must overlap. Deterministic subset reads/writes make it reproducible.

Fill in the stubs. A `tests()` asserts the reference. Stdlib only, in-process
simulation (replicas are objects; "down" just refuses to answer).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. State the quorum inequality and PROVE (informally) why it prevents stale
    reads.
Q2. N=5. Give (R, W) for: (a) fastest possible reads, (b) fastest possible
    writes, (c) a balanced default. What does each cost?
Q3. Does R+W>N give you LINEARIZABILITY? If not, name one thing it still doesn't
    handle.
Q4. In Raft, how many nodes must acknowledge a log entry before it's committed,
    and why does that make split-brain impossible?
Q5. Why is "majorities always overlap" the same idea behind both leaderless
    quorum reads and Raft leader election?

--- ANSWERS ---
A1. R + W > N. A write is acked by W replicas; a read gathers R replicas. If
    R + W > N then by pigeonhole the two sets share at least one replica, and
    that replica holds the latest version — the read returns the max version it
    sees, so it can't miss the write. If R + W <= N the sets can be disjoint and
    the read may see only stale replicas.
A2. (a) Fast reads: R=1, W=5 (every write must ack -> slow, fragile writes).
    (b) Fast writes: W=1, R=5 (slow reads, and a single-replica write can be
    lost if that node dies before replicating). (c) Balanced: R=W=3 (majority),
    R+W=6>5 -> overlap, moderate latency both ways. W=3>N/2 also totally orders
    writes so there's a single 'latest'.
A3. No. R+W>N bounds STALENESS (you see the latest COMPLETED write) but not
    linearizability: concurrent writes can produce conflicting versions,
    last-write-wins by wall clock can lose data under clock skew, and without
    read-repair replicas stay divergent. Linearizability needs consensus.
A4. A MAJORITY (floor(N/2)+1). Two majorities of the same cluster must share a
    node, so two would-be leaders can't both get one — at most one leader per
    term — and a committed entry (on a majority) is guaranteed to survive on any
    future majority. No split-brain, no lost commit.
A5. Both rely on the fact that any two majority-sized subsets of N nodes
    intersect. Leaderless: the read quorum overlaps the write quorum. Raft: the
    election quorum overlaps the previous commit quorum, so a new leader always
    has all committed entries.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from typing import Optional


class Replica:
    def __init__(self, name: str):
        # TODO(you): name, up flag, dict key -> (version, value)
        raise NotImplementedError

    def write(self, key: str, version: int, value: object) -> bool:
        # TODO(you): if down return False; store only if version is newer; ack True
        raise NotImplementedError

    def read(self, key: str) -> Optional[tuple[int, object]]:
        # TODO(you): if down return None; else return (version, value) or None
        raise NotImplementedError


class QuorumStore:
    def __init__(self, n: int, r: int, w: int):
        # TODO(you): validate 1<=R<=N and 1<=W<=N; build N replicas; version=0
        raise NotImplementedError

    def overlap_guaranteed(self) -> bool:
        # TODO(you): return R + W > N
        raise NotImplementedError

    def write_to_subset(self, key: str, value: object,
                        indices: list[int]) -> int:
        # TODO(you): bump version; write to exactly those replicas; return version
        raise NotImplementedError

    def read_from_subset(self, key: str,
                         indices: list[int]) -> Optional[object]:
        # TODO(you): gather from those replicas; if fewer than R respond, return
        # None; else return the value with the HIGHEST version.
        raise NotImplementedError


def quorum_read_is_fresh(n: int, r: int, w: int) -> bool:
    # TODO(you): the whole exam answer in one line
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefReplica:
    def __init__(self, name: str):
        self.name = name
        self.up = True
        self._data: dict[str, tuple[int, object]] = {}

    def write(self, key: str, version: int, value: object) -> bool:
        if not self.up:
            return False
        cur = self._data.get(key)
        if cur is None or version > cur[0]:
            self._data[key] = (version, value)
        return True

    def read(self, key: str) -> Optional[tuple[int, object]]:
        if not self.up:
            return None
        return self._data.get(key)


class _RefStore:
    def __init__(self, n: int, r: int, w: int):
        if not (1 <= r <= n and 1 <= w <= n):
            raise ValueError("need 1<=R<=N and 1<=W<=N")
        self.n, self.r, self.w = n, r, w
        self.replicas = [_RefReplica(f"R{i}") for i in range(n)]
        self._version = 0

    def overlap_guaranteed(self) -> bool:
        return self.r + self.w > self.n

    def write_to_subset(self, key, value, indices) -> int:
        self._version += 1
        for i in indices:
            self.replicas[i].write(key, self._version, value)
        return self._version

    def read_from_subset(self, key, indices) -> Optional[object]:
        resps = [self.replicas[i].read(key) for i in indices]
        resps = [x for x in resps if x is not None]
        if len(resps) < self.r:
            return None
        return max(resps, key=lambda vv: vv[0])[1]


def _ref_fresh(n: int, r: int, w: int) -> bool:
    return r + w > n


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # R+W>N: read set forced to overlap the write set -> sees latest.
    s = _RefStore(n=3, r=2, w=2)
    assert s.overlap_guaranteed()
    s.write_to_subset("k", "v1", [0, 1, 2])
    s.write_to_subset("k", "v2", [0, 1])          # newer, only on {0,1}
    assert s.read_from_subset("k", [1, 2]) == "v2"  # overlap at replica 1

    # R+W<=N: disjoint sets allowed -> stale read.
    s2 = _RefStore(n=3, r=1, w=1)
    assert not s2.overlap_guaranteed()
    s2.write_to_subset("k", "v1", [0, 1, 2])
    s2.write_to_subset("k", "v2", [0])            # newer, only on replica 0
    assert s2.read_from_subset("k", [2]) == "v1"  # disjoint -> stale

    # Read quorum not met -> None.
    assert s.read_from_subset("k", [1]) is None   # only 1 responded, R=2

    # Helper agrees.
    assert _ref_fresh(3, 2, 2) is True
    assert _ref_fresh(3, 1, 1) is False
    assert _ref_fresh(5, 3, 3) is True

    # Validation.
    raised = False
    try:
        _RefStore(n=3, r=0, w=2)
    except ValueError:
        raised = True
    assert raised

    print("All tests passed.")


if __name__ == "__main__":
    tests()
