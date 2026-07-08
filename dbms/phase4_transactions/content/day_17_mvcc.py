"""
=============================================================================
Day 17 — MVCC & Snapshot Isolation (readers don't block writers)
=============================================================================

Probed at: DE Shaw, Uber, Amazon, Google, Stripe — "how does Postgres avoid
readers blocking writers?"

Locking (Day 16) makes readers and writers fight. MULTI-VERSION CONCURRENCY
CONTROL (MVCC) removes the fight: instead of overwriting a row, a write creates
a NEW VERSION. A reader sees the version that was committed as of its SNAPSHOT,
so it never has to wait for a writer and a writer never has to wait for readers.

SQLite's WAL mode gives readers a consistent snapshot too, but does not keep a
per-row version chain the way Postgres/InnoDB do. This lesson is a small,
clearly-labeled IN-PROCESS SIMULATION of an MVCC version store — a MODEL of
Postgres/InnoDB visibility, not the real SQLite engine.

-----------------------------------------------------------------------------
THE VERSION CHAIN
-----------------------------------------------------------------------------
Each logical row is a chain of versions, each stamped with the txn that created
it (xmin) and the txn that deleted/superseded it (xmax). A transaction reads at
a snapshot = a transaction id `snap`; a version is VISIBLE to it iff:

    xmin is COMMITTED and xmin <= snap        (created by/before my snapshot)
    AND (xmax is 0/uncommitted OR xmax > snap) (not yet deleted as of snapshot)

        row 'x':   [v1 xmin=1 xmax=5] -> [v2 xmin=5 xmax=0]
                        ^ value=100          ^ value=200 (current)
        A reader with snap=3 sees v1 (100); a reader with snap=9 sees v2 (200).

Readers pick the newest version that satisfies the rule. No locks, no blocking.

-----------------------------------------------------------------------------
SNAPSHOT ISOLATION (SI)
-----------------------------------------------------------------------------
Every statement/txn runs against a consistent snapshot taken at its start. SI
prevents dirty reads, non-repeatable reads, and (in MVCC engines) phantoms —
without read locks. But SI is NOT fully serializable: it permits WRITE SKEW
(Day 18). Postgres "REPEATABLE READ" is SI; "SERIALIZABLE" adds SSI on top.

-----------------------------------------------------------------------------
THE COST: GARBAGE (dead versions) and VACUUM / GC
-----------------------------------------------------------------------------
Old versions no longer visible to ANY live snapshot are dead tuples. They waste
space and slow scans ("bloat"). A background GARBAGE COLLECTOR reclaims them:
Postgres calls it VACUUM (autovacuum), InnoDB has the purge thread cleaning up
old undo-log versions. A long-running transaction holds an old snapshot alive
and blocks reclamation — a classic production incident ("why is my table bloated?
someone left a transaction open").
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Version:
    """One version of a row. xmin = creating txn id; xmax = deleting/superseding
    txn id (0 = still live). `committed` flips true when the creator commits."""
    value: int
    xmin: int
    xmax: int = 0
    committed: bool = False


class MVCCStore:
    """A tiny multi-version store: DEMONSTRATES snapshot visibility.

    SIMULATION ONLY — models Postgres/InnoDB MVCC. Real SQLite gives snapshot
    reads (WAL) but not this per-row version chain. Each key maps to a list of
    Versions (append-only). A read at snapshot `snap` returns the newest version
    visible under the standard xmin/xmax rule.
    """

    def __init__(self) -> None:
        self._chains: dict[str, list[Version]] = {}
        self._clock = 0  # monotonically increasing txn-id source
        self._committed: set[int] = set()  # which xids have committed

    def begin(self) -> int:
        """Start a txn; its id doubles as its snapshot (sees txns with id < it)."""
        self._clock += 1
        return self._clock

    def snapshot(self) -> int:
        """A read-only snapshot marker = current highest started/assigned txn id."""
        return self._clock

    # -- writes create a NEW version (never overwrite) -----------------------
    def write(self, key: str, value: int, xid: int) -> None:
        chain = self._chains.setdefault(key, [])
        # supersede the current live+committed version (set its xmax)
        for v in chain:
            if v.committed and v.xmax == 0:
                v.xmax = xid
        chain.append(Version(value=value, xmin=xid, xmax=0, committed=False))

    def commit(self, xid: int) -> None:
        self._committed.add(xid)
        for chain in self._chains.values():
            for v in chain:
                if v.xmin == xid:
                    v.committed = True

    # -- the visibility rule -------------------------------------------------
    def visible(self, v: Version, snap: int) -> bool:
        """Standard MVCC visibility: created-and-committed by my snapshot, and
        not yet superseded (by a COMMITTED deleter) as of my snapshot."""
        if not v.committed or v.xmin > snap:
            return False
        # xmax only hides the version if the DELETING txn committed and is <= snap;
        # an in-flight (uncommitted) supersede must not hide it.
        if v.xmax != 0 and v.xmax in self._committed and v.xmax <= snap:
            return False
        return True

    def read(self, key: str, snap: int) -> int | None:
        """Newest version of `key` visible at snapshot `snap` (no locks/blocking)."""
        chain = self._chains.get(key, [])
        best: Version | None = None
        for v in chain:
            if self.visible(v, snap) and (best is None or v.xmin > best.xmin):
                best = v
        return None if best is None else best.value

    # -- GC: reclaim versions invisible to every live snapshot ---------------
    def dead_versions(self, live_snapshots: list[int]) -> int:
        """Count versions no live snapshot can see (VACUUM would reclaim these)."""
        oldest = min(live_snapshots) if live_snapshots else self._clock
        dead = 0
        for chain in self._chains.values():
            for v in chain:
                # Dead = superseded by a COMMITTED deleter that the oldest live
                # snapshot can no longer avoid seeing.
                if (v.committed and v.xmax != 0 and v.xmax in self._committed
                        and v.xmax <= oldest):
                    dead += 1
        return dead

    def vacuum(self, live_snapshots: list[int]) -> int:
        """Physically drop dead versions; return how many were reclaimed."""
        oldest = min(live_snapshots) if live_snapshots else self._clock
        reclaimed = 0
        for key, chain in self._chains.items():
            keep = []
            for v in chain:
                if (v.committed and v.xmax != 0 and v.xmax in self._committed
                        and v.xmax <= oldest):
                    reclaimed += 1
                else:
                    keep.append(v)
            self._chains[key] = keep
        return reclaimed


def demo_version_chain() -> None:
    print("Demo 1: a write creates a NEW version; the old one is superseded")
    store = MVCCStore()
    t1 = store.begin()
    store.write("x", 100, t1)
    store.commit(t1)
    t2 = store.begin()
    store.write("x", 200, t2)   # does NOT overwrite v1; appends v2, sets v1.xmax
    store.commit(t2)
    chain = store._chains["x"]
    print(f"  chain for 'x': {[(v.value, v.xmin, v.xmax) for v in chain]}")
    assert [v.value for v in chain] == [100, 200]
    assert chain[0].xmax == t2 and chain[1].xmax == 0  # v1 superseded, v2 live


def demo_snapshot_read() -> None:
    print("Demo 2: readers see their snapshot's version — writers never block them")
    store = MVCCStore()
    t1 = store.begin(); store.write("x", 100, t1); store.commit(t1)
    old_snap = store.snapshot()          # snapshot BEFORE the next write commits
    t2 = store.begin(); store.write("x", 200, t2); store.commit(t2)
    new_snap = store.snapshot()
    old_val = store.read("x", old_snap)  # still sees 100 (consistent snapshot)
    new_val = store.read("x", new_snap)  # sees 200
    print(f"  reader@snap{old_snap} sees {old_val};  reader@snap{new_snap} sees {new_val}")
    assert old_val == 100 and new_val == 200


def demo_no_dirty_read() -> None:
    print("Demo 3: an UNCOMMITTED version is invisible to snapshots (no dirty read)")
    store = MVCCStore()
    t1 = store.begin(); store.write("x", 100, t1); store.commit(t1)
    reader_snap = store.snapshot()
    t2 = store.begin(); store.write("x", 999, t2)   # NOT committed
    seen = store.read("x", reader_snap)
    print(f"  T2 wrote 999 (uncommitted); reader still sees {seen}")
    assert seen == 100  # uncommitted 999 fails the visibility rule


def demo_vacuum_gc() -> None:
    print("Demo 4: VACUUM/GC reclaims dead versions — unless a snapshot pins them")
    store = MVCCStore()
    t1 = store.begin(); store.write("x", 1, t1); store.commit(t1)
    t2 = store.begin(); store.write("x", 2, t2); store.commit(t2)  # v1 now dead-ish
    # A long-running reader holding the OLD snapshot pins v1 alive.
    long_reader = 1
    assert store.dead_versions(live_snapshots=[long_reader]) == 0
    print("  long-running txn holds snap=1 -> 0 versions reclaimable (bloat!)")
    # Once that reader is gone, v1 is unreachable and gets reclaimed.
    reclaimed = store.vacuum(live_snapshots=[store.snapshot()])
    print(f"  after the reader finishes, VACUUM reclaimed {reclaimed} dead version(s)")
    assert reclaimed == 1
    assert store.read("x", store.snapshot()) == 2  # current value intact


def main() -> None:
    demo_version_chain()
    print()
    demo_snapshot_read()
    print()
    demo_no_dirty_read()
    print()
    demo_vacuum_gc()
    print("\nAll demos ran (in-process SIMULATION of MVCC visibility).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - MVCC keeps MULTIPLE VERSIONS of each row instead of overwriting. A write
#   appends a new version; a reader sees the version committed as of its snapshot.
#   Result: readers never block writers and writers never block readers.
# - Visibility rule: a version is visible iff its creator (xmin) committed at or
#   before my snapshot AND it wasn't superseded/deleted (xmax) as of my snapshot.
#   Readers pick the newest version satisfying this.
# - SNAPSHOT ISOLATION (Postgres "REPEATABLE READ", InnoDB default) uses MVCC to
#   kill dirty/non-repeatable/phantom reads without read locks — but it still
#   allows WRITE SKEW, so SI is NOT fully serializable (Day 18).
# - The cost is dead versions (bloat). VACUUM (Postgres autovacuum) / InnoDB's
#   purge thread reclaims versions no live snapshot can see.
# - A long-running transaction holds an old snapshot alive and BLOCKS GC — the
#   classic "an idle-in-transaction connection bloated the table" incident.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Egor Rogov, "MVCC in PostgreSQL — 1. Isolation" — xmin/xmax tuple headers
#   and how row visibility is decided; the best deep dive on this exists —
#   https://postgrespro.com/blog/pgsql/5967856
# - Rogov, "MVCC in PostgreSQL — 4. Snapshots" — how a consistent read snapshot
#   is assembled from tuple versions — https://postgrespro.com/blog/pgsql/5967899
# - CMU 15-445 — "Multi-Version Concurrency Control" lecture notes — version
#   storage, garbage collection, MVCC vs 2PL —
#   https://15445.courses.cs.cmu.edu/spring2025/notes/19-multiversioning.pdf
# - PostgreSQL manual — "Concurrency Control / MVCC" (the reference) —
#   https://www.postgresql.org/docs/current/mvcc.html
# =============================================================================
