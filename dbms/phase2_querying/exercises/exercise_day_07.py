"""
Exercise — Day 7: Aggregation (GROUP BY, HAVING, COUNT/NULL caveats)

Asked (in various forms) at: Amazon, Stripe, Databricks.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Given a `payments` table (customer_id, amount, status), write a query that
returns each customer's number of SUCCESSFUL payments and their total successful
revenue, but ONLY for customers whose successful revenue exceeds 100. Order by
revenue descending. This exercises WHERE (filter rows: status='ok') vs HAVING
(filter groups: SUM > 100), and COUNT semantics.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Should `status = 'ok'` go in WHERE or HAVING, and why?
Q2. Should `SUM(amount) > 100` go in WHERE or HAVING, and why?
Q3. If some amounts are NULL, how do COUNT(*), COUNT(amount), and SUM(amount)
    each treat them?
Q4. AVG(amount) over [10, NULL, 30] — what is it, and how would you make NULL
    count as 0?
Q5. In standard SQL, what's wrong with `SELECT customer_id, status, SUM(amount)
    FROM payments GROUP BY customer_id`?

--- ANSWERS ---
A1. WHERE. It filters individual rows before grouping and mentions no aggregate;
    putting it in WHERE also shrinks the input the group has to process.
A2. HAVING. It references an aggregate (SUM), which does not exist until after
    grouping, so it cannot go in WHERE.
A3. COUNT(*) counts all rows including NULL-amount ones; COUNT(amount) counts
    only non-NULL amounts; SUM(amount) ignores NULLs (sums the non-NULL values).
A4. AVG ignores NULLs: (10+30)/2 = 20 (divides by 2, not 3). To count NULL as 0,
    use AVG(COALESCE(amount, 0)) -> (10+0+30)/3 = 13.33.
A5. `status` is a bare non-aggregated column not in GROUP BY. Standard SQL and
    Postgres reject it; SQLite/old MySQL return an arbitrary row's status —
    silently nondeterministic.

=============================================================================
YOUR TASK — fill in the stub, then check against the reference.
=============================================================================
"""

import sqlite3


def build_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE payments (
            id          INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            amount      INTEGER,        -- NULLable
            status      TEXT NOT NULL   -- 'ok' or 'failed'
        );
        """
    )
    conn.executemany(
        "INSERT INTO payments (id, customer_id, amount, status) VALUES (?,?,?,?)",
        [
            (1, 100, 80,   "ok"),
            (2, 100, 50,   "ok"),      # cust 100 ok total = 130 (>100, kept)
            (3, 100, 999,  "failed"),  # excluded by WHERE
            (4, 200, 60,   "ok"),      # cust 200 ok total = 60 (<=100, dropped)
            (5, 300, 200,  "ok"),
            (6, 300, None, "ok"),      # NULL amount: counted by COUNT(*), not SUM
        ],
    )
    conn.commit()
    return conn


def big_spenders(conn: sqlite3.Connection) -> list[tuple]:
    """Return (customer_id, n_ok_payments, revenue) for customers whose SUCCESSFUL
    revenue exceeds 100, ordered by revenue desc.

    TODO(you): the stub forgets the WHERE filter and uses HAVING wrongly. Fix it
    to filter status='ok' in WHERE and SUM(amount) > 100 in HAVING.
    """
    rows = conn.execute(
        """
        SELECT customer_id, COUNT(*) AS n_ok, SUM(amount) AS revenue
        FROM payments
        GROUP BY customer_id
        HAVING COUNT(*) > 100      -- BUG: wrong column AND missing status filter
        ORDER BY revenue DESC
        """
    ).fetchall()
    return rows


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_big_spenders(conn: sqlite3.Connection) -> list[tuple]:
    rows = conn.execute(
        """
        SELECT customer_id, COUNT(*) AS n_ok, SUM(amount) AS revenue
        FROM payments
        WHERE status = 'ok'
        GROUP BY customer_id
        HAVING SUM(amount) > 100
        ORDER BY revenue DESC
        """
    ).fetchall()
    return rows


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = build_db()

    # cust 300 revenue=200 (NULL amount ignored by SUM but its row counted),
    # cust 100 revenue=130. cust 200 (60) filtered by HAVING.
    ref = _ref_big_spenders(conn)
    assert ref == [(300, 2, 200), (100, 2, 130)], ref

    # SUM ignores the NULL, but COUNT(*) still counted the NULL-amount row (2).
    # COUNT(amount) would have been 1 for cust 300.
    row300 = conn.execute(
        """
        SELECT COUNT(*), COUNT(amount), SUM(amount)
        FROM payments WHERE customer_id = 300 AND status = 'ok'
        """
    ).fetchone()
    assert row300 == (2, 1, 200)

    # AVG ignores NULL vs COALESCE-to-zero.
    avgs = conn.execute(
        """
        SELECT AVG(amount), AVG(COALESCE(amount, 0))
        FROM payments WHERE customer_id = 300 AND status = 'ok'
        """
    ).fetchone()
    assert avgs[0] == 200.0            # (200)/1
    assert avgs[1] == 100.0            # (200+0)/2

    if big_spenders(conn) == _ref_big_spenders(conn):
        print("Learner solution matches reference. Nice.")
    else:
        print("Learner solution is still buggy — fix WHERE/HAVING in big_spenders().")

    conn.close()


if __name__ == "__main__":
    tests()
    print("Reference tests passed.")
