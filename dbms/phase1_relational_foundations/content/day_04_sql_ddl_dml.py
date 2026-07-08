"""
=============================================================================
Day 4 — SQL DDL & DML (the working vocabulary)
=============================================================================

Probed at: every backend SWE loop — the baseline "can you actually write SQL".

DDL (Data Definition Language) shapes the schema: CREATE / ALTER / DROP.
DML (Data Manipulation Language) moves data: INSERT / UPDATE / DELETE (and
SELECT, the star of Phase 2). This lesson runs all of it on real `sqlite3`.

-----------------------------------------------------------------------------
TYPES & SQLITE'S "TYPE AFFINITY" GOTCHA
-----------------------------------------------------------------------------
Most engines are strictly typed: a column declared INTEGER stores only integers.
SQLite uses TYPE AFFINITY — a column has a *preferred* type but will store
whatever you give it (a "flexible typing" quirk unique among mainstream engines).
Say this in an interview to show you know SQLite ≠ Postgres/MySQL. For our demos
we stay well-typed, so behavior matches a real engine.

-----------------------------------------------------------------------------
INSERT ... ON CONFLICT  (UPSERT)  — the one everyone asks about
-----------------------------------------------------------------------------
"Insert this row, but if it already exists, update it instead." UPSERT does it
atomically in one statement instead of a racy SELECT-then-INSERT-or-UPDATE.

    INSERT INTO inventory (sku, qty) VALUES ('A1', 3)
    ON CONFLICT (sku) DO UPDATE SET qty = qty + excluded.qty;
                                                 ^^^^^^^^ the row you TRIED to insert

SQLite & Postgres spell it `ON CONFLICT ... DO UPDATE`; MySQL spells it
`ON DUPLICATE KEY UPDATE`. Same idea, know both names.
=============================================================================
"""

import sqlite3


def build_inventory_db() -> sqlite3.Connection:
    """In-memory inventory DB. `sku` is UNIQUE so UPSERT has a conflict target."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE inventory (
            sku   TEXT PRIMARY KEY,      -- natural key; also the conflict target
            name  TEXT NOT NULL,
            qty   INTEGER NOT NULL DEFAULT 0 CHECK (qty >= 0),
            price REAL NOT NULL CHECK (price >= 0)
        );
        """
    )
    conn.execute(
        "INSERT INTO inventory (sku, name, qty, price) VALUES ('A1', 'Widget', 0, 9.99)"
    )
    conn.commit()
    return conn


def stock_after_upsert(conn: sqlite3.Connection, sku: str, add: int,
                       then_add: int) -> int:
    """Upsert `sku` twice (adding qty each time) and return the final quantity.

    Demonstrates that ON CONFLICT DO UPDATE accumulates instead of erroring on
    the second insert of the same key.
    """
    stmt = """
        INSERT INTO inventory (sku, name, qty, price)
        VALUES (?, 'Widget', ?, 9.99)
        ON CONFLICT (sku) DO UPDATE SET qty = qty + excluded.qty
    """
    conn.execute(stmt, (sku, add))
    conn.execute(stmt, (sku, then_add))
    conn.commit()
    return conn.execute(
        "SELECT qty FROM inventory WHERE sku = ?", (sku,)
    ).fetchone()[0]


def demo_ddl_alter(conn: sqlite3.Connection) -> None:
    print("Demo 1: DDL — ALTER TABLE adds a column to an existing relation")
    conn.execute("ALTER TABLE inventory ADD COLUMN reorder_level INTEGER DEFAULT 5")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(inventory)").fetchall()]
    print(f"  columns now: {cols}")


def demo_insert_update_delete(conn: sqlite3.Connection) -> None:
    print("Demo 2: DML — INSERT, UPDATE, DELETE")
    conn.execute(
        "INSERT INTO inventory (sku, name, qty, price) VALUES ('B2', 'Gadget', 10, 19.99)"
    )
    conn.execute("UPDATE inventory SET price = 17.99 WHERE sku = 'B2'")
    conn.commit()
    price = conn.execute("SELECT price FROM inventory WHERE sku = 'B2'").fetchone()[0]
    print(f"  B2 price after UPDATE = {price}")
    conn.execute("DELETE FROM inventory WHERE sku = 'B2'")
    conn.commit()
    gone = conn.execute("SELECT COUNT(*) FROM inventory WHERE sku = 'B2'").fetchone()[0]
    print(f"  rows for B2 after DELETE = {gone}")


def demo_check_constraint(conn: sqlite3.Connection) -> None:
    print("Demo 3: a CHECK constraint enforces a domain rule (qty >= 0)")
    try:
        conn.execute("UPDATE inventory SET qty = -1 WHERE sku = 'A1'")
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        print(f"  qty = -1 rejected -> IntegrityError: {e}")


def demo_upsert(conn: sqlite3.Connection) -> None:
    print("Demo 4: UPSERT — insert-or-accumulate in one atomic statement")
    qty = stock_after_upsert(conn, sku="A1", add=3, then_add=4)
    print(f"  two upserts of +3 then +4 on A1 -> qty = {qty} (not an error)")


def main() -> None:
    conn = build_inventory_db()
    demo_ddl_alter(conn)
    print()
    demo_insert_update_delete(conn)
    print()
    demo_check_constraint(conn)
    print()
    demo_upsert(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - DDL shapes the schema (CREATE/ALTER/DROP); DML changes rows (INSERT/UPDATE/
#   DELETE). SELECT is DML too but earns its own phase.
# - Constraints (NOT NULL, UNIQUE, CHECK, DEFAULT, FOREIGN KEY) push invariants
#   INTO the database so bad data cannot exist regardless of which app writes it.
# - UPSERT (`INSERT ... ON CONFLICT DO UPDATE`, MySQL: `ON DUPLICATE KEY UPDATE`)
#   is the atomic insert-or-update — it replaces a racy read-then-write.
# - SQLite quirks worth naming: flexible TYPE AFFINITY (vs strict typing in
#   Postgres/MySQL) and FK enforcement off by default.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - PostgreSQL — "Constraints" (DDL) — PRIMARY KEY, UNIQUE, NOT NULL, CHECK,
#   and FOREIGN KEY with ON DELETE actions —
#   https://www.postgresql.org/docs/current/ddl-constraints.html
# - SQLite — "UPSERT" — exact ON CONFLICT ... DO UPDATE syntax and the
#   `excluded.` pseudo-table — https://www.sqlite.org/lang_upsert.html
# - PostgreSQL — "INSERT" reference — the ON CONFLICT clause for UPSERT —
#   https://www.postgresql.org/docs/current/sql-insert.html
# =============================================================================
