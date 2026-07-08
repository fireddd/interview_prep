"""
=============================================================================
Day 16b — Optimistic vs Pessimistic Concurrency Control
=============================================================================

Probed at: DE Shaw, Uber, Amazon, Stripe, Google — and basically every backend
loop that touches a database. "Two requests update the same row at the same time.
How do you stop one from clobbering the other — and would you use a lock or a
version check?" That is the OPTIMISTIC-vs-PESSIMISTIC decision, and it's one of
the most common concurrency questions in product-backend interviews.

Day 15 named the LOST UPDATE anomaly; Day 16 built the pessimistic LOCK MACHINERY
(2PL, shared/exclusive locks, deadlocks); Day 17 covers MVCC. THIS day is the
APPLICATION-LEVEL decision that sits on top: given a read-modify-write race, do you
LOCK THE ROW first (pessimistic) or DETECT the conflict at write time and RETRY
(optimistic)?

The OPTIMISTIC version-column pattern runs on REAL `sqlite3` here — it's just an
`UPDATE ... WHERE id=? AND version=?` and a check of `rowcount`. The PESSIMISTIC
`SELECT ... FOR UPDATE` row lock is a CLEARLY-LABELED IN-PROCESS SIMULATION
(SQLite has only coarse database-level locking and rejects `FOR UPDATE`), mapped
explicitly to what Postgres/MySQL do.

-----------------------------------------------------------------------------
THE PROBLEM BOTH SOLVE: the LOST UPDATE
-----------------------------------------------------------------------------
Two clients do read-modify-write on the same row:

    T1: read balance=100 ---------------> compute 100+50 --> WRITE 150
    T2:      read balance=100 --> compute 100+50 --> WRITE 150
                                                     ^ T2 clobbers T1; +50 lost.
    Correct answer is 200; naive read-modify-write gives 150. A LOST UPDATE.

Both strategies below make the final balance 200. They differ in HOW.

-----------------------------------------------------------------------------
PESSIMISTIC: assume conflict — LOCK FIRST, then work
-----------------------------------------------------------------------------
"Someone probably WILL touch this row, so I'll take the lock up front and make
everyone else wait." In SQL:

    BEGIN;
    SELECT balance FROM accounts WHERE id=1 FOR UPDATE;  -- X-lock the row; others WAIT
    -- ... compute ...
    UPDATE accounts SET balance=150 WHERE id=1;
    COMMIT;                                              -- lock released here

T2's `SELECT ... FOR UPDATE` BLOCKS until T1 commits, then reads the fresh 150 and
writes 200. No update is lost because the conflict is PREVENTED — the two txns are
serialized by the lock. Cost: held locks, reduced concurrency, DEADLOCK risk
(Day 16), and you must hold a transaction open for the whole critical section
(bad across user "think time" / a stateless HTTP request).

-----------------------------------------------------------------------------
OPTIMISTIC: assume NO conflict — work, then DETECT at write time
-----------------------------------------------------------------------------
"Conflicts are rare, so I won't lock. I'll remember the VERSION I read, and at
write time only succeed if nobody changed it since." Add a `version` (or a
timestamp) column and compare-and-swap:

    -- read
    SELECT balance, version FROM accounts WHERE id=1;      -- balance=100, version=7
    -- ... compute new balance = 150 ...
    -- write ONLY if version is still what we read:
    UPDATE accounts SET balance=150, version=8
      WHERE id=1 AND version=7;                            -- affects 1 row -> success
    -- if 0 rows affected -> someone else committed first -> CONFLICT -> re-read & RETRY

This is the JPA/Hibernate `@Version` pattern, Django/Rails "optimistic locking",
DynamoDB conditional writes, etcd/ZooKeeper versioned writes (infra Day 08/09),
the Phase 5 inventory CAS, the Iceberg optimistic commit (Day 36), and the
in-memory thread-safe version in `lld` Day 88 (same decision, real threads). No
locks are held; the loser just retries. Cost: wasted work on conflict + retry
logic, and it DEGRADES under high contention (retries pile up / starvation).

-----------------------------------------------------------------------------
WHICH ONE? (the answer they're listening for)
-----------------------------------------------------------------------------
  PESSIMISTIC when:                      OPTIMISTIC when:
  - HIGH contention (conflicts common)   - LOW contention (conflicts rare)
  - retry is expensive/side-effecting    - retry is cheap & idempotent
  - long critical section you must guard  - short read-modify-write
  - you can hold a txn open              - STATELESS services / HTTP request-
                                            response (can't hold a DB txn across
                                            user think-time) -> version column
  - "prevent the conflict"               - "detect the conflict, retry"

Rule of thumb: web/REST/CRUD with rare collisions -> OPTIMISTIC version column.
Hot rows, queues, seat/stock decrement under heavy contention, or when a retry
storm is unacceptable -> PESSIMISTIC `SELECT ... FOR UPDATE`. (Or sidestep both
with a single atomic statement: `UPDATE ... SET stock=stock-1 WHERE stock>0` —
Phase 5.)

Relation to isolation levels: SERIALIZABLE via strict 2PL is the pessimistic
engine-level implementation; SERIALIZABLE SNAPSHOT ISOLATION (Postgres SSI) and
MVCC are optimistic-flavored (detect at commit, abort the loser). This day is the
same idea expressed by the APPLICATION with an explicit version column.
=============================================================================
"""

from __future__ import annotations

import sqlite3


# =============================================================================
# Shared setup — a real sqlite accounts table with a VERSION column.
# =============================================================================

def build_accounts_db() -> sqlite3.Connection:
    """accounts(id, balance, version). The `version` column is what makes the
    OPTIMISTIC compare-and-swap possible in real SQL."""
    conn = sqlite3.connect(":memory:")
    conn.execute("""
        CREATE TABLE accounts (
            id      INTEGER PRIMARY KEY,
            balance INTEGER NOT NULL,
            version INTEGER NOT NULL DEFAULT 0 )""")
    conn.execute("INSERT INTO accounts VALUES (1, 100, 0)")
    conn.commit()
    return conn


def read_account(conn: sqlite3.Connection, acct: int) -> tuple[int, int]:
    """Return (balance, version) for an account — the read half of read-modify-write."""
    return conn.execute(
        "SELECT balance, version FROM accounts WHERE id=?", (acct,)).fetchone()


# =============================================================================
# 1. THE ANOMALY — naive read-modify-write loses an update (real SQL)
# =============================================================================

def naive_deposit(conn: sqlite3.Connection, acct: int, amount: int,
                  balance_seen: int) -> None:
    """Write back a value computed from a STALE read (no lock, no version check).
    `balance_seen` is what this client read earlier — the bug is trusting it."""
    conn.execute("UPDATE accounts SET balance=? WHERE id=?",
                 (balance_seen + amount, acct))
    conn.commit()


def demo_lost_update() -> None:
    print("Demo 1: the LOST UPDATE both strategies exist to stop")
    conn = build_accounts_db()
    # Two clients both read 100 (interleaved), both add 50, both write back.
    b1, _ = read_account(conn, 1)          # T1 reads 100
    b2, _ = read_account(conn, 1)          # T2 reads 100 (before T1 wrote)
    naive_deposit(conn, 1, 50, b1)         # T1 writes 150
    naive_deposit(conn, 1, 50, b2)         # T2 writes 150 (clobbers T1's +50)
    final, _ = read_account(conn, 1)
    print(f"  two +50 deposits on balance 100 -> final={final} (should be 200)")
    assert final == 150                    # one deposit vanished
    conn.close()
    print("  [ok] naive read-modify-write LOSES an update under interleaving")


# =============================================================================
# 2. OPTIMISTIC concurrency — version-column compare-and-swap (REAL sqlite)
# =============================================================================

def optimistic_write(conn: sqlite3.Connection, acct: int, new_balance: int,
                     expected_version: int) -> bool:
    """CAS write: update ONLY if the row's version still equals what we read.
    Returns True if it applied (1 row), False if someone else won the race (0 rows).

    This is real SQL — the whole optimistic pattern is this WHERE clause + rowcount."""
    cur = conn.execute(
        "UPDATE accounts SET balance=?, version=version+1 "
        "WHERE id=? AND version=?",
        (new_balance, acct, expected_version))
    conn.commit()
    return cur.rowcount == 1               # 0 rows -> version moved -> conflict


def optimistic_deposit_with_retry(conn: sqlite3.Connection, acct: int,
                                  amount: int, other_writer=None,
                                  max_retries: int = 5) -> int:
    """Full optimistic loop: read (balance, version) -> compute -> CAS -> on
    conflict, RE-READ and retry. `other_writer` (optional) fires once, after our
    first read, to force exactly one conflict for the demo. Returns retry count."""
    fired = False
    for attempt in range(max_retries):
        balance, version = read_account(conn, acct)
        if other_writer is not None and not fired:
            other_writer()                # a concurrent committer sneaks in here
            fired = True
        if optimistic_write(conn, acct, balance + amount, version):
            return attempt                # success; attempt==0 means no conflict
    raise RuntimeError("optimistic write kept losing — contention too high")


def demo_optimistic() -> None:
    print("\nDemo 2: OPTIMISTIC — detect the conflict via version, then retry (real SQL)")
    conn = build_accounts_db()

    def interfering_deposit():
        # A concurrent client commits +50 right after our first read -> bumps version.
        b, v = read_account(conn, 1)
        optimistic_write(conn, 1, b + 50, v)

    # Our deposit reads version 0, but the interferer commits first (version -> 1),
    # so our first CAS at version 0 fails; we re-read and succeed at version 1.
    retries = optimistic_deposit_with_retry(conn, 1, 50, other_writer=interfering_deposit)
    final, version = read_account(conn, 1)
    print(f"  our deposit retried {retries} time(s); final balance={final}, version={version}")
    assert final == 200 and retries == 1   # both +50 applied; no lost update
    assert version == 2                     # two successful CAS writes
    conn.close()
    print("  [ok] the stale CAS affected 0 rows -> re-read -> retry -> nothing lost")


def demo_optimistic_no_conflict() -> None:
    print("\nDemo 3: OPTIMISTIC with no contention — succeeds first try, zero retries")
    conn = build_accounts_db()
    retries = optimistic_deposit_with_retry(conn, 1, 50)   # nobody interferes
    final, _ = read_account(conn, 1)
    assert final == 150 and retries == 0
    print(f"  uncontended deposit -> final={final}, retries={retries}")
    conn.close()
    print("  [ok] when conflicts are RARE, optimistic pays no locking cost at all")


# =============================================================================
# 3. PESSIMISTIC concurrency — row lock (LABELED SIM of SELECT ... FOR UPDATE)
# =============================================================================
# SQLite has coarse DATABASE-level locking and rejects `FOR UPDATE`, so we MODEL a
# per-row exclusive lock manager to show the "acquire -> others WAIT -> release"
# behavior a real Postgres/MySQL `SELECT ... FOR UPDATE` gives. Not real SQLite.

class RowLockManager:
    """A tiny exclusive row-lock table: acquire blocks (here: refuses) if held by
    another txn; a serialized runner shows the 'others wait, then see fresh data'
    outcome that prevents lost updates without any version column."""

    def __init__(self):
        self._held_by: dict = {}          # row_key -> owning txn id

    def acquire(self, row_key, txn: str) -> bool:
        if self._held_by.get(row_key) in (None, txn):
            self._held_by[row_key] = txn
            return True
        return False                      # locked by someone else -> caller WAITS

    def release(self, row_key, txn: str) -> None:
        if self._held_by.get(row_key) == txn:
            del self._held_by[row_key]


def pessimistic_transfer(conn: sqlite3.Connection, acct: int, deposits: list,
                         lm: RowLockManager) -> None:
    """Apply a list of deposits to one row PESSIMISTICALLY: each 'txn' takes the
    row's X-lock (SELECT FOR UPDATE), does read-modify-write while holding it, then
    releases. Because the lock serializes them, no update is lost — WITHOUT any
    version column. The lock manager models the blocking; the SQL below is real."""
    for i, amount in enumerate(deposits):
        txn = f"txn{i}"
        # In real SQL this is: BEGIN; SELECT ... FOR UPDATE; (others block here)
        assert lm.acquire(("accounts", acct), txn)      # got the exclusive lock
        balance, _ = read_account(conn, acct)           # read UNDER the lock -> fresh
        conn.execute("UPDATE accounts SET balance=? WHERE id=?",
                     (balance + amount, acct))
        conn.commit()
        lm.release(("accounts", acct), txn)             # COMMIT releases the lock


def demo_pessimistic() -> None:
    print("\nDemo 4: PESSIMISTIC — lock the row first, others wait (labeled sim)")
    conn = build_accounts_db()
    lm = RowLockManager()
    # Two +50 deposits, serialized by the row lock -> 100 -> 150 -> 200. None lost.
    pessimistic_transfer(conn, 1, [50, 50], lm)
    final, _ = read_account(conn, 1)
    print(f"  two locked deposits on 100 -> final={final}")
    assert final == 200
    print("  [ok] the row X-lock serializes writers; conflict PREVENTED, not detected")


def demo_lock_makes_others_wait() -> None:
    print("\nDemo 5: while T1 holds the lock, T2's acquire fails (would BLOCK in SQL)")
    lm = RowLockManager()
    assert lm.acquire(("accounts", 1), "T1") is True     # T1 locks row 1
    assert lm.acquire(("accounts", 1), "T2") is False    # T2 cannot -> it WAITS
    lm.release(("accounts", 1), "T1")                    # T1 commits -> releases
    assert lm.acquire(("accounts", 1), "T2") is True     # now T2 proceeds
    print("  T1 holds X-lock -> T2 blocked; T1 commits -> T2 acquires and reads fresh")
    print("  [ok] this blocking is exactly what SELECT ... FOR UPDATE buys you")


def main() -> None:
    demo_lost_update()
    demo_optimistic()
    demo_optimistic_no_conflict()
    demo_pessimistic()
    demo_lock_makes_others_wait()
    print("\nAll demos passed (real sqlite optimistic CAS + labeled pessimistic-lock sim).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THIS DIFFERS IN POSTGRES / MYSQL
# =============================================================================
# - PESSIMISTIC: real engines give ROW-level `SELECT ... FOR UPDATE` (and FOR
#   SHARE / LOCK IN SHARE MODE). A second FOR UPDATE on the same row BLOCKS until
#   the first txn commits/rolls back (or times out via lock_timeout /
#   NOWAIT / SKIP LOCKED). SQLite can't do row locks (whole-DB lock, one writer),
#   so we modeled the acquire/wait/release outcome. `SELECT ... FOR UPDATE SKIP
#   LOCKED` is the classic pattern for a DB-backed job queue.
# - OPTIMISTIC: the version-column CAS shown here is REAL and portable — it works
#   the same in Postgres/MySQL. ORMs automate it: JPA/Hibernate `@Version`,
#   Django's optimistic-locking helpers, Rails `lock_version`. The engine-level
#   optimistic cousin is Postgres SERIALIZABLE (SSI), which aborts a transaction at
#   commit with a serialization_failure your app must retry — same "detect + retry"
#   shape, just done by the engine instead of a version column.
# - A timestamp column (updated_at) can stand in for `version`, but a monotonic
#   integer is safer (clock skew / equal timestamps can miss a conflict).
# - Under HIGH contention optimistic retries can livelock/starve; add capped
#   retries + backoff, or switch to pessimistic locking / a single atomic UPDATE.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Both strategies stop the LOST UPDATE (two read-modify-writes racing on one
#   row); they differ in WHEN they deal with the conflict.
# - PESSIMISTIC = "assume conflict": lock the row first (`SELECT ... FOR UPDATE`),
#   others WAIT, so writers serialize and the conflict is PREVENTED. Cost: held
#   locks, less concurrency, deadlock risk, and you must hold a txn open across the
#   critical section — bad for stateless request/response services.
# - OPTIMISTIC = "assume no conflict": no locks; read a VERSION, and at write time
#   `UPDATE ... WHERE id=? AND version=?`. 0 rows affected -> someone else won ->
#   RE-READ and RETRY. Cost: wasted work + retry logic, degrades under high
#   contention. This is the `@Version` / conditional-write / etcd / Iceberg pattern.
# - Pick by CONTENTION and whether you can hold a transaction: rare conflicts /
#   stateless HTTP / short RMW -> optimistic version column; hot rows / heavy
#   contention / long critical section / retry-is-expensive -> pessimistic FOR
#   UPDATE (or sidestep with one atomic `UPDATE ... WHERE stock>0`).
# - Engine mapping: strict 2PL (Day 16) is the pessimistic implementation;
#   MVCC/SSI (Day 17) is optimistic-flavored (detect at commit, abort the loser).
#   This day is the same decision expressed by the APPLICATION with a version column.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kung & Robinson — "On Optimistic Methods for Concurrency Control" (ACM
#   TODS 1981) — the read-validate-write optimistic scheme the version-column
#   pattern descends from —
#   https://www.eecs.harvard.edu/~htk/publication/1981-tods-kung-robinson.pdf
# - PostgreSQL — SELECT / The Locking Clause (FOR UPDATE) — the pessimistic
#   row lock that serializes a read-modify-write —
#   https://www.postgresql.org/docs/current/sql-select.html
# - CMU 15-445 — "Two-Phase Locking" lecture notes — the pessimistic locking
#   machinery that FOR UPDATE sits on —
#   https://15445.courses.cs.cmu.edu/fall2024/notes/17-twophaselocking.pdf
# =============================================================================
