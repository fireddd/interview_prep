"""
=============================================================================
CAPSTONE — Transaction & Anomaly Lab (atomicity, lost updates, locks, MVCC)
=============================================================================

Probed at: DE Shaw, Stripe, Uber, Amazon, Google — "money moves, two requests
race, what breaks and how do you stop it." This capstone ties Phase 4 together:
Day 14 (ACID / BEGIN / COMMIT / ROLLBACK / SAVEPOINT), Day 15 (isolation levels
& read anomalies), Day 16 (locking, 2PL, deadlocks), Day 16b (optimistic vs
pessimistic), Day 17 (MVCC & snapshot isolation), Day 18 (the anomaly grid &
write skew).

The dbms-track differentiator: everything below runs on REAL SQL via the stdlib
`sqlite3` module — two genuine connections to the SAME on-disk database (a file
in a `TemporaryDirectory`, because two separate `:memory:` connections do NOT
share state). So the atomicity rollback, the lost update, the two fixes, the
`BEGIN IMMEDIATE` lock, and the WAL snapshot are all things sqlite3 actually
does, asserted in front of you — not prose.

-----------------------------------------------------------------------------
WHAT IS REAL HERE vs WHAT IS MODELLED (the honesty section — read it)
-----------------------------------------------------------------------------
sqlite3 is NOT Postgres. It serializes writers: ONE writer at a time, with a
database-level lock (WAL adds concurrent readers on a snapshot). Consequences:
  - It NEVER exhibits a DIRTY READ (no txn can read another's uncommitted write).
  - It does not expose the SQL-standard isolation knobs — there is no
    `SET TRANSACTION ISOLATION LEVEL READ COMMITTED`; its `PRAGMA
    read_uncommitted` only matters in shared-cache mode. It behaves ~SERIALIZABLE.
  - Because it serializes writers, WRITE SKEW cannot be reproduced with real
    concurrent transactions here — we MODEL the interleaving to show the anomaly,
    and note that Postgres at REPEATABLE READ (snapshot isolation) genuinely
    permits it while SERIALIZABLE (SSI) rejects it.

So this file is scrupulous about the boundary:
  REAL sqlite3   : atomicity rollback, SAVEPOINT partial rollback, the lost
                   update across two connections and BOTH fixes, `BEGIN
                   IMMEDIATE` pessimistic lock (B fails fast), WAL snapshot read.
  MODELLED (labelled as a simulation): the anomaly grid as a data structure, and
                   the write-skew "two doctors on call" example — an in-process
                   interleaving that reproduces Postgres/InnoDB visibility, not
                   sqlite3 behaviour.

-----------------------------------------------------------------------------
THE ANOMALY GRID (P = permitted, . = prevented)  — Day 15 + Day 18
-----------------------------------------------------------------------------
    level             | dirty | lost   | non-repeat | phantom | write
                      | read  | update | read       | read    | skew
    ------------------+-------+--------+------------+---------+-------
    READ UNCOMMITTED  |  P    |  P     |   P        |  P      |  P
    READ COMMITTED    |  .    |  P     |   P        |  P      |  P
    REPEATABLE READ   |  .    |  .     |   .        |  P      |  P
    SNAPSHOT (SI)     |  .    |  .     |   .        |  .      |  P   <- SI gap!
    SERIALIZABLE      |  .    |  .     |   .        |  .      |  .

Two things interviewers check: (1) non-repeatable read is one ROW's value
changing; phantom is the row SET/membership of a predicate changing. (2) Snapshot
isolation prevents phantoms but STILL permits write skew — only true
SERIALIZABLE closes that last gap.
=============================================================================
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import contextmanager


# --- Real database on disk (so two connections share state) -----------------

@contextmanager
def bank_db():
    """Yield a filesystem path to a fresh accounts DB, cleaned up on exit.

    We need a FILE database (inside a TemporaryDirectory), not `:memory:`:
    two `sqlite3.connect(":memory:")` calls open two INDEPENDENT databases, so
    the concurrency we want to demonstrate would be fake. A shared file makes the
    two connections genuinely contend for the same rows and locks.
    """
    tmp = tempfile.TemporaryDirectory()
    try:
        path = os.path.join(tmp.name, "bank.db")
        conn = connect(path)
        conn.executescript(
            """
            CREATE TABLE accounts (
                id      INTEGER PRIMARY KEY,
                owner   TEXT NOT NULL,
                balance INTEGER NOT NULL CHECK (balance >= 0),  -- integer cents
                version INTEGER NOT NULL DEFAULT 0              -- for optimistic CAS
            );
            """
        )
        conn.executemany(
            "INSERT INTO accounts (id, owner, balance, version) VALUES (?,?,?,0)",
            [(1, "Ada", 100), (2, "Grace", 100)],
        )
        conn.commit()
        conn.close()
        yield path
    finally:
        tmp.cleanup()


def connect(path: str) -> sqlite3.Connection:
    """Open a connection that (a) never blocks and (b) runs exactly the SQL we
    type. `timeout=0` + `PRAGMA busy_timeout=0` mean a lock conflict raises
    `OperationalError` IMMEDIATELY instead of hanging — this is what keeps the
    pessimistic-lock demo from ever blocking. `isolation_level=None` turns off
    sqlite3's legacy implicit-BEGIN so BEGIN/COMMIT are exactly ours.
    """
    conn = sqlite3.connect(path, timeout=0, isolation_level=None)
    conn.execute("PRAGMA busy_timeout = 0")
    return conn


def balance(conn: sqlite3.Connection, acct: int) -> int:
    return conn.execute("SELECT balance FROM accounts WHERE id=?", (acct,)).fetchone()[0]


# --- Concurrency-control helpers (all REAL sqlite3) -------------------------

def deposit_atomic(conn: sqlite3.Connection, acct: int, amount: int) -> bool:
    """FIX 1: push the read-modify-write into ONE atomic statement. The engine
    reads and writes `balance` under a single row lock, so concurrent deposits
    can't lose each other. Returns True iff a row changed (guarded by balance>=0).
    """
    cur = conn.execute(
        "UPDATE accounts SET balance = balance + ? WHERE id=? AND balance + ? >= 0",
        (amount, acct, amount),
    )
    return cur.rowcount == 1


def deposit_optimistic(conn: sqlite3.Connection, acct: int, amount: int,
                       interferer=None, max_retries: int = 5) -> int:
    """FIX 2: optimistic concurrency with a `version` column + compare-and-swap
    in a BOUNDED retry loop. Read (balance, version); write only if version is
    unchanged (`WHERE version=?`); on 0 rows someone beat us -> re-read & retry.
    `interferer` (used once, on the first attempt) simulates a competing
    committer to force exactly one retry. Returns the number of retries taken.
    """
    for attempt in range(max_retries):
        bal, ver = conn.execute(
            "SELECT balance, version FROM accounts WHERE id=?", (acct,)).fetchone()
        if interferer is not None and attempt == 0:
            interferer()                     # a concurrent connection commits first
        cur = conn.execute(
            "UPDATE accounts SET balance=?, version=? WHERE id=? AND version=?",
            (bal + amount, ver + 1, acct, ver),
        )
        if cur.rowcount == 1:                # CAS won
            return attempt
    raise RuntimeError("optimistic retry budget exhausted")


# --- Demo 1: Atomicity — ROLLBACK and SAVEPOINT -----------------------------

def demo_atomicity_and_savepoint() -> None:
    print("Demo 1: atomicity — a failed txn ROLLBACKs; a SAVEPOINT rolls back part")
    with bank_db() as path:
        conn = connect(path)

        # (a) A multi-statement transfer whose 2nd leg VIOLATES a CHECK. The whole
        #     transaction must leave balances exactly as they started (all-or-nothing).
        before = (balance(conn, 1), balance(conn, 2))
        try:
            conn.execute("BEGIN")
            conn.execute("UPDATE accounts SET balance = balance - 100 WHERE id=1")  # ok -> 0
            # Overdraw account 1 below zero: CHECK(balance>=0) rejects this leg.
            conn.execute("UPDATE accounts SET balance = balance - 100 WHERE id=1")
            conn.execute("COMMIT")
            raise AssertionError("the CHECK should have fired")
        except sqlite3.IntegrityError:
            conn.execute("ROLLBACK")
        after = (balance(conn, 1), balance(conn, 2))
        print(f"  failed transfer: before={before} after={after} (unchanged)")
        assert after == before == (100, 100), "atomicity: rollback must restore prior state"

        # (b) SAVEPOINT: an OUTER txn commits, but an inner step is rolled back to a
        #     savepoint. The committed part survives; the savepoint'd part does not.
        conn.execute("BEGIN")
        conn.execute("UPDATE accounts SET balance = balance + 10 WHERE id=1")   # keep this
        conn.execute("SAVEPOINT bonus")
        conn.execute("UPDATE accounts SET balance = balance + 999 WHERE id=1")  # undo this
        conn.execute("ROLLBACK TO bonus")                                       # partial undo
        conn.execute("COMMIT")                                                  # outer commits
        final = balance(conn, 1)
        print(f"  savepoint: +10 kept, +999 rolled back -> balance={final}")
        assert final == 110, "savepoint: outer commit keeps +10, discards +999"
        conn.close()


# --- Demo 2: a REAL lost update across two connections, and two fixes -------

def demo_lost_update_and_fixes() -> None:
    print("Demo 2: a REAL lost update across two connections, then two fixes")

    # --- The anomaly: two connections each read 100, each write 150, one is lost.
    with bank_db() as path:
        a, b = connect(path), connect(path)
        ba = balance(a, 1)                       # A reads 100
        bb = balance(b, 1)                       # B reads the SAME 100 (interleaved)
        a.execute("UPDATE accounts SET balance=? WHERE id=1", (ba + 50,))  # A -> 150
        b.execute("UPDATE accounts SET balance=? WHERE id=1", (bb + 50,))  # B -> 150 (clobbers)
        lost = balance(a, 1)
        print(f"  ANOMALY: two +50 deposits, balance={lost} (want 200; one deposit LOST)")
        assert lost == 150, "read-modify-write in the app loses one update"
        a.close(); b.close()

    # --- Fix 1: atomic `SET balance = balance + ?`. Two deposits both land.
    with bank_db() as path:
        a, b = connect(path), connect(path)
        assert deposit_atomic(a, 1, 50) is True
        assert deposit_atomic(b, 1, 50) is True
        fixed = balance(a, 1)
        print(f"  FIX 1 (atomic UPDATE): balance={fixed} (correct)")
        assert fixed == 200, "atomic increment cannot lose an update"
        # It also refuses to overdraw (the CHECK-guarded predicate rejects it):
        assert deposit_atomic(a, 1, -1000) is False
        print("  FIX 1 also refuses to overdraw (rowcount 0 -> rejected)")
        a.close(); b.close()

    # --- Fix 2: optimistic version column + CAS + bounded retry loop.
    with bank_db() as path:
        a, b = connect(path), connect(path)

        def b_deposits_first():
            bal, ver = b.execute(
                "SELECT balance, version FROM accounts WHERE id=1").fetchone()
            b.execute("UPDATE accounts SET balance=?, version=? WHERE id=1 AND version=?",
                      (bal + 50, ver + 1, ver))

        retries = deposit_optimistic(a, 1, 50, interferer=b_deposits_first)
        final = balance(a, 1)
        print(f"  FIX 2 (optimistic CAS): retries={retries}, balance={final} (correct)")
        assert retries == 1, "A's first CAS must fail (stale version) and retry once"
        assert final == 200, "after the retry both deposits are applied"
        assert a.execute("SELECT version FROM accounts WHERE id=1").fetchone()[0] == 2
        a.close(); b.close()


# --- Demo 3: pessimistic lock — BEGIN IMMEDIATE, B fails FAST (never hangs) --

def demo_pessimistic_lock_fails_fast() -> None:
    print("Demo 3: pessimistic lock — BEGIN IMMEDIATE on A makes B's write fail fast")
    with bank_db() as path:
        a, b = connect(path), connect(path)     # both opened with timeout=0
        # A grabs the write lock up front (BEGIN IMMEDIATE = acquire RESERVED now,
        # the sqlite equivalent of taking the pessimistic lock before working).
        a.execute("BEGIN IMMEDIATE")
        a.execute("UPDATE accounts SET balance = balance - 10 WHERE id=1")

        # B tries to write the same DB. With busy_timeout=0 it does NOT block — it
        # raises immediately. We assert on the exception; we never wait on a lock.
        raised = ""
        try:
            b.execute("BEGIN IMMEDIATE")
            b.execute("UPDATE accounts SET balance = balance + 5 WHERE id=1")
            b.execute("COMMIT")
        except sqlite3.OperationalError as exc:
            raised = str(exc).lower()
        print(f"  B's write raised: OperationalError({raised!r})")
        assert "lock" in raised or "busy" in raised, "B must fail fast, not block"

        a.execute("COMMIT")                      # A finishes; now the DB is free
        # After A commits, B can proceed — the lock was the only thing stopping it.
        assert deposit_atomic(b, 1, 5) is True
        print(f"  after A commits, B succeeds -> balance={balance(b, 1)}")
        assert balance(b, 1) == 95               # 100 - 10 (A) + 5 (B)
        a.close(); b.close()


# --- Demo 4: WAL snapshot — a reader keeps seeing the OLD value (MVCC-ish) ---

def demo_wal_snapshot_isolation() -> None:
    print("Demo 4: WAL mode — a reader's snapshot ignores an in-flight writer")
    with bank_db() as path:
        reader, writer = connect(path), connect(path)
        assert reader.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"

        # Reader opens a read transaction: it pins a SNAPSHOT of the DB as of now.
        reader.execute("BEGIN")
        snap_before = balance(reader, 1)
        assert snap_before == 100

        # Writer changes the balance and COMMITS, entirely concurrently.
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE accounts SET balance = 500 WHERE id=1")
        writer.execute("COMMIT")

        # The reader is STILL inside its old snapshot: it sees 100, not 500. This is
        # snapshot isolation / MVCC-ish — readers don't block writers and vice versa.
        still_old = balance(reader, 1)
        print(f"  reader's snapshot still sees balance={still_old} after writer set 500")
        assert still_old == 100, "WAL snapshot: reader must not see the committed change"

        # Only a NEW read transaction picks up the new value.
        reader.execute("COMMIT")                 # end the snapshot
        fresh = balance(reader, 1)               # new implicit read txn
        print(f"  reader's NEXT transaction sees balance={fresh}")
        assert fresh == 500, "a fresh snapshot sees the committed value"
        reader.close(); writer.close()


# --- Demo 5: the anomaly grid (data structure) + a MODELLED write skew -------

# The Day-18 grid as testable data: grid[anomaly][level] is True if PERMITTED.
LEVELS = ("READ UNCOMMITTED", "READ COMMITTED", "REPEATABLE READ",
          "SNAPSHOT (SI)", "SERIALIZABLE")
ANOMALIES = ("dirty read", "lost update", "non-repeatable read",
             "phantom", "write skew")
# Permitted up to and including the strongest level that still allows it:
_MAX_LEVEL_PERMITTING = {
    "dirty read": 0,          # only READ UNCOMMITTED permits it
    "lost update": 1,         # up to READ COMMITTED
    "non-repeatable read": 1, # up to READ COMMITTED
    "phantom": 2,             # up to REPEATABLE READ (bare standard)
    "write skew": 3,          # up to SNAPSHOT ISOLATION  <- the SI gap
}
GRID = {
    anomaly: {level: (i <= _MAX_LEVEL_PERMITTING[anomaly])
              for i, level in enumerate(LEVELS)}
    for anomaly in ANOMALIES
}


def permits(anomaly: str, level: str) -> bool:
    """True iff `level` PERMITS `anomaly`. The interview-grade grid as a function."""
    return GRID[anomaly][level]


def simulate_write_skew_under_snapshot_isolation() -> int:
    """MODELLED (not sqlite3): the "two doctors on call" write skew under SNAPSHOT
    ISOLATION. sqlite3 serializes writers so it CANNOT stage this with real
    concurrent transactions; this in-process interleaving reproduces exactly how
    Postgres REPEATABLE READ (SI) behaves. Returns the on-call count after both
    txns commit. Invariant to protect: at least ONE doctor stays on call.

        Start: {Alice: on, Bob: on}  (count = 2)
        T1 (Alice): reads snapshot count=2 -> "safe to go off" -> sets Alice=off
        T2 (Bob):   reads SAME snapshot count=2 -> "safe" -> sets Bob=off
        Both writes touch DIFFERENT rows (no write-write conflict) -> both commit.
        Result: count = 0. Invariant BROKEN, though neither txn misbehaved alone.
    """
    on_call = {"Alice": True, "Bob": True}
    snapshot_count = sum(on_call.values())       # both txns read the SAME snapshot
    # T1 decides using the snapshot, T2 decides using the SAME snapshot:
    t1_ok_to_go_off = snapshot_count >= 2
    t2_ok_to_go_off = snapshot_count >= 2
    # SI detects only write-WRITE conflicts (same row); these are different rows.
    if t1_ok_to_go_off:
        on_call["Alice"] = False
    if t2_ok_to_go_off:
        on_call["Bob"] = False
    return sum(on_call.values())


def simulate_write_skew_under_serializable() -> int:
    """MODELLED: the same schedule under SERIALIZABLE (Postgres SSI, or a
    `SELECT ... FOR UPDATE` lock, or a materialized constraint). The second txn to
    commit is aborted because its read set (the on-call count) was invalidated by
    the first committer's write — a read-write dependency the serializable checker
    catches. Only ONE doctor goes off; the invariant holds.
    """
    on_call = {"Alice": True, "Bob": True}
    committed_count = sum(on_call.values())
    # T1 commits first: reads count=2 -> Alice off.
    if committed_count >= 2:
        on_call["Alice"] = False
    # T2 must re-validate against the CURRENT committed state (its read was
    # invalidated) -> reads count=1 -> NOT safe -> aborted/prevented.
    committed_count = sum(on_call.values())
    if committed_count >= 2:                      # now False -> T2 is blocked
        on_call["Bob"] = False
    return sum(on_call.values())


def demo_anomaly_grid_and_write_skew() -> None:
    print("Demo 5: the anomaly grid (data) + a MODELLED write-skew example")
    # Print the grid straight from the data structure.
    header = "  " + " " * 20 + "".join(f"{a[:9]:>11}" for a in ANOMALIES)
    print(header)
    for level in LEVELS:
        cells = "".join(f"{'P' if permits(a, level) else '.':>11}" for a in ANOMALIES)
        print(f"  {level:<20}{cells}")

    # Assert the grid's load-bearing facts (Day 15 + Day 18):
    assert permits("dirty read", "READ UNCOMMITTED")
    assert not permits("dirty read", "READ COMMITTED")            # RC kills dirty reads
    assert permits("lost update", "READ COMMITTED")
    assert not permits("lost update", "REPEATABLE READ")          # RR kills lost updates
    assert permits("phantom", "REPEATABLE READ")                  # bare-standard RR
    assert not permits("phantom", "SNAPSHOT (SI)")                # SI closes phantoms
    assert permits("write skew", "SNAPSHOT (SI)")                 # <- the SI gap
    assert not permits("write skew", "SERIALIZABLE")             # only SERIALIZABLE kills it

    # The worked write-skew example (MODELLED, clearly labelled above):
    si_result = simulate_write_skew_under_snapshot_isolation()
    ser_result = simulate_write_skew_under_serializable()
    print(f"  write skew: SNAPSHOT ISOLATION -> {si_result} doctors on call "
          f"(invariant BROKEN); SERIALIZABLE -> {ser_result} (invariant HELD)")
    assert si_result == 0, "SI permits write skew: both doctors go off call"
    assert ser_result == 1, "SERIALIZABLE prevents it: exactly one goes off"
    # This matches GRID: SI permits write skew, SERIALIZABLE prevents it.
    assert permits("write skew", "SNAPSHOT (SI)") and not permits("write skew", "SERIALIZABLE")


def main() -> None:
    demo_atomicity_and_savepoint()
    print()
    demo_lost_update_and_fixes()
    print()
    demo_pessimistic_lock_fails_fast()
    print()
    demo_wal_snapshot_isolation()
    print()
    demo_anomaly_grid_and_write_skew()
    print("\nCapstone passed: atomicity + lost update & fixes + pessimistic lock + "
          "WAL snapshot on REAL sqlite3; grid & write skew MODELLED.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Atomicity is all-or-nothing: a failed multi-statement txn ROLLBACKs to the
#   prior state, and a SAVEPOINT lets you undo one inner step while the outer
#   transaction still commits — both shown on real sqlite3.
# - A lost update is an app-side read-modify-write race across two connections
#   (both read 100, both write 150, one is lost). Kill it EITHER with one atomic
#   `SET balance = balance + ?` OR an optimistic `version` column + compare-and-
#   swap in a bounded retry loop — both verified to reach the correct 200.
# - Pessimistic locking = take the lock first: `BEGIN IMMEDIATE` on one connection
#   makes the other's write fail immediately. Open with timeout=0 / busy_timeout=0
#   and assert on the OperationalError so the check fails fast and never hangs.
# - WAL mode gives readers a consistent SNAPSHOT: a reader inside its transaction
#   keeps seeing the old value while a writer commits a new one, and sees the new
#   value only in a fresh transaction — MVCC-style, readers don't block writers.
# - The anomaly grid: weaker levels permit more anomalies. Snapshot isolation
#   prevents dirty/non-repeatable/phantom reads but STILL permits WRITE SKEW —
#   only true SERIALIZABLE closes that gap. sqlite3 serializes writers, so write
#   skew can't be staged for real here; we MODEL it and map it to Postgres SI/SSI.
# =============================================================================
