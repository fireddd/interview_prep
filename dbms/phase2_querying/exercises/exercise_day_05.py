"""
Exercise — Day 5: SELECT / WHERE, Three-Valued Logic & NULL Traps

Asked (in various forms) at: Amazon, Stripe, Meta.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
You have an `employees` table where `commission` and `manager_id` are NULLable.
Write a query that returns the NAMES of employees who are NOT managers (i.e. no
one reports to them), ordered by name. Do it in a NULL-SAFE way — the naive
`NOT IN` over `manager_id` (which contains NULLs) silently returns zero rows.

Then reason about the three-valued-logic quiz below.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does `WHERE commission = NULL` return, and why?
Q2. Why can `WHERE salary > 100 OR salary <= 100` still drop rows?
Q3. Why does `id NOT IN (SELECT manager_id FROM emp)` return no rows when any
    manager_id is NULL? Give two fixes.
Q4. In SQLite, where do NULLs sort in `ORDER BY col ASC`? How do you force NULLs
    last portably?
Q5. Can you reference a SELECT alias in the WHERE clause? What about ORDER BY?

--- ANSWERS ---
A1. Zero rows. `commission = NULL` evaluates to UNKNOWN for every row (a
    comparison with NULL is never TRUE), and WHERE keeps only TRUE rows. The
    correct test is `commission IS NULL`.
A2. If salary is NULL, both `salary > 100` and `salary <= 100` are UNKNOWN, so
    their OR is UNKNOWN and the row is dropped. A predicate and its complement do
    NOT partition the table when NULLs are present.
A3. `NOT IN (a, b, NULL)` expands to `id<>a AND id<>b AND id<>NULL`; the last
    term is UNKNOWN, so the AND can never be TRUE -> zero rows. Fixes: (1) add
    `WHERE manager_id IS NOT NULL` to the subquery, or (2) use `NOT EXISTS`,
    which is immune to the trap.
A4. SQLite sorts NULLs FIRST in ASC (they are the smallest value). To force them
    last portably, order by a flag first: `ORDER BY (col IS NULL), col`. (Postgres
    also supports the explicit `NULLS LAST`.)
A5. No to WHERE in standard SQL — WHERE runs before SELECT, so the alias doesn't
    exist yet (SQLite leniently allows it; Postgres/MySQL reject it). Yes to
    ORDER BY — it runs after SELECT, so the alias is visible and portable there.

=============================================================================
YOUR TASK — fill in the stub, then check against the reference.
=============================================================================
"""

import sqlite3


def build_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE emp (
            id         INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            salary     INTEGER,
            commission INTEGER,
            manager_id INTEGER
        );
        """
    )
    conn.executemany(
        "INSERT INTO emp (id, name, salary, commission, manager_id) VALUES (?,?,?,?,?)",
        [
            (1, "Ada",   200, None, None),   # CEO, manages 2 & 3
            (2, "Boris", 150, 10,   1),       # manages 4
            (3, "Cleo",  150, None, 1),       # leaf
            (4, "Dev",   120, 5,    2),       # leaf
            (5, "Ivy",   130, None, None),    # leaf, no manager
        ],
    )
    conn.commit()
    return conn


def non_managers(conn: sqlite3.Connection) -> list[str]:
    """Return names of employees whom nobody reports to, ordered by name.

    Must be NULL-safe: manager_id contains NULLs.
    TODO(you): replace the body with a NOT EXISTS (or LEFT JOIN ... IS NULL)
    query. The stub below deliberately uses the BUGGY NOT IN so the test fails
    until you fix it.
    """
    rows = conn.execute(
        """
        SELECT name FROM emp
        WHERE id NOT IN (SELECT manager_id FROM emp)   -- BUG: NULL swallows all
        ORDER BY name
        """
    ).fetchall()
    return [r[0] for r in rows]


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_non_managers(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """
        SELECT e.name
        FROM emp e
        WHERE NOT EXISTS (
            SELECT 1 FROM emp r WHERE r.manager_id = e.id
        )
        ORDER BY e.name
        """
    ).fetchall()
    return [r[0] for r in rows]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = build_db()

    # The reference is correct: Cleo, Dev, Ivy manage nobody.
    assert _ref_non_managers(conn) == ["Cleo", "Dev", "Ivy"]

    # Demonstrate the trap the learner must avoid: NOT IN returns nothing.
    buggy = conn.execute(
        "SELECT COUNT(*) FROM emp WHERE id NOT IN (SELECT manager_id FROM emp)"
    ).fetchone()[0]
    assert buggy == 0, "NOT IN with NULLs should return zero rows"

    # = NULL never matches; IS NULL does.
    assert conn.execute(
        "SELECT COUNT(*) FROM emp WHERE commission = NULL"
    ).fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM emp WHERE commission IS NULL"
    ).fetchone()[0] == 3

    # NULLs-last ordering trick.
    ordered = conn.execute(
        "SELECT name FROM emp ORDER BY (commission IS NULL), commission, name"
    ).fetchall()
    # Non-null commissions first (Dev=5, Boris=10), then the NULLs by name.
    assert [r[0] for r in ordered] == ["Dev", "Boris", "Ada", "Cleo", "Ivy"]

    # Once the learner fixes non_managers(), this will match the reference.
    if non_managers(conn) == _ref_non_managers(conn):
        print("Learner solution matches reference. Nice.")
    else:
        print("Learner solution still uses the buggy NOT IN — fix non_managers().")

    conn.close()


if __name__ == "__main__":
    tests()
    print("Reference tests passed.")
