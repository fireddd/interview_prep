"""
=============================================================================
Day 15 — Isolation Levels & the Read Anomalies They Permit
=============================================================================

Probed at: DE Shaw (loves the anomaly grid), Amazon, Stripe, Google.

The SQL standard defines FOUR isolation levels, ranked by how much concurrency
weirdness ("anomalies") they still let you observe. Weaker = more concurrency,
more anomalies; stronger = fewer anomalies, less concurrency (more blocking).

-----------------------------------------------------------------------------
THE FOUR SQL-STANDARD ISOLATION LEVELS (weakest -> strongest)
-----------------------------------------------------------------------------
1. READ UNCOMMITTED — may read another txn's UNCOMMITTED writes.
2. READ COMMITTED    — only reads committed data, but each statement sees the
                       latest committed value (a value can change mid-txn).
3. REPEATABLE READ   — a row you read once reads the same for the whole txn.
4. SERIALIZABLE      — result is as if txns ran one-at-a-time in some order.

-----------------------------------------------------------------------------
THE ANOMALIES (get these definitions EXACTLY right — interviewers check)
-----------------------------------------------------------------------------
- DIRTY READ: T1 reads a row that T2 has WRITTEN but NOT yet committed. If T2
  rolls back, T1 read a value that never officially existed.
- NON-REPEATABLE READ: T1 reads a row; T2 UPDATEs that same row and commits;
  T1 reads the row AGAIN and gets a DIFFERENT value. (A specific row changed.)
- PHANTOM READ: T1 runs a range/predicate query; T2 INSERTs a NEW row matching
  that predicate and commits; T1 re-runs the query and sees an extra ("phantom")
  row. (The SET of matching rows grew — it's about membership, not one row.)

    The SQL-standard grid (P = anomaly Permitted, prevented = blocked):

        level              | dirty read | non-repeatable | phantom
        -------------------+------------+----------------+---------
        READ UNCOMMITTED   |     P      |       P        |    P
        READ COMMITTED     | prevented  |       P        |    P
        REPEATABLE READ    | prevented  |   prevented    |    P
        SERIALIZABLE       | prevented  |   prevented    | prevented

Non-repeatable read is about a single row's VALUE changing; phantom read is
about the row COUNT / membership of a predicate changing. That distinction is
the single most-asked follow-up on this topic.

-----------------------------------------------------------------------------
WHERE THE REAL ENGINES SIT (name-drop-worthy specifics)
-----------------------------------------------------------------------------
- Postgres default = READ COMMITTED. Its "REPEATABLE READ" is actually SNAPSHOT
  ISOLATION (MVCC) and ALSO prevents phantoms; true SERIALIZABLE adds SSI.
- MySQL/InnoDB default = REPEATABLE READ, and via next-key locking it prevents
  most phantoms too — stronger than the bare standard requires.
- Oracle only offers READ COMMITTED and SERIALIZABLE (snapshot-based).

-----------------------------------------------------------------------------
!!! CRITICAL: SQLite DOES NOT expose these knobs !!!
-----------------------------------------------------------------------------
SQLite is essentially SERIALIZABLE by design: a database-level lock means one
writer at a time (WAL mode = one writer + concurrent readers on a snapshot).
There is NO `SET TRANSACTION ISOLATION LEVEL READ COMMITTED` in SQLite. So we
CANNOT make real SQLite exhibit a dirty/non-repeatable/phantom read.

Therefore this file uses a small, clearly-labeled IN-PROCESS SIMULATION: a tiny
versioned store plus two transactions whose reads/writes we interleave BY HAND,
with a `visibility` rule per level. The simulation reproduces exactly how
Postgres/MySQL behave at each level. It is a MODEL, not the real SQLite engine.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Level(IntEnum):
    """The four SQL isolation levels, ordered weakest(0) -> strongest(3)."""
    READ_UNCOMMITTED = 0
    READ_COMMITTED = 1
    REPEATABLE_READ = 2
    SERIALIZABLE = 3


@dataclass
class Txn:
    """One transaction in the simulation: an id, its uncommitted buffer, and,
    for repeatable/serializable, a per-key SNAPSHOT captured on first read."""
    tid: int
    committed: bool = False
    aborted: bool = False
    writes: dict[str, int] = field(default_factory=dict)      # uncommitted writes
    inserts: dict[str, int] = field(default_factory=dict)     # uncommitted new rows
    snapshot: dict[str, int] = field(default_factory=dict)    # cached first-reads


class MiniStore:
    """A deliberately tiny multi-transaction store used to DEMONSTRATE anomalies.

    This is a SIMULATION of Postgres/MySQL semantics, NOT the real SQLite engine
    (SQLite is serializable and won't show these). `committed` is the durable
    state; each Txn holds its own uncommitted writes/inserts. `read()` applies
    the visibility rule for the txn's isolation level.
    """

    def __init__(self, level: Level):
        self.level = level
        self.committed: dict[str, int] = {}   # durable, committed rows
        self._next_tid = 1

    # -- durable seed data ---------------------------------------------------
    def seed(self, **rows: int) -> None:
        self.committed.update(rows)

    def begin(self) -> Txn:
        t = Txn(self._next_tid)
        self._next_tid += 1
        return t

    # -- writes (buffered until commit) --------------------------------------
    def write(self, t: Txn, key: str, value: int) -> None:
        t.writes[key] = value

    def insert(self, t: Txn, key: str, value: int) -> None:
        t.inserts[key] = value

    def commit(self, t: Txn) -> None:
        self.committed.update(t.writes)
        self.committed.update(t.inserts)
        t.committed = True

    def abort(self, t: Txn) -> None:
        t.writes.clear()
        t.inserts.clear()
        t.aborted = True

    # -- the heart: what value does txn `t` see for `key`? -------------------
    def read(self, t: Txn, key: str, other: Txn | None = None) -> int | None:
        # A txn always sees its own uncommitted writes/inserts first.
        if key in t.writes:
            return t.writes[key]
        if key in t.inserts:
            return t.inserts[key]

        if self.level == Level.READ_UNCOMMITTED and other is not None:
            # DIRTY READ: peek at another txn's UNCOMMITTED buffer.
            if key in other.writes:
                return other.writes[key]
            if key in other.inserts:
                return other.inserts[key]

        if self.level >= Level.REPEATABLE_READ:
            # Snapshot: first read of a key freezes for the txn's lifetime.
            if key not in t.snapshot:
                t.snapshot[key] = self.committed.get(key)
            return t.snapshot[key]

        # READ UNCOMMITTED (no dirty hit) and READ COMMITTED both fall through
        # to the LATEST committed value -> a later read can differ.
        return self.committed.get(key)

    # -- predicate query used to show phantoms -------------------------------
    def scan_ge(self, t: Txn, threshold: int) -> list[str]:
        """Return keys whose value >= threshold (a range predicate).

        Only SERIALIZABLE evaluates against the txn's snapshot of the committed
        SET taken on FIRST scan, so no phantom appears. REPEATABLE READ (in the
        classic lock-based standard) locks the rows it READ but not the "gap",
        so a newly-INSERTed matching row still shows up -> phantom permitted.
        (Snapshot-MVCC engines like Postgres go further and block it at RR; the
        SQL standard grid we model here does not.)
        """
        if self.level >= Level.SERIALIZABLE:
            snap_key = "__scan_snapshot__"
            if snap_key not in t.snapshot:
                # freeze the visible committed set on first scan (marker != None)
                t.snapshot[snap_key] = 1
                t._frozen_rows = dict(self.committed)  # type: ignore[attr-defined]
            rows = t._frozen_rows  # type: ignore[attr-defined]
        else:
            rows = self.committed
        return sorted(k for k, v in rows.items() if v >= threshold)


# --- Deterministic anomaly demonstrations -----------------------------------
# Each returns a bool: True if the anomaly WAS observed at the given level.

def demonstrate_dirty_read(level: Level) -> bool:
    """T2 writes (uncommitted) then rolls back; did T1 read the phantom value?"""
    store = MiniStore(level)
    store.seed(x=100)
    t1, t2 = store.begin(), store.begin()
    store.write(t2, "x", 999)             # T2's UNCOMMITTED write
    seen = store.read(t1, "x", other=t2)  # T1 reads while T2 in-flight
    store.abort(t2)                       # T2 rolls back -> 999 never existed
    dirty = seen == 999
    return dirty


def demonstrate_non_repeatable_read(level: Level) -> bool:
    """T1 reads x, T2 updates+commits x, T1 reads x again. Did it change?"""
    store = MiniStore(level)
    store.seed(x=100)
    t1, t2 = store.begin(), store.begin()
    first = store.read(t1, "x")           # T1's first read
    store.write(t2, "x", 200)
    store.commit(t2)                      # T2 commits a new value
    second = store.read(t1, "x")          # T1's second read
    return first != second


def demonstrate_phantom_read(level: Level) -> bool:
    """T1 scans (val>=100), T2 inserts a new matching row+commits, T1 re-scans."""
    store = MiniStore(level)
    store.seed(a=100, b=150)
    t1, t2 = store.begin(), store.begin()
    first = store.scan_ge(t1, 100)        # ['a', 'b']
    store.insert(t2, "c", 300)            # brand-new row matching the predicate
    store.commit(t2)
    second = store.scan_ge(t1, 100)       # phantom 'c' appears if level too weak
    return first != second


# --- Demos with asserts ------------------------------------------------------

def demo_dirty_read() -> None:
    print("Demo 1: DIRTY READ — reading another txn's uncommitted write")
    assert demonstrate_dirty_read(Level.READ_UNCOMMITTED) is True
    assert demonstrate_dirty_read(Level.READ_COMMITTED) is False
    print("  READ UNCOMMITTED: T1 saw 999 that T2 later rolled back -> DIRTY")
    print("  READ COMMITTED  : T1 saw the committed 100 -> prevented")


def demo_non_repeatable_read() -> None:
    print("Demo 2: NON-REPEATABLE READ — same row, two reads, different values")
    assert demonstrate_non_repeatable_read(Level.READ_COMMITTED) is True
    assert demonstrate_non_repeatable_read(Level.REPEATABLE_READ) is False
    print("  READ COMMITTED : re-read of x flipped 100 -> 200 -> anomaly")
    print("  REPEATABLE READ: snapshot froze x at 100 for the txn -> prevented")


def demo_phantom_read() -> None:
    print("Demo 3: PHANTOM READ — a predicate's row SET grows between scans")
    assert demonstrate_phantom_read(Level.READ_COMMITTED) is True
    assert demonstrate_phantom_read(Level.SERIALIZABLE) is False
    print("  READ COMMITTED: re-scan gained new row 'c' -> phantom")
    print("  SERIALIZABLE  : scan snapshot fixed the row set -> prevented")


def demo_full_grid() -> None:
    print("Demo 4: the whole grid computed by the SIMULATION (P=permitted)")
    anomalies = [
        ("dirty", demonstrate_dirty_read),
        ("non-repeat", demonstrate_non_repeatable_read),
        ("phantom", demonstrate_phantom_read),
    ]
    header = f"  {'level':<18}" + "".join(f"{name:>12}" for name, _ in anomalies)
    print(header)
    expected = {
        Level.READ_UNCOMMITTED: [True, True, True],
        Level.READ_COMMITTED: [False, True, True],
        Level.REPEATABLE_READ: [False, False, True],
        Level.SERIALIZABLE: [False, False, False],
    }
    for level in Level:
        cells = []
        for i, (_, fn) in enumerate(anomalies):
            got = fn(level)
            assert got == expected[level][i], (level, i, got)
            cells.append("P" if got else "prevented")
        print(f"  {level.name:<18}" + "".join(f"{c:>12}" for c in cells))
    print("  (This models Postgres/MySQL. SQLite itself is serializable.)")


def main() -> None:
    demo_dirty_read()
    print()
    demo_non_repeatable_read()
    print()
    demo_phantom_read()
    print()
    demo_full_grid()
    print("\nAll demos ran (in-process SIMULATION of SQL isolation semantics).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Four levels, weakest to strongest: READ UNCOMMITTED, READ COMMITTED,
#   REPEATABLE READ, SERIALIZABLE. Weaker = more concurrency + more anomalies.
# - DIRTY READ = read of uncommitted data; NON-REPEATABLE READ = a single row's
#   value changes between two reads; PHANTOM READ = the SET of rows matching a
#   predicate changes (a new row appears). Value-change vs set-change is THE
#   distinction interviewers probe.
# - The grid: READ UNCOMMITTED permits all three; READ COMMITTED stops dirty;
#   REPEATABLE READ also stops non-repeatable; SERIALIZABLE stops all three.
# - Real defaults to name-drop: Postgres = READ COMMITTED (its RR is snapshot
#   isolation and also blocks phantoms); InnoDB = REPEATABLE READ with next-key
#   locking that blocks phantoms too. Standards are a floor, engines exceed them.
# - SQLite has NO isolation knob — it is serializable (DB-level lock; WAL = one
#   writer + snapshot readers). We SIMULATED the anomalies in-process to show how
#   Postgres/MySQL behave; do not claim SQLite reproduces them.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Berenson, Bernstein, Gray, Melton & O'Neil, "A Critique of ANSI SQL
#   Isolation Levels" (1995, SIGMOD) — the paper that defined snapshot isolation
#   and the exact anomaly taxonomy this lesson drills —
#   https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/tr-95-51.pdf
# - PostgreSQL manual — "Transaction Isolation" — the precise behaviour of each
#   level with worked anomaly examples —
#   https://www.postgresql.org/docs/current/transaction-iso.html
# - Cahill, Röhm & Fekete, "Serializable Isolation for Snapshot Databases"
#   (2008) — how Postgres actually implements SERIALIZABLE (SSI) —
#   https://arxiv.org/pdf/1208.4179
# =============================================================================
