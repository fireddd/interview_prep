"""
Exercise — Day 17: MVCC & Snapshot Visibility

Probed at: DE Shaw, Uber, Amazon, Google, Stripe.

-----------------------------------------------------------------------------
PROBLEM (SIMULATION — models Postgres/InnoDB MVCC, not the real SQLite engine)
-----------------------------------------------------------------------------
Implement a multi-version store:
  1. `write(key, value, xid)` appends a NEW version (never overwrites) and sets
     the previous live+committed version's xmax to the writer's xid.
  2. `commit(xid)` marks that writer's versions committed.
  3. `visible(version, snap)` — the standard rule: committed AND xmin <= snap AND
     (xmax == 0 OR xmax > snap).
  4. `read(key, snap)` returns the value of the newest visible version, or None.
  5. `vacuum(live_snapshots)` reclaims versions no live snapshot can see and
     returns the count reclaimed.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. State the MVCC visibility rule (in terms of xmin, xmax, and a snapshot).
Q2. Why do readers never block writers (and vice versa) under MVCC?
Q3. What is a "dead tuple" / dead version, and what reclaims them in Postgres
    and in InnoDB?
Q4. How can a single long-running transaction cause table bloat?
Q5. Snapshot isolation prevents dirty, non-repeatable, and phantom reads — which
    anomaly does it STILL permit, proving SI is not serializable?

--- ANSWERS ---
A1. A version is visible to a snapshot `snap` iff its creator (xmin) is committed
    and xmin <= snap, AND it has not been superseded/deleted as of the snapshot:
    xmax == 0 (still live) OR xmax > snap. The reader takes the newest such version.
A2. A write creates a new version instead of overwriting, so a reader keeps
    reading the older version valid for its snapshot; neither waits on a lock.
A3. A version no longer visible to any live snapshot (superseded or deleted, with
    xmax older than the oldest live snapshot). Postgres VACUUM (autovacuum)
    reclaims them; InnoDB's purge thread cleans old undo-log versions.
A4. It holds an OLD snapshot alive, so versions superseded after it began remain
    visible-to-someone and cannot be reclaimed; they accumulate as bloat.
A5. WRITE SKEW (and more generally, it is not serializable). SI only detects
    write-write conflicts; a read-write conflict across different rows slips
    through. Only SERIALIZABLE (SSI) catches it.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Version:
    value: int
    xmin: int
    xmax: int = 0
    committed: bool = False


class MVCCStore:
    def __init__(self) -> None:
        # TODO(you): key -> list[Version]
        raise NotImplementedError

    def write(self, key: str, value: int, xid: int) -> None:
        # TODO(you): set prev live+committed version's xmax=xid; append new version
        raise NotImplementedError

    def commit(self, xid: int) -> None:
        # TODO(you): mark this writer's versions committed
        raise NotImplementedError

    def visible(self, v: Version, snap: int) -> bool:
        # TODO(you): the xmin/xmax visibility rule
        raise NotImplementedError

    def read(self, key: str, snap: int) -> int | None:
        # TODO(you): newest visible version's value, or None
        raise NotImplementedError

    def vacuum(self, live_snapshots: list[int]) -> int:
        # TODO(you): drop versions invisible to the OLDEST live snapshot; count them
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefMVCC:
    def __init__(self) -> None:
        self._chains: dict[str, list[Version]] = {}
        self._committed: set[int] = set()   # which xids have committed

    def write(self, key: str, value: int, xid: int) -> None:
        chain = self._chains.setdefault(key, [])
        for v in chain:
            if v.committed and v.xmax == 0:
                v.xmax = xid
        chain.append(Version(value, xid, 0, False))

    def commit(self, xid: int) -> None:
        self._committed.add(xid)
        for chain in self._chains.values():
            for v in chain:
                if v.xmin == xid:
                    v.committed = True

    def visible(self, v: Version, snap: int) -> bool:
        if not v.committed or v.xmin > snap:
            return False
        # A version is only "deleted as of snap" if the DELETING txn committed
        # and is <= snap. An uncommitted xmax must NOT hide the version.
        if v.xmax != 0 and v.xmax in self._committed and v.xmax <= snap:
            return False
        return True

    def read(self, key: str, snap: int) -> int | None:
        best: Version | None = None
        for v in self._chains.get(key, []):
            if self.visible(v, snap) and (best is None or v.xmin > best.xmin):
                best = v
        return None if best is None else best.value

    def vacuum(self, live_snapshots: list[int]) -> int:
        oldest = min(live_snapshots) if live_snapshots else 1 << 60
        reclaimed = 0
        for key, chain in self._chains.items():
            keep = []
            for v in chain:
                if v.committed and v.xmax != 0 and v.xmax <= oldest:
                    reclaimed += 1
                else:
                    keep.append(v)
            self._chains[key] = keep
        return reclaimed


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    s = _RefMVCC()
    # xid 1 writes x=100 and commits
    s.write("x", 100, 1); s.commit(1)
    # xid 2 writes x=200 and commits -> appends v2, supersedes v1 (v1.xmax=2)
    s.write("x", 200, 2); s.commit(2)
    chain = s._chains["x"]
    assert [(v.value, v.xmin, v.xmax) for v in chain] == [(100, 1, 2), (200, 2, 0)]

    # a reader at snap=1 sees the old version; at snap>=2 sees the new one
    assert s.read("x", snap=1) == 100
    assert s.read("x", snap=2) == 200
    assert s.read("x", snap=9) == 200

    # uncommitted version is invisible (no dirty read)
    s.write("x", 999, 3)                 # NOT committed
    assert s.read("x", snap=9) == 200    # 999 not visible

    # a long-running snapshot (snap=1) pins the dead versions: nothing reclaimable
    assert s.vacuum(live_snapshots=[1]) == 0
    # now xid 3 commits its 999, superseding v2; with only a snap=9 reader alive
    # both old versions (v1 xmax=2, v2 xmax=3) are dead and get reclaimed.
    s.commit(3)
    reclaimed = s.vacuum(live_snapshots=[9])
    assert reclaimed == 2                # v1 and v2 dropped, only v3 survives
    assert s.read("x", snap=9) == 999    # newest committed value survives

    # missing key reads as None
    assert s.read("nope", snap=9) is None


if __name__ == "__main__":
    tests()
    print("All tests passed.")
