"""
Exercise — Day 4: SQL DDL & DML
Time limit: 30 minutes

Asked (in various forms) at: Stripe, Amazon, Uber.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build a `wallets` table (account -> balance) with REAL `sqlite3` and implement a
safe deposit/withdraw layer:

  - CHECK (balance >= 0) so an overdraft can never be stored.
  - `deposit(conn, account, amount)` uses UPSERT so the first deposit CREATES the
    account and subsequent deposits ACCUMULATE — one atomic statement.
  - `withdraw(conn, account, amount)` decrements, but the CHECK must reject a
    withdrawal that would go negative (the transaction rolls back, balance
    unchanged). Return True on success, False if rejected.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does UPSERT (`INSERT ... ON CONFLICT DO UPDATE`) replace, and why is it
    safer than a SELECT-then-INSERT-or-UPDATE?
Q2. What is `excluded` in an ON CONFLICT clause?
Q3. MySQL doesn't have `ON CONFLICT`. What's its equivalent?
Q4. Why put the `balance >= 0` rule in a CHECK constraint instead of an `if` in
    application code?
Q5. What is SQLite's "type affinity" and how does it differ from Postgres typing?

--- ANSWERS ---
A1. It replaces a racy read-modify-write: two concurrent requests could both
    SELECT "no row", both INSERT, and one fails or double-counts. UPSERT does
    insert-or-update atomically in a single statement, closing the race.
A2. `excluded` is the pseudo-row you TRIED to insert; you reference its columns
    (e.g. `excluded.balance`) inside DO UPDATE to combine with the existing row.
A3. `INSERT ... ON DUPLICATE KEY UPDATE ...`.
A4. A CHECK enforces the invariant for EVERY writer (any app, any script, a
    manual SQL session), so bad data cannot exist regardless of code paths.
    App-level `if`s are bypassable and duplicated across services.
A5. SQLite columns have a PREFERRED type but will store any type you give them
    (flexible typing). Postgres/MySQL are strict: an INTEGER column stores only
    integers and rejects the rest.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

import sqlite3


def build_wallets_db() -> sqlite3.Connection:
    """wallets(account TEXT PK, balance INTEGER NOT NULL DEFAULT 0 CHECK >= 0)."""
    raise NotImplementedError


def deposit(conn: sqlite3.Connection, account: str, amount: int) -> None:
    """Create-or-accumulate the account balance by `amount` via UPSERT."""
    raise NotImplementedError


def withdraw(conn: sqlite3.Connection, account: str, amount: int) -> bool:
    """Decrement balance. Return False (and roll back) if it would go negative."""
    raise NotImplementedError


def balance_of(conn: sqlite3.Connection, account: str) -> int:
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_build_wallets_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE wallets (
            account TEXT PRIMARY KEY,
            balance INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0)
        );
        """
    )
    conn.commit()
    return conn


def _ref_deposit(conn: sqlite3.Connection, account: str, amount: int) -> None:
    conn.execute(
        """
        INSERT INTO wallets (account, balance) VALUES (?, ?)
        ON CONFLICT (account) DO UPDATE SET balance = balance + excluded.balance
        """,
        (account, amount),
    )
    conn.commit()


def _ref_withdraw(conn: sqlite3.Connection, account: str, amount: int) -> bool:
    try:
        conn.execute(
            "UPDATE wallets SET balance = balance - ? WHERE account = ?",
            (amount, account),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        conn.rollback()  # CHECK (balance >= 0) fired; balance unchanged
        return False


def _ref_balance_of(conn: sqlite3.Connection, account: str) -> int:
    row = conn.execute(
        "SELECT balance FROM wallets WHERE account = ?", (account,)
    ).fetchone()
    return 0 if row is None else row[0]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = _ref_build_wallets_db()

    # first deposit creates the account, second accumulates (UPSERT)
    _ref_deposit(conn, "acct:1", 100)
    _ref_deposit(conn, "acct:1", 50)
    assert _ref_balance_of(conn, "acct:1") == 150

    # a valid withdrawal succeeds
    assert _ref_withdraw(conn, "acct:1", 30) is True
    assert _ref_balance_of(conn, "acct:1") == 120

    # an overdraft is rejected and leaves the balance untouched
    assert _ref_withdraw(conn, "acct:1", 1000) is False
    assert _ref_balance_of(conn, "acct:1") == 120

    # withdrawing to exactly zero is allowed
    assert _ref_withdraw(conn, "acct:1", 120) is True
    assert _ref_balance_of(conn, "acct:1") == 0

    conn.close()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
