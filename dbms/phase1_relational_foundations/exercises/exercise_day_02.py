"""
Exercise — Day 2: Normalization & Anomalies
Time limit: 40 minutes

Asked (in various forms) at: Amazon, Stripe, Uber.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
A denormalized `orders` table stores, on every line item, the customer's name
and the product's price — both duplicated. Using REAL SQL via `sqlite3`:

  1. Build the denormalized table and demonstrate that a partial price update
     leaves the table disagreeing with itself.
  2. Write `price_is_consistent(conn, product) -> bool` that returns True iff a
     product has exactly one distinct price in the table (your anomaly detector).
  3. Build a normalized 3NF schema (customers / products / order_items) where
     the update anomaly is structurally impossible, and prove one price update
     touches exactly one row.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Name the three anomalies and give a one-line example of each.
Q2. A table has PK (order_id, product_id) and a column `product_price` that
    depends only on product_id. Which normal form does it violate, and why?
Q3. What is a transitive dependency, and which normal form removes it?
Q4. Give one concrete case where you would deliberately DENORMALIZE, and name
    the mechanism you'd use to keep the duplicated data consistent.
Q5. Does 3NF guarantee no redundancy at all? What does BCNF add?

--- ANSWERS ---
A1. UPDATE: renaming a product touches N rows; miss one and the table holds two
    prices. INSERT: can't add a product with no orders without a fake order row.
    DELETE: removing the last order for a product erases the product's price too.
A2. 2NF. `product_price` depends on only PART of the composite key (product_id),
    a partial dependency, which 2NF forbids.
A3. A transitive dependency is a non-key column depending on ANOTHER non-key
    column (key -> A -> B). 3NF removes it by splitting A and B into their own
    table.
A4. A read-heavy dashboard that joins five tables per request may store a
    precomputed/duplicated column. Keep it consistent with a trigger, change-
    data-capture (CDC), or a scheduled rebuild — never a manual dual write.
A5. No. 3NF still allows redundancy when a non-key determinant exists. BCNF is
    stricter: for EVERY non-trivial FD X -> Y, X must be a superkey.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

import sqlite3


def build_denorm_orders() -> sqlite3.Connection:
    """orders(order_id, product, product_price, customer, ...) — duplicated facts.

    Seed two order rows for product 'Widget' at price 9.99 (same price on both).
    """
    raise NotImplementedError


def price_is_consistent(conn: sqlite3.Connection, product: str) -> bool:
    """True iff `product` has exactly ONE distinct price across all order rows."""
    raise NotImplementedError


def build_normalized_orders() -> sqlite3.Connection:
    """3NF: products(product PK, price), order_items(order_id, product FK)."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_build_denorm_orders() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE orders (
            order_id      INTEGER NOT NULL,
            product       TEXT NOT NULL,
            product_price REAL NOT NULL,   -- depends on product only: redundant
            customer      TEXT NOT NULL,
            PRIMARY KEY (order_id, product)
        );
        """
    )
    conn.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?)",
        [
            (1, "Widget", 9.99, "Alice"),
            (2, "Widget", 9.99, "Bob"),
        ],
    )
    conn.commit()
    return conn


def _ref_price_is_consistent(conn: sqlite3.Connection, product: str) -> bool:
    n = conn.execute(
        "SELECT COUNT(DISTINCT product_price) FROM orders WHERE product = ?",
        (product,),
    ).fetchone()[0]
    return n == 1


def _ref_build_normalized_orders() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE products (
            product TEXT PRIMARY KEY,
            price   REAL NOT NULL
        );
        CREATE TABLE order_items (
            order_id INTEGER NOT NULL,
            product  TEXT NOT NULL,
            PRIMARY KEY (order_id, product),
            FOREIGN KEY (product) REFERENCES products(product)
        );
        """
    )
    conn.execute("INSERT INTO products VALUES ('Widget', 9.99)")
    conn.executemany(
        "INSERT INTO order_items VALUES (?, ?)",
        [(1, "Widget"), (2, "Widget")],
    )
    conn.commit()
    return conn


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # denormalized: consistent to start, then a partial update corrupts it
    denorm = _ref_build_denorm_orders()
    assert _ref_price_is_consistent(denorm, "Widget") is True
    denorm.execute(
        "UPDATE orders SET product_price = 12.99 WHERE order_id = 1 AND product = 'Widget'"
    )
    denorm.commit()
    assert _ref_price_is_consistent(denorm, "Widget") is False  # update anomaly
    denorm.close()

    # normalized: one price row, one update, impossible to disagree
    norm = _ref_build_normalized_orders()
    norm.execute("UPDATE products SET price = 12.99 WHERE product = 'Widget'")
    norm.commit()
    rows = norm.execute(
        "SELECT price FROM products WHERE product = 'Widget'"
    ).fetchall()
    assert len(rows) == 1 and abs(rows[0][0] - 12.99) < 1e-9
    # every order_item still resolves to exactly one price via the join
    prices = norm.execute(
        """
        SELECT DISTINCT p.price
        FROM order_items oi JOIN products p ON p.product = oi.product
        WHERE oi.product = 'Widget'
        """
    ).fetchall()
    assert len(prices) == 1
    norm.close()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
