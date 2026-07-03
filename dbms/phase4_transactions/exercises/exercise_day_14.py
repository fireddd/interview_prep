"""
Exercise — Day 14: ACID & Transactions (BEGIN / COMMIT / ROLLBACK / SAVEPOINT)

Probed at: DE Shaw, Amazon, Stripe.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Using REAL sqlite3 (in-memory), implement an atomic `place_order` that:
  1. inserts a row into `orders`,
  2. decrements `products.stock` by the ordered quantity,
and commits ONLY if stock stays >= 0 (a CHECK constraint enforces it). If the
order would oversell, the WHOLE transaction must ROLLBACK so neither the order
row nor the stock change survives. Then add a `place_order_with_savepoint`
variant that reserves stock, uses a SAVEPOINT for an optional gift-wrap add-on,
and rolls back ONLY the add-on if it fails — keeping the base order.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What does ATOMICITY guarantee, and which SQL statements deliver it?
Q2. Why must you set `isolation_level=None` (autocommit) when you want to issue
    explicit BEGIN/COMMIT in Python's sqlite3?
Q3. What is a SAVEPOINT and how does ROLLBACK TO SAVEPOINT differ from ROLLBACK?
Q4. Durability: what has to happen on disk BEFORE COMMIT returns to the client,
    and what is that mechanism called?
Q5. In ACID, who enforces CONSISTENCY — the database or the application?

--- ANSWERS ---
A1. All statements in a transaction commit together or none do; a failure/abort
    leaves the DB as if the txn never ran. Delivered by BEGIN ... COMMIT, with
    ROLLBACK (explicit or on error) undoing partial work.
A2. pysqlite otherwise opens implicit transactions and auto-commits at its own
    discretion around DML, so your explicit BEGIN/COMMIT would fight it. With
    isolation_level=None the driver is in autocommit and only YOUR statements
    control transactions.
A3. A SAVEPOINT is a named marker inside an open transaction. ROLLBACK TO
    SAVEPOINT undoes work back to that marker but keeps the transaction OPEN and
    keeps earlier work; plain ROLLBACK aborts the ENTIRE transaction.
A4. The change must be written to a durable log (write-ahead log) and fsync'd to
    stable storage before COMMIT acknowledges. That is write-ahead logging (WAL /
    redo log); recovery REDOes committed and UNDOes uncommitted work.
A5. Both. The database enforces DECLARED constraints (PK/FK/CHECK/UNIQUE); the
    application is responsible for business invariants not expressed as
    constraints. A committed txn must leave every one of them satisfied.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

import sqlite3


def build_shop_db() -> sqlite3.Connection:
    """In-memory shop: products with a non-negative stock CHECK, plus orders."""
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE products (
            sku   TEXT PRIMARY KEY,
            stock INTEGER NOT NULL CHECK (stock >= 0)
        );
        CREATE TABLE orders (
            id       INTEGER PRIMARY KEY,
            sku      TEXT NOT NULL,
            qty      INTEGER NOT NULL CHECK (qty > 0),
            giftwrap INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (sku) REFERENCES products(sku)
        );
        """
    )
    conn.execute("INSERT INTO products (sku, stock) VALUES ('WIDGET', 5)")
    return conn


def place_order(conn: sqlite3.Connection, order_id: int, sku: str,
                qty: int) -> bool:
    """Atomically insert an order and decrement stock. Return True iff committed.

    On oversell (stock would go negative -> CHECK fails) roll back EVERYTHING.
    """
    # TODO(you): BEGIN; INSERT order; UPDATE stock; COMMIT. On IntegrityError,
    # rollback and return False.
    raise NotImplementedError


def place_order_with_savepoint(conn: sqlite3.Connection, order_id: int, sku: str,
                               qty: int, giftwrap_stock_cost: int) -> bool:
    """Place the base order, then try to add gift wrap inside a SAVEPOINT.

    If the gift-wrap step would oversell, ROLLBACK TO the savepoint (dropping only
    the add-on) and still COMMIT the base order. Return True iff the base order
    committed (regardless of whether gift wrap succeeded).
    """
    # TODO(you): BEGIN; place base order + decrement; SAVEPOINT gw; try the
    # extra decrement + set giftwrap=1; on failure ROLLBACK TO gw; COMMIT.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_place_order(conn, order_id, sku, qty):
    conn.execute("BEGIN")
    try:
        conn.execute(
            "INSERT INTO orders (id, sku, qty) VALUES (?, ?, ?)",
            (order_id, sku, qty),
        )
        conn.execute(
            "UPDATE products SET stock = stock - ? WHERE sku = ?", (qty, sku)
        )
        conn.execute("COMMIT")
        return True
    except sqlite3.IntegrityError:
        conn.rollback()
        return False


def _ref_place_order_with_savepoint(conn, order_id, sku, qty, giftwrap_stock_cost):
    conn.execute("BEGIN")
    try:
        conn.execute(
            "INSERT INTO orders (id, sku, qty) VALUES (?, ?, ?)",
            (order_id, sku, qty),
        )
        conn.execute(
            "UPDATE products SET stock = stock - ? WHERE sku = ?", (qty, sku)
        )
    except sqlite3.IntegrityError:
        conn.rollback()  # base order itself oversold -> nothing survives
        return False

    # Optional add-on, isolated by a savepoint.
    conn.execute("SAVEPOINT gw")
    try:
        conn.execute(
            "UPDATE products SET stock = stock - ? WHERE sku = ?",
            (giftwrap_stock_cost, sku),
        )
        conn.execute("UPDATE orders SET giftwrap = 1 WHERE id = ?", (order_id,))
        conn.execute("RELEASE SAVEPOINT gw")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK TO SAVEPOINT gw")  # drop ONLY the add-on
        conn.execute("RELEASE SAVEPOINT gw")
    conn.execute("COMMIT")
    return True


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- place_order: happy path commits both legs --------------------------
    conn = build_shop_db()
    assert _ref_place_order(conn, 1, "WIDGET", 3) is True
    assert conn.execute("SELECT stock FROM products WHERE sku='WIDGET'").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1

    # --- place_order: oversell rolls back EVERYTHING ------------------------
    assert _ref_place_order(conn, 2, "WIDGET", 99) is False   # only 2 left
    assert conn.execute("SELECT stock FROM products WHERE sku='WIDGET'").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1  # no order 2
    conn.close()

    # --- savepoint: base order kept, add-on rolled back on oversell ---------
    conn = build_shop_db()  # stock = 5
    # Base order of 4 (stock -> 1). Gift wrap costs 3 -> would go to -2 -> fails.
    ok = _ref_place_order_with_savepoint(conn, 10, "WIDGET", 4, giftwrap_stock_cost=3)
    assert ok is True                                        # base order survived
    assert conn.execute("SELECT stock FROM products WHERE sku='WIDGET'").fetchone()[0] == 1
    row = conn.execute("SELECT qty, giftwrap FROM orders WHERE id=10").fetchone()
    assert row == (4, 0)                                     # order kept, no giftwrap
    conn.close()

    # --- savepoint: add-on succeeds when there is room ----------------------
    conn = build_shop_db()  # stock = 5
    ok = _ref_place_order_with_savepoint(conn, 11, "WIDGET", 2, giftwrap_stock_cost=1)
    assert ok is True
    assert conn.execute("SELECT stock FROM products WHERE sku='WIDGET'").fetchone()[0] == 2  # 5-2-1
    row = conn.execute("SELECT qty, giftwrap FROM orders WHERE id=11").fetchone()
    assert row == (2, 1)                                     # giftwrap applied
    conn.close()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
