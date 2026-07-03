"""
Exercise — Day 15: Isolation Levels & the Anomalies They Permit

Probed at: DE Shaw (the anomaly grid is a signature question), Amazon, Stripe.

-----------------------------------------------------------------------------
PROBLEM (SIMULATION — SQLite is serializable and won't show these directly)
-----------------------------------------------------------------------------
Build a tiny two-transaction store and three functions that DEMONSTRATE the
classic read anomalies, each returning True iff the anomaly was OBSERVED at the
given isolation level. Model Postgres/MySQL semantics:
  - dirty read: T1 reads T2's UNCOMMITTED write (only at READ UNCOMMITTED).
  - non-repeatable read: T1 re-reads a row T2 updated+committed (READ COMMITTED
    permits it; REPEATABLE READ freezes a per-txn snapshot and prevents it).
  - phantom read: T1 re-runs a predicate scan after T2 inserts+commits a matching
    row (permitted up to REPEATABLE READ; only SERIALIZABLE freezes the row set).
Then assemble the grid and assert it matches the SQL standard.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Precisely distinguish a NON-REPEATABLE READ from a PHANTOM READ.
Q2. Which single anomaly separates READ UNCOMMITTED from READ COMMITTED?
Q3. Why can SQLite NOT exhibit a dirty read no matter what you do?
Q4. Postgres's default isolation level is READ COMMITTED. What does its
    "REPEATABLE READ" actually implement, and does it block phantoms?
Q5. Order the four levels weakest -> strongest and give the anomaly each newly
    prevents relative to the one below it.

--- ANSWERS ---
A1. Non-repeatable read: a SPECIFIC row's VALUE changes between two reads in the
    same txn (an UPDATE committed in between). Phantom read: the SET of rows
    matching a PREDICATE changes (an INSERT/DELETE added/removed a matching row).
    Value-of-a-row vs membership-of-a-predicate.
A2. The DIRTY READ. READ UNCOMMITTED permits it; READ COMMITTED forbids reading
    any uncommitted data.
A3. SQLite uses database-level locking and is effectively serializable — a writer
    holds an exclusive lock and no other connection can read its uncommitted
    writes. There is no READ UNCOMMITTED knob to expose the dirty read.
A4. Postgres "REPEATABLE READ" is SNAPSHOT ISOLATION (MVCC). It DOES block
    phantoms (the whole snapshot is fixed), going beyond the bare SQL standard,
    which allows phantoms at REPEATABLE READ. True SERIALIZABLE adds SSI.
A5. READ UNCOMMITTED -> READ COMMITTED prevents dirty read; -> REPEATABLE READ
    additionally prevents non-repeatable read; -> SERIALIZABLE additionally
    prevents phantom read.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from enum import IntEnum


class Level(IntEnum):
    READ_UNCOMMITTED = 0
    READ_COMMITTED = 1
    REPEATABLE_READ = 2
    SERIALIZABLE = 3


def observe_dirty_read(level: Level) -> bool:
    """Return True iff a dirty read is OBSERVED at `level`."""
    # TODO(you): T2 writes uncommitted then aborts; did T1 read the doomed value?
    raise NotImplementedError


def observe_non_repeatable_read(level: Level) -> bool:
    """Return True iff T1's two reads of one row differ at `level`."""
    # TODO(you): T1 reads; T2 updates+commits; T1 reads again.
    raise NotImplementedError


def observe_phantom_read(level: Level) -> bool:
    """Return True iff T1's predicate re-scan gains a row at `level`."""
    # TODO(you): T1 scans; T2 inserts+commits a matching row; T1 re-scans.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _Store:
    def __init__(self, level: Level):
        self.level = level
        self.committed: dict[str, int] = {}
        # per-"txn" uncommitted buffers and snapshots
        self.t1_snap: dict[str, int] = {}
        self.t1_scan_frozen: dict[str, int] | None = None

    def read_committed_or_snapshot(self, key: str) -> int | None:
        if self.level >= Level.REPEATABLE_READ:
            if key not in self.t1_snap:
                self.t1_snap[key] = self.committed.get(key)  # freeze on first read
            return self.t1_snap[key]
        return self.committed.get(key)  # latest committed each time

    def scan_ge(self, threshold: int) -> list[str]:
        if self.level >= Level.SERIALIZABLE:
            if self.t1_scan_frozen is None:
                self.t1_scan_frozen = dict(self.committed)  # freeze the set once
            rows = self.t1_scan_frozen
        else:
            rows = self.committed
        return sorted(k for k, v in rows.items() if v >= threshold)


def _ref_dirty(level: Level) -> bool:
    s = _Store(level)
    s.committed["x"] = 100
    uncommitted = {"x": 999}  # T2's in-flight write
    if level == Level.READ_UNCOMMITTED:
        seen = uncommitted["x"]         # dirty peek
    else:
        seen = s.committed["x"]         # only committed visible
    # T2 aborts (uncommitted discarded); if T1 saw 999 it was a dirty read.
    return seen == 999


def _ref_non_repeatable(level: Level) -> bool:
    s = _Store(level)
    s.committed["x"] = 100
    first = s.read_committed_or_snapshot("x")
    s.committed["x"] = 200                     # T2 updates + commits
    second = s.read_committed_or_snapshot("x")
    return first != second


def _ref_phantom(level: Level) -> bool:
    s = _Store(level)
    s.committed.update({"a": 100, "b": 150})
    first = s.scan_ge(100)
    s.committed["c"] = 300                      # T2 inserts a matching row + commits
    second = s.scan_ge(100)
    return first != second


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # dirty read: only at READ UNCOMMITTED
    assert _ref_dirty(Level.READ_UNCOMMITTED) is True
    assert _ref_dirty(Level.READ_COMMITTED) is False
    assert _ref_dirty(Level.SERIALIZABLE) is False

    # non-repeatable read: permitted up to READ COMMITTED, prevented from RR
    assert _ref_non_repeatable(Level.READ_COMMITTED) is True
    assert _ref_non_repeatable(Level.REPEATABLE_READ) is False
    assert _ref_non_repeatable(Level.SERIALIZABLE) is False

    # phantom read: permitted up to REPEATABLE READ, prevented at SERIALIZABLE
    assert _ref_phantom(Level.READ_COMMITTED) is True
    assert _ref_phantom(Level.REPEATABLE_READ) is True
    assert _ref_phantom(Level.SERIALIZABLE) is False

    # the assembled grid matches the SQL standard exactly
    expected = {
        Level.READ_UNCOMMITTED: (True, True, True),
        Level.READ_COMMITTED: (False, True, True),
        Level.REPEATABLE_READ: (False, False, True),
        Level.SERIALIZABLE: (False, False, False),
    }
    for level, (d, n, p) in expected.items():
        assert _ref_dirty(level) == d, level
        assert _ref_non_repeatable(level) == n, level
        assert _ref_phantom(level) == p, level


if __name__ == "__main__":
    tests()
    print("All tests passed.")
