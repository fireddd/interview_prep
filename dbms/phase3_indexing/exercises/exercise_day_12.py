"""
Exercise — Day 12: Reading EXPLAIN QUERY PLAN

Asked (in various forms) at: Google, Stripe, Databricks.

-----------------------------------------------------------------------------
QUIZ (answer before you code)
-----------------------------------------------------------------------------
Q1. In EXPLAIN QUERY PLAN, what is the difference between SEARCH and SCAN?
Q2. Why might the planner ignore a perfectly valid index and choose a SCAN?
Q3. Define selectivity and cardinality. Which kind of column is worth indexing?
Q4. What does "USE TEMP B-TREE FOR ORDER BY" tell you, and how do you remove it?
Q5. Why can stale statistics cause a good query to suddenly get slow, and what
    command refreshes them in SQLite?

--- ANSWERS ---
A1. SEARCH = an index seek: jump straight to the matching rows, O(log n). SCAN =
    read every row of the table (or index), O(n). SEARCH good for few rows, SCAN
    fine (or better) when you need most of them.
A2. If the predicate is UNSELECTIVE (keeps a large fraction of rows), fetching
    them via many random index lookups + bookmark hops is slower than a single
    sequential scan. The planner uses statistics to choose the scan on purpose.
A3. Cardinality = number of distinct values in a column. Selectivity = fraction
    of rows a predicate keeps (lower fraction = more selective). Index HIGH-
    cardinality / highly-selective columns; a boolean/status column rarely helps.
A4. The engine had to materialize and sort rows because no index provided the
    requested order. Remove it by creating an index whose leading columns match
    the ORDER BY (and any equality filter before it), so rows are read in order.
A5. The planner estimates row counts from statistics; if they're stale (table
    grew 100x since ANALYZE) it mis-estimates selectivity and picks a bad plan.
    `ANALYZE` (SQLite) / autovacuum ANALYZE (Postgres) refreshes them.

=============================================================================
HANDS-ON TASK
=============================================================================
Given a slow query, implement two helpers on an in-memory `orders` table:

    classify_access(conn, sql, params) -> str
        Return 'search' if the plan contains an index SEARCH, else 'scan' if it
        contains a SCAN, else 'other'. (Assert on substrings, not exact text.)

    fix_order_by(conn) -> None
        The query `SELECT id FROM orders WHERE customer_id = ? ORDER BY created_at`
        currently sorts with a TEMP B-TREE. Create ONE index so the plan no
        longer needs the temp sort. After calling this, no plan line for that
        query may contain 'TEMP B-TREE'.

Fill in the stubs; tests() must pass.
=============================================================================
"""

import sqlite3


def build_orders_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE orders (
            id          INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            created_at  INTEGER NOT NULL,
            total       INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO orders (id, customer_id, created_at, total) VALUES (?, ?, ?, ?)",
        [(i, i % 400, 1_700_000_000 + (i * 31 % 100000), i % 500) for i in range(1, 15001)],
    )
    conn.commit()
    return conn


# --- YOUR IMPLEMENTATION (fill in the stubs) --------------------------------

def classify_access(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> str:
    """Return 'search', 'scan', or 'other' for the plan of `sql`."""
    raise NotImplementedError


def fix_order_by(conn: sqlite3.Connection) -> None:
    """Create ONE index that removes the TEMP B-TREE sort for the target query."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

_ORDER_BY_Q = "SELECT id FROM orders WHERE customer_id = ? ORDER BY created_at"


def _plan(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[str]:
    return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()]


def _ref_classify_access(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> str:
    joined = " ".join(_plan(conn, sql, params))
    if "SEARCH" in joined:
        return "search"
    if "SCAN" in joined:
        return "scan"
    return "other"


def _ref_fix_order_by(conn: sqlite3.Connection) -> None:
    # Equality column first (customer_id), then the ORDER BY column (created_at):
    # rows for a given customer are already sorted by created_at in the index.
    conn.execute("CREATE INDEX idx_orders_cust_created ON orders(customer_id, created_at)")
    conn.commit()


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = build_orders_db()

    # No index yet: equality lookup is a full scan.
    assert _ref_classify_access(conn, "SELECT * FROM orders WHERE customer_id = ?", (5,)) == "scan"

    # The ORDER BY query needs a TEMP B-TREE before the fix.
    before = _plan(conn, _ORDER_BY_Q, (5,))
    assert any("TEMP B-TREE" in p for p in before), before

    _ref_fix_order_by(conn)

    # After the fix: the equality lookup seeks, and the sort is gone.
    assert _ref_classify_access(conn, "SELECT * FROM orders WHERE customer_id = ?", (5,)) == "search"
    after = _plan(conn, _ORDER_BY_Q, (5,))
    assert not any("TEMP B-TREE" in p for p in after), after
    assert any("SEARCH" in p for p in after)

    conn.close()

    # Exercise learner stubs if implemented.
    try:
        c2 = build_orders_db()
        assert classify_access(c2, "SELECT * FROM orders WHERE customer_id = ?", (5,)) == "scan"
        fix_order_by(c2)
        assert not any("TEMP B-TREE" in p for p in _plan(c2, _ORDER_BY_Q, (5,)))
        c2.close()
        print("Learner implementation matches the reference.")
    except NotImplementedError:
        print("(stubs not implemented yet — reference solution verified)")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
