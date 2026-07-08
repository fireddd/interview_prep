"""
=============================================================================
Day 6 — JOINs: INNER, LEFT, RIGHT, FULL, CROSS, SELF, and the anti/semi joins
=============================================================================

Probed at: Uber, Amazon, Meta, Airbnb — joins are the single most-tested SQL
skill. If you can reason about what a LEFT JOIN does to unmatched rows and when
NOT EXISTS beats NOT IN, you clear most SQL screens.

A JOIN combines rows from two relations on a predicate. The join TYPE decides
what happens to rows that find NO match on the other side.

    INNER : keep only matched pairs.
    LEFT  : all left rows; right columns NULL where no match.
    RIGHT : all right rows; left columns NULL where no match. (= LEFT flipped)
    FULL  : all rows from both; NULLs on whichever side is missing.
    CROSS : cartesian product, every left row x every right row (no predicate).

    customers          orders
    +----+-------+      +----+-------------+--------+
    | id | name  |      | id | customer_id | amount |
    +----+-------+      +----+-------------+--------+
    | 1  | Ann   | ---- | 10 | 1           | 50     |
    | 2  | Bo    |      | 11 | 1           | 20     |
    | 3  | Cy    |      | 12 | 2           | 99     |
    +----+-------+      | 13 | 99 (orphan) | 15     |
       ^ Cy has no order        ^ points at no customer

    INNER JOIN -> Ann,Ann,Bo (3 rows). Cy dropped; orphan order 13 dropped.
    LEFT  JOIN customers->orders -> +Cy with NULL order. Orphan still dropped.
    RIGHT JOIN customers->orders -> +orphan order with NULL customer.
    FULL  JOIN -> Cy (no order) AND orphan order (no customer), both kept.

-----------------------------------------------------------------------------
ANTI-JOIN and SEMI-JOIN — name them, interviewers do
-----------------------------------------------------------------------------
SEMI-JOIN: rows of A that HAVE a match in B, returned ONCE (no B columns, no
row multiplication). Spelled `WHERE EXISTS (...)`.
ANTI-JOIN: rows of A that have NO match in B. Spelled `WHERE NOT EXISTS (...)`.
Prefer NOT EXISTS over NOT IN for anti-joins — NOT IN breaks on NULLs (Day 5).

-----------------------------------------------------------------------------
ENGINE NOTE — RIGHT / FULL JOIN in SQLite
-----------------------------------------------------------------------------
SQLite only gained RIGHT JOIN and FULL OUTER JOIN in version 3.39 (2022).
Older SQLite (and interview whiteboards where you're unsure of the engine) need
you to EMULATE them:
    RIGHT JOIN a b  ==  b LEFT JOIN a  (just swap the tables)
    FULL  JOIN a b  ==  (a LEFT JOIN b) UNION (b LEFT JOIN a with a-side NULL)
This lesson shows BOTH the native form (our SQLite supports it) and the portable
emulation, and asserts they return identical results.
=============================================================================
"""

import sqlite3


def build_orders_db() -> sqlite3.Connection:
    """Customers + orders with one customer that never ordered (Cy) and one
    orphan order pointing at a non-existent customer (99). Those two rows are
    what make outer joins observably different from inner."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE customers (
            id   INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            mgr_id INTEGER            -- self-reference for the SELF JOIN demo
        );
        CREATE TABLE orders (
            id          INTEGER PRIMARY KEY,
            customer_id INTEGER,      -- deliberately NOT enforced (orphan allowed)
            amount      INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO customers (id, name, mgr_id) VALUES (?,?,?)",
        [(1, "Ann", None), (2, "Bo", 1), (3, "Cy", 1)],
    )
    conn.executemany(
        "INSERT INTO orders (id, customer_id, amount) VALUES (?,?,?)",
        [(10, 1, 50), (11, 1, 20), (12, 2, 99), (13, 99, 15)],  # 13 = orphan
    )
    conn.commit()
    return conn


def customers_without_orders(conn: sqlite3.Connection) -> list[str]:
    """Anti-join via NOT EXISTS: names of customers who never placed an order.

    Importable + deterministic. NOT EXISTS is the null-safe way to do this
    (NOT IN would misbehave if customer_id had NULLs).
    """
    rows = conn.execute(
        """
        SELECT c.name
        FROM customers c
        WHERE NOT EXISTS (
            SELECT 1 FROM orders o WHERE o.customer_id = c.id
        )
        ORDER BY c.name
        """
    ).fetchall()
    return [r[0] for r in rows]


def demo_inner_join(conn: sqlite3.Connection) -> None:
    print("Demo 1: INNER JOIN keeps only matched pairs")
    rows = conn.execute(
        """
        SELECT c.name, o.amount
        FROM customers c
        JOIN orders o ON o.customer_id = c.id
        ORDER BY c.name, o.amount
        """
    ).fetchall()
    print(f"  matched (name, amount): {rows}")
    # Cy (no order) and order 13 (orphan) both absent.
    assert ("Cy", None) not in rows
    assert len(rows) == 3


def demo_left_join(conn: sqlite3.Connection) -> None:
    print("Demo 2: LEFT JOIN keeps ALL customers; unmatched -> NULL right side")
    rows = conn.execute(
        """
        SELECT c.name, o.amount
        FROM customers c
        LEFT JOIN orders o ON o.customer_id = c.id
        ORDER BY c.name, o.amount
        """
    ).fetchall()
    print(f"  (name, amount): {rows}")
    assert ("Cy", None) in rows      # Cy preserved with NULL amount

    # The idiom: LEFT JOIN + "WHERE right IS NULL" is an anti-join.
    only_cy = conn.execute(
        """
        SELECT c.name
        FROM customers c
        LEFT JOIN orders o ON o.customer_id = c.id
        WHERE o.id IS NULL
        """
    ).fetchall()
    print(f"  LEFT JOIN ... WHERE o.id IS NULL (anti-join): {[r[0] for r in only_cy]}")
    assert only_cy == [("Cy",)]


def demo_right_join_native_vs_emulated(conn: sqlite3.Connection) -> None:
    print("Demo 3: RIGHT JOIN (native, SQLite>=3.39) == LEFT JOIN with tables swapped")
    native = conn.execute(
        """
        SELECT c.name, o.id
        FROM customers c
        RIGHT JOIN orders o ON o.customer_id = c.id
        ORDER BY o.id
        """
    ).fetchall()
    emulated = conn.execute(
        """
        SELECT c.name, o.id
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        ORDER BY o.id
        """
    ).fetchall()
    print(f"  native RIGHT JOIN : {native}")
    print(f"  emulated (swap)   : {emulated}")
    # Orphan order 13 kept with NULL customer name in both.
    assert native == emulated
    assert (None, 13) in native


def demo_full_join_native_vs_emulated(conn: sqlite3.Connection) -> None:
    print("Demo 4: FULL OUTER JOIN keeps unmatched rows from BOTH sides")
    native = conn.execute(
        """
        SELECT c.name, o.id
        FROM customers c
        FULL JOIN orders o ON o.customer_id = c.id
        ORDER BY c.name, o.id
        """
    ).fetchall()
    # Portable emulation: LEFT JOIN UNION the right-only rows.
    emulated = conn.execute(
        """
        SELECT c.name AS cname, o.id AS oid
        FROM customers c
        LEFT JOIN orders o ON o.customer_id = c.id
        UNION
        SELECT c.name AS cname, o.id AS oid
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE c.id IS NULL          -- only the right-only (orphan) rows
        ORDER BY cname, oid
        """
    ).fetchall()
    print(f"  native FULL JOIN : {native}")
    print(f"  emulated (UNION) : {emulated}")
    assert set(native) == set(emulated)
    assert ("Cy", None) in native and (None, 13) in native


def demo_cross_join(conn: sqlite3.Connection) -> None:
    print("Demo 5: CROSS JOIN = cartesian product (every pair)")
    n_cust = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    n_ord = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    pairs = conn.execute(
        "SELECT COUNT(*) FROM customers CROSS JOIN orders"
    ).fetchone()[0]
    print(f"  {n_cust} customers x {n_ord} orders = {pairs} pairs")
    assert pairs == n_cust * n_ord


def demo_self_join(conn: sqlite3.Connection) -> None:
    print("Demo 6: SELF JOIN — a table joined to itself (employee -> manager)")
    rows = conn.execute(
        """
        SELECT e.name AS report, m.name AS manager
        FROM customers e
        JOIN customers m ON e.mgr_id = m.id
        ORDER BY e.name
        """
    ).fetchall()
    print(f"  (report, manager): {rows}")
    assert ("Bo", "Ann") in rows and ("Cy", "Ann") in rows


def demo_semi_and_anti(conn: sqlite3.Connection) -> None:
    print("Demo 7: SEMI-JOIN (EXISTS) vs ANTI-JOIN (NOT EXISTS)")
    have_ordered = conn.execute(
        """
        SELECT c.name
        FROM customers c
        WHERE EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id)
        ORDER BY c.name
        """
    ).fetchall()
    never = customers_without_orders(conn)
    print(f"  SEMI  (EXISTS)     -> {[r[0] for r in have_ordered]} (each ONCE, no dup)")
    print(f"  ANTI  (NOT EXISTS) -> {never}")
    # Ann has 2 orders but appears ONCE — semi-join does not multiply rows.
    assert [r[0] for r in have_ordered] == ["Ann", "Bo"]
    assert never == ["Cy"]


def main() -> None:
    conn = build_orders_db()
    demo_inner_join(conn)
    print()
    demo_left_join(conn)
    print()
    demo_right_join_native_vs_emulated(conn)
    print()
    demo_full_join_native_vs_emulated(conn)
    print()
    demo_cross_join(conn)
    print()
    demo_self_join(conn)
    print()
    demo_semi_and_anti(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The join TYPE only matters for UNMATCHED rows: INNER drops them, LEFT/RIGHT
#   keep one side, FULL keeps both, filling the missing side with NULLs.
# - RIGHT JOIN a b is just b LEFT JOIN a; FULL JOIN is a LEFT JOIN UNION the
#   right-only rows. Know the emulation — SQLite only got native RIGHT/FULL in 3.39.
# - CROSS JOIN is the cartesian product (N x M rows); it's the join with no ON
#   predicate. An INNER JOIN is a CROSS JOIN then filtered by ON.
# - SELF JOIN aliases one table twice to relate a row to another row in the same
#   table (employee->manager, event->prior event).
# - SEMI-JOIN (EXISTS) = "A rows that have a match", returned ONCE (no row
#   multiplication). ANTI-JOIN (NOT EXISTS) = "A rows with no match".
# - For anti-joins prefer NOT EXISTS or LEFT JOIN...WHERE right IS NULL; avoid
#   NOT IN, which silently returns nothing when the subquery contains a NULL.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Use-The-Index-Luke — "The Join Operation" — nested-loop/hash/merge joins
#   and how join type drives performance —
#   https://use-the-index-luke.com/sql/join
# - PostgreSQL — "Joins Between Tables" (tutorial) — INNER/LEFT/RIGHT/FULL and
#   self joins worked by example —
#   https://www.postgresql.org/docs/current/tutorial-join.html
# - boringSQL, "The NULL in your NOT IN" — why NOT IN silently returns nothing
#   on a NULL and NOT EXISTS is the safe anti-join —
#   https://boringsql.com/posts/not-in-null/
# =============================================================================
