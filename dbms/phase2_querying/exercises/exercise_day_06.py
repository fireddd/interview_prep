"""
Exercise — Day 6: JOINs (inner/outer, semi/anti, self)

Asked (in various forms) at: Uber, Amazon, Airbnb.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Given `products` and `order_items`, write a query returning every product's name
and its TOTAL units sold, INCLUDING products that were never ordered (they must
appear with 0). This is the classic "LEFT JOIN so unsold products aren't lost,
then aggregate" pattern — and the classic trap is using COUNT(*) (which counts 1
for the phantom NULL row) instead of COUNT(order_item_id) / COALESCE(SUM,0).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why must this be a LEFT JOIN (products -> order_items) and not INNER?
Q2. After a LEFT JOIN, why does COUNT(*) give a WRONG count of 1 for an unsold
    product, and what should you use instead?
Q3. What is the difference between a SEMI-JOIN and an INNER JOIN when the right
    side has multiple matches per left row?
Q4. How do you emulate a RIGHT JOIN if your engine doesn't support it?
Q5. Write, in words, the anti-join that finds products NEVER ordered — two ways.

--- ANSWERS ---
A1. INNER JOIN drops any product with no matching order_items row, so unsold
    products vanish from the result. LEFT JOIN keeps every product and fills the
    order_items columns with NULL when there is no match.
A2. COUNT(*) counts ROWS, and an unsold product still produces one row (with NULL
    on the right side), so you'd get 1 instead of 0. Use COUNT(oi.id) (counts
    non-NULL, so 0 for the phantom row) or COALESCE(SUM(oi.qty), 0).
A3. A SEMI-JOIN (EXISTS) returns each qualifying LEFT row exactly ONCE regardless
    of how many right matches it has. An INNER JOIN returns one row PER match, so
    it multiplies the left row and can inflate later aggregates.
A4. Swap the tables: `A RIGHT JOIN B`  ==  `B LEFT JOIN A`. (SQLite only added
    native RIGHT JOIN in 3.39.)
A5. (1) `products p LEFT JOIN order_items oi ON ... WHERE oi.id IS NULL`, or
    (2) `SELECT ... FROM products p WHERE NOT EXISTS (SELECT 1 FROM order_items
    oi WHERE oi.product_id = p.id)`.

=============================================================================
YOUR TASK — fill in the stub, then check against the reference.
=============================================================================
"""

import sqlite3


def build_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE products (
            id   INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE order_items (
            id         INTEGER PRIMARY KEY,
            product_id INTEGER NOT NULL,
            qty        INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO products (id, name) VALUES (?,?)",
        [(1, "Widget"), (2, "Gadget"), (3, "Gizmo")],   # Gizmo never ordered
    )
    conn.executemany(
        "INSERT INTO order_items (id, product_id, qty) VALUES (?,?,?)",
        [(10, 1, 3), (11, 1, 2), (12, 2, 5)],
    )
    conn.commit()
    return conn


def units_sold_per_product(conn: sqlite3.Connection) -> list[tuple]:
    """Return (name, total_units) for EVERY product, unsold ones showing 0,
    ordered by name.

    TODO(you): replace the buggy INNER-JOIN stub below with a LEFT JOIN that
    keeps unsold products and coalesces their total to 0.
    """
    rows = conn.execute(
        """
        SELECT p.name, SUM(oi.qty) AS units      -- BUG: INNER drops Gizmo,
        FROM products p                          --      and NULL sums confuse
        JOIN order_items oi ON oi.product_id = p.id
        GROUP BY p.id, p.name
        ORDER BY p.name
        """
    ).fetchall()
    return rows


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_units_sold(conn: sqlite3.Connection) -> list[tuple]:
    rows = conn.execute(
        """
        SELECT p.name, COALESCE(SUM(oi.qty), 0) AS units
        FROM products p
        LEFT JOIN order_items oi ON oi.product_id = p.id
        GROUP BY p.id, p.name
        ORDER BY p.name
        """
    ).fetchall()
    return rows


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = build_db()

    # Reference: Gadget 5, Gizmo 0 (kept!), Widget 5.
    assert _ref_units_sold(conn) == [("Gadget", 5), ("Gizmo", 0), ("Widget", 5)]

    # The buggy INNER JOIN loses Gizmo entirely.
    buggy = units_sold_per_product(conn)
    assert ("Gizmo", 0) not in buggy, "INNER JOIN should have dropped Gizmo"

    # Anti-join both ways agree: only Gizmo was never ordered.
    via_left = conn.execute(
        """
        SELECT p.name FROM products p
        LEFT JOIN order_items oi ON oi.product_id = p.id
        WHERE oi.id IS NULL
        """
    ).fetchall()
    via_not_exists = conn.execute(
        """
        SELECT p.name FROM products p
        WHERE NOT EXISTS (SELECT 1 FROM order_items oi WHERE oi.product_id = p.id)
        """
    ).fetchall()
    assert via_left == via_not_exists == [("Gizmo",)]

    # Semi-join returns Widget ONCE despite two order rows.
    semi = conn.execute(
        """
        SELECT p.name FROM products p
        WHERE EXISTS (SELECT 1 FROM order_items oi WHERE oi.product_id = p.id)
        ORDER BY p.name
        """
    ).fetchall()
    assert semi == [("Gadget",), ("Widget",)]

    if units_sold_per_product(conn) == _ref_units_sold(conn):
        print("Learner solution matches reference. Nice.")
    else:
        print("Learner solution still uses buggy INNER JOIN — fix it.")

    conn.close()


if __name__ == "__main__":
    tests()
    print("Reference tests passed.")
