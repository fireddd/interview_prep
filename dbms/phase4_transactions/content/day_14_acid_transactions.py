"""
=============================================================================
Day 14 — ACID & Transactions (BEGIN / COMMIT / ROLLBACK / SAVEPOINT)
=============================================================================

Probed at: DE Shaw, Amazon, Stripe, Uber — anywhere money or inventory moves.

A TRANSACTION is a unit of work that either happens completely or not at all.
This lesson runs REAL SQL via Python's stdlib `sqlite3` so a ROLLBACK actually
undoes a partial change in front of you — not just in prose.

-----------------------------------------------------------------------------
ACID — DEFINED PRECISELY (memorize the one-line each)
-----------------------------------------------------------------------------
- ATOMICITY: all statements in the txn commit together or none do. A crash or
  ROLLBACK leaves the database as if the txn never started. ("All or nothing.")
- CONSISTENCY: a committed txn moves the DB from one valid state to another —
  every constraint (PK/FK/CHECK/UNIQUE) and app invariant still holds. Note:
  the DB enforces the *declared* constraints; the *app* is responsible for the
  business invariant (e.g. "balances never negative" must be a CHECK or code).
- ISOLATION: concurrent txns don't step on each other; the result is as if they
  ran in some serial order (the STRENGTH of that guarantee = the isolation
  level — Day 15). ("Concurrency without corruption.")
- DURABILITY: once COMMIT returns, the change survives a crash / power loss.
  Achieved by writing to a durable log BEFORE acknowledging (WAL, below).

    A classic bank transfer — atomic or the money is wrong:

        BEGIN
          UPDATE accounts SET balance = balance - 100 WHERE id = 1   -- debit
          UPDATE accounts SET balance = balance + 100 WHERE id = 2   -- credit
        COMMIT           <- both land, or (on failure) neither does

If the process died between the two UPDATEs and there were NO transaction, $100
would vanish. Atomicity is the guarantee that this can never be observed.

-----------------------------------------------------------------------------
BEGIN / COMMIT / ROLLBACK  and NESTED work via SAVEPOINT
-----------------------------------------------------------------------------
- BEGIN starts a txn; COMMIT makes its writes permanent; ROLLBACK discards them.
- A SAVEPOINT is a named marker INSIDE a txn. `ROLLBACK TO SAVEPOINT s` undoes
  work back to `s` without aborting the whole txn — a partial rollback. This is
  how you retry one step of a multi-step txn without losing the earlier steps.

-----------------------------------------------------------------------------
THE WAL (WRITE-AHEAD LOG) — how durability + atomicity are actually delivered
-----------------------------------------------------------------------------
Rule: write the intended change to a sequential LOG and fsync it BEFORE touching
the real data pages ("write-ahead"). Recovery replays the log:
- REDO committed txns whose pages hadn't been flushed (durability).
- UNDO uncommitted txns whose pages leaked to disk (atomicity).
The log is append-only (fast sequential I/O); the acknowledgement to the client
happens after the log fsync, which is why COMMIT survives a crash. SQLite has a
literal WAL mode (`PRAGMA journal_mode=WAL`) that also lets readers proceed
concurrently with a single writer. Postgres calls it the WAL; InnoDB has the
redo log + undo log. Same principle everywhere.

-----------------------------------------------------------------------------
PYTHON / sqlite3 GOTCHA worth saying out loud
-----------------------------------------------------------------------------
The `sqlite3` module has a legacy auto-BEGIN behavior and `isolation_level`
attribute that confuses people. We use explicit `BEGIN`/`COMMIT`/`ROLLBACK` (via
`conn.execute` and `conn.rollback()`) and set `isolation_level=None` so WHAT WE
TYPE is exactly what runs — no hidden implicit transactions.
=============================================================================
"""

import sqlite3


def build_bank_db() -> sqlite3.Connection:
    """In-memory bank DB. CHECK enforces the 'no negative balance' invariant.

    `isolation_level=None` puts pysqlite in autocommit mode so OUR explicit
    BEGIN/COMMIT/ROLLBACK statements are the only transaction control — nothing
    implicit fires behind our back.
    """
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE accounts (
            id      INTEGER PRIMARY KEY,
            owner   TEXT NOT NULL,
            balance INTEGER NOT NULL CHECK (balance >= 0)  -- consistency rule
        );
        """
    )
    conn.executemany(
        "INSERT INTO accounts (id, owner, balance) VALUES (?, ?, ?)",
        [(1, "alice", 100), (2, "bob", 100)],
    )
    return conn


def transfer(conn: sqlite3.Connection, src: int, dst: int, amount: int) -> bool:
    """Atomically move `amount` from `src` to `dst`. Returns True on commit.

    Wrapped in BEGIN/COMMIT. If the credit or the CHECK constraint fails (e.g.
    overdraft), the whole txn ROLLBACKs and NEITHER account changes — atomicity.
    This is the importable, unit-testable helper.
    """
    conn.execute("BEGIN")
    try:
        conn.execute(
            "UPDATE accounts SET balance = balance - ? WHERE id = ?", (amount, src)
        )
        conn.execute(
            "UPDATE accounts SET balance = balance + ? WHERE id = ?", (amount, dst)
        )
        conn.execute("COMMIT")
        return True
    except sqlite3.IntegrityError:
        conn.rollback()  # CHECK (balance >= 0) tripped -> undo everything
        return False


def _balances(conn: sqlite3.Connection) -> dict[int, int]:
    return {r[0]: r[1] for r in conn.execute("SELECT id, balance FROM accounts")}


def demo_atomic_commit(conn: sqlite3.Connection) -> None:
    print("Demo 1: ATOMICITY — a valid transfer commits both legs together")
    before = _balances(conn)
    ok = transfer(conn, src=1, dst=2, amount=30)
    after = _balances(conn)
    print(f"  before={before}  transfer(1->2, 30) ok={ok}  after={after}")
    assert ok and after == {1: 70, 2: 130}
    assert before[1] + before[2] == after[1] + after[2]  # money conserved


def demo_rollback_undoes_partial(conn: sqlite3.Connection) -> None:
    print("Demo 2: ROLLBACK — an overdraft aborts and undoes the partial debit")
    before = _balances(conn)
    # alice has 70; ask to send 999 -> debit makes -929, CHECK fails, txn aborts.
    ok = transfer(conn, src=1, dst=2, amount=999)
    after = _balances(conn)
    print(f"  before={before}  transfer(1->2, 999) ok={ok}  after={after}")
    assert not ok
    assert after == before, "rollback must leave BOTH accounts untouched"
    print("  -> the debit that briefly happened was rolled back; nothing changed.")


def demo_explicit_rollback(conn: sqlite3.Connection) -> None:
    print("Demo 3: explicit ROLLBACK discards uncommitted work")
    conn.execute("BEGIN")
    conn.execute("UPDATE accounts SET balance = 0 WHERE id = 1")
    mid = conn.execute("SELECT balance FROM accounts WHERE id = 1").fetchone()[0]
    conn.rollback()
    after = conn.execute("SELECT balance FROM accounts WHERE id = 1").fetchone()[0]
    print(f"  inside txn balance={mid}, after ROLLBACK balance={after}")
    assert mid == 0 and after == 70  # the write vanished on rollback


def demo_savepoint_partial_rollback(conn: sqlite3.Connection) -> None:
    print("Demo 4: SAVEPOINT — roll back ONE step without aborting the txn")
    conn.execute("BEGIN")
    conn.execute("UPDATE accounts SET balance = balance + 5 WHERE id = 2")  # keep
    conn.execute("SAVEPOINT step2")
    conn.execute("UPDATE accounts SET balance = balance + 1000 WHERE id = 2")  # oops
    conn.execute("ROLLBACK TO SAVEPOINT step2")  # undo only the +1000
    conn.execute("COMMIT")                        # the +5 still commits
    bob = conn.execute("SELECT balance FROM accounts WHERE id = 2").fetchone()[0]
    print(f"  bob after +5 (kept) and +1000 (rolled back to savepoint) = {bob}")
    assert bob == 135  # 130 + 5, the 1000 was discarded


def demo_wal_mode(conn: sqlite3.Connection) -> None:
    print("Demo 5: the WAL is real — switch journal_mode and confirm")
    # :memory: DBs report 'memory'; a WAL needs a file. Use a temp file DB.
    import os
    import tempfile

    path = os.path.join(tempfile.mkdtemp(), "wal_demo.db")
    wconn = sqlite3.connect(path, isolation_level=None)
    mode = wconn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    print(f"  PRAGMA journal_mode=WAL -> {mode!r} (write-ahead log active)")
    assert mode == "wal"
    wconn.execute("CREATE TABLE t (x INTEGER)")
    wconn.execute("INSERT INTO t VALUES (42)")  # change is logged before pages
    assert wconn.execute("SELECT x FROM t").fetchone()[0] == 42
    wconn.close()
    os.remove(path)
    print("  -> WAL = log first, then data pages; enables 1 writer + N readers.")


def main() -> None:
    conn = build_bank_db()
    demo_atomic_commit(conn)
    print()
    demo_rollback_undoes_partial(conn)
    print()
    demo_explicit_rollback(conn)
    print()
    demo_savepoint_partial_rollback(conn)
    print()
    demo_wal_mode(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - ACID: Atomicity (all-or-nothing), Consistency (constraints/invariants hold),
#   Isolation (concurrent txns don't corrupt each other), Durability (a committed
#   change survives a crash). Be able to give the one-liner for each instantly.
# - Atomicity is delivered by BEGIN/COMMIT/ROLLBACK: on failure the txn aborts and
#   even the partial writes are undone — the bank-transfer money is never wrong.
# - A SAVEPOINT is a nested marker; ROLLBACK TO SAVEPOINT undoes one step while
#   keeping earlier steps, so you can retry part of a multi-step transaction.
# - Durability comes from the WRITE-AHEAD LOG: log the change and fsync it BEFORE
#   acknowledging COMMIT, then REDO/UNDO on recovery. WAL also enables 1 writer +
#   concurrent readers (SQLite WAL mode, Postgres WAL, InnoDB redo/undo logs).
# - sqlite3 gotcha: set isolation_level=None (autocommit) and issue explicit
#   BEGIN/COMMIT so pysqlite doesn't open hidden implicit transactions for you.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Jim Gray — "The Transaction Concept: Virtues and Limitations" (VLDB 1981)
#   — the paper that framed atomicity / consistency / durability —
#   https://jimgray.azurewebsites.net/papers/theTransactionConcept.pdf
# - PostgreSQL — Write-Ahead Logging (WAL) — how logging the change before the
#   data pages delivers durability and crash recovery —
#   https://www.postgresql.org/docs/current/wal-intro.html
# - PostgreSQL — SAVEPOINT — defining a nested marker and ROLLBACK TO it for a
#   partial rollback inside a transaction —
#   https://www.postgresql.org/docs/current/sql-savepoint.html
# =============================================================================
