"""
=============================================================================
CAPSTONE — E-commerce Schema Lab (design, index, analyze, and fix a race)
=============================================================================

Probed at: Amazon, Uber, Stripe, Databricks — the end-to-end "design and
operate a real schema" round that ties Phase 5 together.

This capstone is REAL SQL on `sqlite3` (in-memory), no external anything. You
will: (1) design a normalized e-commerce schema (users / products / orders /
order_items) with keys and constraints; (2) add the indexes that make the hot
queries fast and read EXPLAIN QUERY PLAN to prove the index is used; (3) run
analytical queries — top products by revenue and revenue-per-day with a WINDOW
FUNCTION running total; (4) reproduce a LOST UPDATE anomaly on inventory and fix
it two ways (atomic decrement and optimistic compare-and-swap).

Everything is asserted, deterministic, and exits 0.

-----------------------------------------------------------------------------
SCHEMA (3NF-ish; surrogate PKs + FKs)
-----------------------------------------------------------------------------
  users(id PK, email UNIQUE, name)
  products(id PK, name, price_cents, stock)          -- money in integer cents
  orders(id PK, user_id FK->users, created_day)      -- 'YYYY-MM-DD' text
  order_items(order_id FK->orders, product_id FK->products,
              qty, unit_price_cents, PK(order_id, product_id))  -- junction table

order_items is the classic M:N junction between orders and products, with a
COMPOSITE primary key and the price CAPTURED at sale time (unit_price_cents) so
later price changes don't rewrite history — an interview-favorite modeling point.

-----------------------------------------------------------------------------
THE LOST UPDATE ANOMALY (Phase 4 concurrency, made concrete on inventory)
-----------------------------------------------------------------------------
Two checkouts both read stock=1, both compute 1-1=0 in the app, both write 0 —
two units sold but stock only dropped by one. One update was LOST. The fix is to
never read-modify-write in the app: either push the arithmetic into ONE atomic
SQL statement (`SET stock = stock - 1 WHERE stock > 0`) or use OPTIMISTIC
concurrency (`WHERE stock = <expected>`; a 0-rowcount update means someone beat
you — retry). We demonstrate the anomaly and both fixes on real sqlite3.
=============================================================================
"""

from __future__ import annotations

import sqlite3


# --- Schema + seed data ------------------------------------------------------

def build_schema() -> sqlite3.Connection:
    """Create the in-memory e-commerce DB with keys, constraints, and indexes."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")           # SQLite: off by default!
    conn.executescript(
        """
        CREATE TABLE users (
            id    INTEGER PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            name  TEXT NOT NULL
        );

        CREATE TABLE products (
            id          INTEGER PRIMARY KEY,
            name        TEXT NOT NULL,
            price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
            stock       INTEGER NOT NULL CHECK (stock >= 0)
        );

        CREATE TABLE orders (
            id          INTEGER PRIMARY KEY,
            user_id     INTEGER NOT NULL REFERENCES users(id),
            created_day TEXT NOT NULL              -- 'YYYY-MM-DD'
        );

        CREATE TABLE order_items (
            order_id         INTEGER NOT NULL REFERENCES orders(id),
            product_id       INTEGER NOT NULL REFERENCES products(id),
            qty              INTEGER NOT NULL CHECK (qty > 0),
            unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
            PRIMARY KEY (order_id, product_id)     -- composite key on the junction
        );

        -- Indexes for the hot access paths:
        CREATE INDEX idx_orders_day       ON orders(created_day);      -- daily rollups
        CREATE INDEX idx_orders_user      ON orders(user_id);          -- a user's orders
        CREATE INDEX idx_items_product    ON order_items(product_id);  -- product -> sales
        """
    )
    _seed(conn)
    return conn


def _seed(conn: sqlite3.Connection) -> None:
    """Deterministic sample data: 3 users, 4 products, orders across 3 days."""
    conn.executemany(
        "INSERT INTO users (id, email, name) VALUES (?, ?, ?)",
        [(1, "ada@x.io", "Ada"), (2, "grace@x.io", "Grace"), (3, "linus@x.io", "Linus")],
    )
    conn.executemany(
        "INSERT INTO products (id, name, price_cents, stock) VALUES (?, ?, ?, ?)",
        [
            (1, "Keyboard", 8000, 100),
            (2, "Mouse", 2500, 100),
            (3, "Monitor", 30000, 100),
            (4, "USB Cable", 500, 100),
        ],
    )
    conn.executemany(
        "INSERT INTO orders (id, user_id, created_day) VALUES (?, ?, ?)",
        [
            (1, 1, "2026-06-01"),
            (2, 2, "2026-06-01"),
            (3, 1, "2026-06-02"),
            (4, 3, "2026-06-03"),
        ],
    )
    # order_items: (order, product, qty, unit_price captured at sale time)
    conn.executemany(
        "INSERT INTO order_items VALUES (?, ?, ?, ?)",
        [
            (1, 1, 1, 8000), (1, 2, 2, 2500),           # order 1: kbd + 2 mice
            (2, 3, 1, 30000),                            # order 2: monitor
            (3, 2, 1, 2500), (3, 4, 3, 500),             # order 3: mouse + 3 cables
            (4, 1, 2, 8000), (4, 3, 1, 30000),           # order 4: 2 kbd + monitor
        ],
    )
    conn.commit()


# --- Analytical queries (importable helpers) --------------------------------

def top_products_by_revenue(conn: sqlite3.Connection, limit: int = 3) -> list[tuple]:
    """Return [(product_name, revenue_cents, units), ...] ranked by revenue.

    Revenue = SUM(qty * unit_price_cents) captured at sale time. Joins the
    junction table back to products.
    """
    return conn.execute(
        """
        SELECT p.name,
               SUM(oi.qty * oi.unit_price_cents) AS revenue_cents,
               SUM(oi.qty)                        AS units
        FROM order_items oi
        JOIN products p ON p.id = oi.product_id
        GROUP BY p.id
        ORDER BY revenue_cents DESC, p.name
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def revenue_per_day_running(conn: sqlite3.Connection) -> list[tuple]:
    """Return [(day, daily_cents, running_total_cents), ...] using a WINDOW
    FUNCTION for the cumulative running total (SQLite >= 3.25).
    """
    return conn.execute(
        """
        WITH daily AS (
            SELECT o.created_day AS day,
                   SUM(oi.qty * oi.unit_price_cents) AS daily_cents
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.id
            GROUP BY o.created_day
        )
        SELECT day,
               daily_cents,
               SUM(daily_cents) OVER (ORDER BY day
                                      ROWS BETWEEN UNBOUNDED PRECEDING
                                      AND CURRENT ROW) AS running_total_cents
        FROM daily
        ORDER BY day
        """
    ).fetchall()


def uses_index(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> bool:
    """Importable helper: does the planner use an INDEX for this query?
    Reads EXPLAIN QUERY PLAN and looks for a 'USING INDEX' step.
    """
    plan = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
    # SQLite phrases it "USING INDEX ..." or "USING COVERING INDEX ..."; either
    # means the planner is using an index rather than a full table scan.
    return any("USING" in row[-1] and "INDEX" in row[-1] for row in plan)


# --- Lost-update anomaly and its fixes --------------------------------------

def checkout_lost_update(conn: sqlite3.Connection, product_id: int) -> None:
    """ANTIPATTERN: two sessions read-modify-write stock in the app layer.

    Both read the same stock, both compute new = stock - 1, both write it back.
    Net effect: two sales, but stock drops by only ONE. The second write clobbers
    the first — a classic LOST UPDATE.
    """
    # Session A reads stock into the app.
    stock_a = conn.execute(
        "SELECT stock FROM products WHERE id = ?", (product_id,)
    ).fetchone()[0]
    # Session B reads the SAME value (interleaved, before A wrote back).
    stock_b = conn.execute(
        "SELECT stock FROM products WHERE id = ?", (product_id,)
    ).fetchone()[0]
    # Both write back their own computed value.
    conn.execute("UPDATE products SET stock = ? WHERE id = ?", (stock_a - 1, product_id))
    conn.execute("UPDATE products SET stock = ? WHERE id = ?", (stock_b - 1, product_id))
    conn.commit()


def checkout_atomic(conn: sqlite3.Connection, product_id: int) -> bool:
    """FIX 1: do the arithmetic in ONE atomic statement. No app-side read.

    `SET stock = stock - 1 WHERE stock > 0` — the engine reads and writes under
    a single row lock, so concurrent decrements cannot lose each other. Returns
    True if a unit was decremented (rowcount == 1), False if out of stock.
    """
    cur = conn.execute(
        "UPDATE products SET stock = stock - 1 WHERE id = ? AND stock > 0",
        (product_id,),
    )
    conn.commit()
    return cur.rowcount == 1


def checkout_optimistic(conn: sqlite3.Connection, product_id: int,
                        expected_stock: int) -> bool:
    """FIX 2: OPTIMISTIC concurrency (compare-and-swap). Update only if the row
    still holds the value you read (`WHERE stock = expected`). A 0-row result
    means someone changed it first — the caller should re-read and retry.
    Returns True on success, False on a lost race (caller retries).
    """
    cur = conn.execute(
        "UPDATE products SET stock = stock - 1 WHERE id = ? AND stock = ?",
        (product_id, expected_stock),
    )
    conn.commit()
    return cur.rowcount == 1


# --- Demos ------------------------------------------------------------------

def demo_indexes_used() -> None:
    print("Demo 1: EXPLAIN QUERY PLAN confirms the daily index is used")
    conn = build_schema()
    sql = "SELECT id FROM orders WHERE created_day = ?"
    plan = conn.execute("EXPLAIN QUERY PLAN " + sql, ("2026-06-01",)).fetchall()
    print(f"  plan: {plan[0][-1]}")
    assert uses_index(conn, sql, ("2026-06-01",)), "expected an index scan"
    conn.close()


def demo_top_products() -> None:
    print("Demo 2: top products by captured-at-sale revenue")
    conn = build_schema()
    rows = top_products_by_revenue(conn, limit=3)
    for name, revenue, units in rows:
        print(f"  {name:9s} revenue=${revenue/100:>8.2f}  units={units}")
    # Monitor: 30000*1 (order2) + 30000*1 (order4) = 60000
    # Keyboard: 8000*1 (order1) + 8000*2 (order4) = 24000
    assert rows[0][0] == "Monitor" and rows[0][1] == 60000
    assert rows[1][0] == "Keyboard" and rows[1][1] == 24000
    conn.close()


def demo_revenue_running_total() -> None:
    print("Demo 3: revenue per day with a WINDOW FUNCTION running total")
    conn = build_schema()
    rows = revenue_per_day_running(conn)
    for day, daily, running in rows:
        print(f"  {day}  daily=${daily/100:>8.2f}  running=${running/100:>8.2f}")
    # day1: order1 (8000+5000)=13000 + order2 30000 = 43000
    # day2: order3 (2500+1500)=4000  -> running 47000
    # day3: order4 (16000+30000)=46000 -> running 93000
    assert rows[0] == ("2026-06-01", 43000, 43000)
    assert rows[1] == ("2026-06-02", 4000, 47000)
    assert rows[2] == ("2026-06-03", 46000, 93000)
    # Running total is monotonically non-decreasing.
    assert all(rows[i][2] <= rows[i + 1][2] for i in range(len(rows) - 1))
    conn.close()


def demo_lost_update_and_fixes() -> None:
    print("Demo 4: reproduce a LOST UPDATE, then fix it two ways")
    # --- The anomaly: two decrements, stock drops by only 1 ---
    conn = build_schema()
    start = conn.execute("SELECT stock FROM products WHERE id=1").fetchone()[0]
    checkout_lost_update(conn, product_id=1)
    after_bad = conn.execute("SELECT stock FROM products WHERE id=1").fetchone()[0]
    print(f"  ANOMALY: start={start}, two checkouts -> stock={after_bad} "
          f"(should be {start-2}; one update LOST)")
    assert after_bad == start - 1                   # BUG: lost one decrement
    conn.close()

    # --- Fix 1: atomic decrement (two checkouts drop stock by 2) ---
    conn = build_schema()
    assert checkout_atomic(conn, 1) is True
    assert checkout_atomic(conn, 1) is True
    after_atomic = conn.execute("SELECT stock FROM products WHERE id=1").fetchone()[0]
    print(f"  FIX 1 (atomic): two checkouts -> stock={after_atomic} (correct)")
    assert after_atomic == start - 2
    # And it refuses to oversell at zero stock:
    conn.execute("UPDATE products SET stock = 0 WHERE id = 1")
    conn.commit()
    assert checkout_atomic(conn, 1) is False         # rowcount 0 -> out of stock
    print("  FIX 1 also blocks overselling at stock=0 (rowcount 0 -> reject)")
    conn.close()

    # --- Fix 2: optimistic compare-and-swap detects the race ---
    conn = build_schema()
    expected = conn.execute("SELECT stock FROM products WHERE id=1").fetchone()[0]
    # Session A wins with the expected value...
    assert checkout_optimistic(conn, 1, expected_stock=expected) is True
    # Session B used the STALE expected value -> CAS fails, must retry.
    assert checkout_optimistic(conn, 1, expected_stock=expected) is False
    print("  FIX 2 (optimistic CAS): stale expected value -> update rejected, retry")
    # Retry with the fresh value succeeds.
    fresh = conn.execute("SELECT stock FROM products WHERE id=1").fetchone()[0]
    assert checkout_optimistic(conn, 1, expected_stock=fresh) is True
    after_opt = conn.execute("SELECT stock FROM products WHERE id=1").fetchone()[0]
    assert after_opt == start - 2                    # two real decrements applied
    print(f"  FIX 2 after retry: stock={after_opt} (correct)")
    conn.close()


def main() -> None:
    demo_indexes_used()
    print()
    demo_top_products()
    print()
    demo_revenue_running_total()
    print()
    demo_lost_update_and_fixes()
    print("\nCapstone passed: schema + indexes + analytics + concurrency fix (real sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Model M:N with a junction table (order_items) carrying a COMPOSITE PK and
#   the price CAPTURED at sale time, so later price changes never rewrite history.
# - Index the hot access paths (created_day, user_id, product_id) and PROVE it
#   with EXPLAIN QUERY PLAN 'USING INDEX' rather than trusting it blindly.
# - Window functions (SUM(...) OVER (ORDER BY ...)) compute running totals and
#   rankings in one pass — SQLite has them since 3.25, like Postgres/MySQL 8.
# - The lost-update anomaly comes from read-modify-write in the APP. Kill it by
#   pushing arithmetic into one atomic statement (SET stock = stock - 1 WHERE
#   stock > 0) or optimistic CAS (WHERE stock = expected; 0 rows -> retry).
# - Money in integer cents (never float), constraints in the schema (CHECK,
#   UNIQUE, FK), and correctness under concurrency are what separate a toy schema
#   from one an interviewer trusts you to run in production.
# =============================================================================
