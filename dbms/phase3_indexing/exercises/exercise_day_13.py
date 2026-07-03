"""
Exercise — Day 13: Fixing a Slow Query (Non-SARGable Predicate)

Asked (in various forms) at: Stripe, Amazon, Uber.

-----------------------------------------------------------------------------
QUIZ (answer before you code)
-----------------------------------------------------------------------------
Q1. What does "SARGable" mean and why does `WHERE lower(email) = ?` break it?
Q2. Give two ways to make `WHERE lower(email) = ?` use an index.
Q3. Why can `LIKE 'abc%'` use an index but `LIKE '%abc'` cannot?
Q4. What is write amplification, and why does over-indexing hurt a write-heavy
    table?
Q5. What is the N+1 query problem and what's the fix (and does an index help)?

--- ANSWERS ---
A1. SARGable = "Search-ARGument-able": the predicate can be satisfied by an index
    seek. `lower(email)` applies a function to the indexed COLUMN, so the stored
    sort order (raw email values) no longer matches what's being compared — the
    index can't seek, forcing a scan.
A2. (a) Transform the CONSTANT not the column (compare against the raw stored
    value), or store the column already normalized (lowercased on write).
    (b) Build an EXPRESSION INDEX: CREATE INDEX ... ON t(lower(email)).
A3. A B-tree seeks by known prefix. 'abc%' fixes the leading characters -> a
    contiguous key range. '%abc' leaves the prefix unknown -> no range to seek,
    so every row must be checked.
A4. Every write must also update every index on the affected columns; N indexes
    can mean ~N extra B-tree writes per row change, plus cache/storage pressure.
    A write-heavy table should carry as few indexes as its reads truly need.
A5. Fetch a list (1 query) then loop issuing one query per row (N queries) =
    1 + N round trips. Fix with a single JOIN or WHERE id IN (...). An index does
    NOT fix it — the cost is the number of round trips, not per-query speed.

=============================================================================
HANDS-ON TASK
=============================================================================
Table `accounts(id, email, created_at)` with an index on `email` (values stored
mixed-case). Implement:

    slow_plan_is_scan(conn, needle) -> bool
        Return True iff `SELECT id FROM accounts WHERE lower(email) = ?` is a
        full SCAN (the non-SARGable version).

    add_expression_index(conn) -> None
        Add an EXPRESSION INDEX so the SAME lower(email) query can seek.

    fast_plan_is_search(conn, needle) -> bool
        Return True iff, after the expression index exists, the lower(email)
        query uses an index SEARCH.

Fill in the stubs; tests() must pass.
=============================================================================
"""

import sqlite3


def build_accounts_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE accounts (
            id         INTEGER PRIMARY KEY,
            email      TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO accounts (id, email, created_at) VALUES (?, ?, ?)",
        [(i, f"User{i}@Example.COM", 1_700_000_000 + i) for i in range(1, 6001)],
    )
    conn.execute("CREATE INDEX idx_accounts_email ON accounts(email)")
    conn.commit()
    return conn


# --- YOUR IMPLEMENTATION (fill in the stubs) --------------------------------

def slow_plan_is_scan(conn: sqlite3.Connection, needle: str) -> bool:
    """True iff WHERE lower(email)=? is a full SCAN (no usable index)."""
    raise NotImplementedError


def add_expression_index(conn: sqlite3.Connection) -> None:
    """Add an expression index on lower(email) so the query can seek."""
    raise NotImplementedError


def fast_plan_is_search(conn: sqlite3.Connection, needle: str) -> bool:
    """True iff WHERE lower(email)=? now uses an index SEARCH."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

_LOWER_Q = "SELECT id FROM accounts WHERE lower(email) = ?"


def _plan(conn: sqlite3.Connection, sql: str, params: tuple) -> list[str]:
    return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()]


def _ref_slow_plan_is_scan(conn: sqlite3.Connection, needle: str) -> bool:
    plan = _plan(conn, _LOWER_Q, (needle,))
    # A SCAN with no SEARCH seek anywhere in the plan.
    return any("SCAN" in p for p in plan) and not any("SEARCH" in p for p in plan)


def _ref_add_expression_index(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE INDEX idx_accounts_lower_email ON accounts(lower(email))")
    conn.commit()


def _ref_fast_plan_is_search(conn: sqlite3.Connection, needle: str) -> bool:
    plan = _plan(conn, _LOWER_Q, (needle,))
    return any("SEARCH" in p for p in plan)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = build_accounts_db()
    needle = "user42@example.com"

    # Before: the function on the column defeats the plain email index.
    assert _ref_slow_plan_is_scan(conn, needle) is True
    # It still returns the right row, just slowly.
    row = conn.execute(_LOWER_Q, (needle,)).fetchone()
    assert row == (42,)

    # After the expression index, the same query seeks.
    _ref_add_expression_index(conn)
    assert _ref_fast_plan_is_search(conn, needle) is True
    assert not _ref_slow_plan_is_scan(conn, needle)
    # Result unchanged.
    assert conn.execute(_LOWER_Q, (needle,)).fetchone() == (42,)
    conn.close()

    # Exercise learner stubs if implemented.
    try:
        c2 = build_accounts_db()
        assert slow_plan_is_scan(c2, needle) is True
        add_expression_index(c2)
        assert fast_plan_is_search(c2, needle) is True
        c2.close()
        print("Learner implementation matches the reference.")
    except NotImplementedError:
        print("(stubs not implemented yet — reference solution verified)")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
