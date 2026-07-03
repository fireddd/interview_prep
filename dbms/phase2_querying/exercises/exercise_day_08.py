"""
Exercise — Day 8: Subqueries, CTEs & Recursive CTEs

Asked (in various forms) at: Meta, Airbnb, DE Shaw.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
You have a `categories` table forming a tree (id, name, parent_id). Write a
RECURSIVE CTE that returns every category in the subtree rooted at a given
category, together with its depth (root = 0), ordered by depth then name.
This is the archetypal "walk a hierarchy" query.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What are the two parts of a recursive CTE called, and what does each do?
Q2. What terminates the recursion — is there an explicit "stop" keyword?
Q3. When must you use UNION instead of UNION ALL in a recursive CTE?
Q4. What is the difference between a correlated and an uncorrelated subquery?
Q5. Is a CTE guaranteed to be materialized (computed once, cached)? What does
    that mean for reusing it multiple times?

--- ANSWERS ---
A1. The ANCHOR (base case): a non-recursive SELECT producing the starting rows.
    The RECURSIVE term: a SELECT that joins back to the CTE, producing the next
    layer from the rows generated in the previous iteration. They're combined
    with UNION [ALL].
A2. There is no keyword. Recursion stops when an iteration produces ZERO new
    rows. You control it with a join/WHERE predicate (e.g. depth < N, or the tree
    simply running out of children).
A3. When the graph can contain CYCLES. UNION ALL keeps duplicates and would loop
    forever on a cycle; UNION deduplicates, so a revisited node adds no new row
    and the recursion terminates. (A depth guard also works.)
A4. An uncorrelated subquery references nothing from the outer query and can be
    evaluated once. A correlated subquery references a column of the outer row,
    so conceptually it re-executes per outer row.
A5. Not guaranteed. The SQL standard leaves it optimizer-dependent; some engines
    inline the CTE (recompute per reference), some materialize it. Postgres
    materializes by default only for recursive/multiply-referenced CTEs (and
    added MATERIALIZED / NOT MATERIALIZED hints). Don't assume it's free to
    reference many times.

=============================================================================
YOUR TASK — fill in the stub, then check against the reference.
=============================================================================
"""

import sqlite3


def build_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE categories (
            id        INTEGER PRIMARY KEY,
            name      TEXT NOT NULL,
            parent_id INTEGER REFERENCES categories(id)
        );
        """
    )
    conn.executemany(
        "INSERT INTO categories (id, name, parent_id) VALUES (?,?,?)",
        [
            (1, "Electronics", None),
            (2, "Computers",   1),
            (3, "Phones",      1),
            (4, "Laptops",     2),
            (5, "Desktops",    2),
            (6, "Gaming",      4),   # deep: Electronics>Computers>Laptops>Gaming
            (7, "Groceries",   None),  # a different tree, must NOT appear
        ],
    )
    conn.commit()
    return conn


def subtree(conn: sqlite3.Connection, root_id: int) -> list[tuple]:
    """Return (name, depth) for every category in the subtree rooted at root_id
    (root at depth 0), ordered by depth then name.

    TODO(you): replace the stub (which only returns the root, no recursion) with
    a WITH RECURSIVE query that descends through parent_id links.
    """
    rows = conn.execute(
        """
        SELECT name, 0 AS depth FROM categories WHERE id = ?   -- BUG: no recursion
        ORDER BY depth, name
        """,
        (root_id,),
    ).fetchall()
    return rows


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_subtree(conn: sqlite3.Connection, root_id: int) -> list[tuple]:
    rows = conn.execute(
        """
        WITH RECURSIVE tree(id, name, depth) AS (
            SELECT id, name, 0
            FROM categories
            WHERE id = ?
            UNION ALL
            SELECT c.id, c.name, t.depth + 1
            FROM categories c
            JOIN tree t ON c.parent_id = t.id
        )
        SELECT name, depth FROM tree ORDER BY depth, name
        """,
        (root_id,),
    ).fetchall()
    return rows


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = build_db()

    # Subtree under Electronics (id 1): everything except Groceries.
    ref = _ref_subtree(conn, 1)
    assert ref == [
        ("Electronics", 0),
        ("Computers", 1), ("Phones", 1),
        ("Desktops", 2), ("Laptops", 2),
        ("Gaming", 3),
    ], ref
    # Groceries (other tree) excluded.
    assert all(name != "Groceries" for name, _ in ref)

    # Subtree under Computers (id 2): itself + Laptops/Desktops + Gaming.
    ref2 = _ref_subtree(conn, 2)
    assert [n for n, _ in ref2] == ["Computers", "Desktops", "Laptops", "Gaming"]
    assert ("Gaming", 2) in ref2   # Gaming is depth 2 relative to Computers

    # A leaf returns just itself.
    assert _ref_subtree(conn, 6) == [("Gaming", 0)]

    if subtree(conn, 1) == _ref_subtree(conn, 1):
        print("Learner solution matches reference. Nice.")
    else:
        print("Learner solution has no recursion yet — write the WITH RECURSIVE CTE.")

    conn.close()


if __name__ == "__main__":
    tests()
    print("Reference tests passed.")
