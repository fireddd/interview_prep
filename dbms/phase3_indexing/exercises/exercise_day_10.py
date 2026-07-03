"""
Exercise — Day 10: B+-Tree Internals & Clustered vs Secondary Indexes

Asked (in various forms) at: Uber, Amazon, DE Shaw.

-----------------------------------------------------------------------------
QUIZ (answer before you code)
-----------------------------------------------------------------------------
Q1. Why is a B+-tree preferred over a balanced BINARY search tree for a disk-
    resident index?
Q2. A hash index is O(1) for equality. Give two query shapes it CANNOT serve
    that a B+-tree can.
Q3. What is a "clustered" index, and how many can a table have? Where does
    SQLite put it by default?
Q4. In a secondary index, what do the leaf entries store, and what is the extra
    "bookmark lookup" cost when you SELECT a non-indexed column?
Q5. What does `WITHOUT ROWID` change about a SQLite table's physical storage?

--- ANSWERS ---
A1. I/O is per-PAGE (e.g. 4KB), not per-value. A binary tree stores one key per
    node => ~log2(n) page reads. A B+-tree packs hundreds of keys per page, so
    fan-out is huge and height is 3-4 even for billions of rows => far fewer page
    reads/seeks. It also stays balanced under writes.
A2. Range queries (BETWEEN / <, >) and ordered access (ORDER BY, MIN/MAX, prefix
    matches). A hash scatters keys, so it only answers exact equality.
A3. A clustered index stores the table's rows IN its leaf pages, physically in
    key order. Exactly ONE per table (data has one physical layout). SQLite
    clusters by the hidden `rowid` (aliased by an INTEGER PRIMARY KEY).
A4. Leaves store (indexed-column-value, rowid). To read a column not in the
    index, the engine takes the rowid and does a SECOND lookup into the
    clustered structure to fetch the full row — the bookmark lookup. A covering
    index avoids it.
A5. WITHOUT ROWID removes the hidden rowid heap and stores rows directly in the
    leaves of your declared PRIMARY KEY's B+-tree — YOUR PK becomes the clustered
    key. Good for tables keyed by a natural/composite key.

=============================================================================
HANDS-ON TASK
=============================================================================
Build an in-memory `products` table (id INTEGER PK, sku TEXT, name TEXT,
price REAL) with a secondary index on `sku`. Then implement:

    make_covering_index(conn) -> None
        Create an index on products that COVERS the query
        `SELECT sku, price FROM products WHERE sku = ?` — i.e. after you add it,
        EXPLAIN QUERY PLAN must report a COVERING INDEX for that query.

    plan_uses_covering(conn, sku) -> bool
        Return True iff the plan for that SELECT uses a covering index.

Fill in the stubs, then run this file: tests() must pass and it prints
"All tests passed."
=============================================================================
"""

import sqlite3


def build_products_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE products (
            id    INTEGER PRIMARY KEY,
            sku   TEXT NOT NULL,
            name  TEXT NOT NULL,
            price REAL NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO products (id, sku, name, price) VALUES (?, ?, ?, ?)",
        [(i, f"SKU-{i:05d}", f"Product {i}", i * 1.5) for i in range(1, 2001)],
    )
    conn.execute("CREATE INDEX idx_products_sku ON products(sku)")
    conn.commit()
    return conn


# --- YOUR IMPLEMENTATION (fill in the stubs) --------------------------------

def make_covering_index(conn: sqlite3.Connection) -> None:
    """Create an index that covers SELECT sku, price FROM products WHERE sku=?."""
    raise NotImplementedError


def plan_uses_covering(conn: sqlite3.Connection, sku: str) -> bool:
    """Return True iff the plan for the covered SELECT uses a COVERING INDEX."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_make_covering_index(conn: sqlite3.Connection) -> None:
    # Include price so both selected columns live in the index -> no table hop.
    conn.execute("CREATE INDEX idx_products_sku_price ON products(sku, price)")
    conn.commit()


def _ref_plan_uses_covering(conn: sqlite3.Connection, sku: str) -> bool:
    rows = conn.execute(
        "EXPLAIN QUERY PLAN SELECT sku, price FROM products WHERE sku = ?", (sku,)
    ).fetchall()
    plan = " ".join(r[3] for r in rows)
    return "COVERING INDEX" in plan


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Reference implementation must satisfy the spec.
    conn = build_products_db()
    # Before the covering index, the query needs a bookmark lookup (not covering).
    assert not _ref_plan_uses_covering(conn, "SKU-00042")
    _ref_make_covering_index(conn)
    assert _ref_plan_uses_covering(conn, "SKU-00042")
    # And it still returns correct data.
    row = conn.execute(
        "SELECT sku, price FROM products WHERE sku = ?", ("SKU-00042",)
    ).fetchone()
    assert row == ("SKU-00042", 42 * 1.5)
    conn.close()

    # If the learner filled in the stubs, exercise those too.
    try:
        conn2 = build_products_db()
        make_covering_index(conn2)
        assert plan_uses_covering(conn2, "SKU-00042")
        conn2.close()
        print("Learner implementation matches the reference.")
    except NotImplementedError:
        print("(stubs not implemented yet — reference solution verified)")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
