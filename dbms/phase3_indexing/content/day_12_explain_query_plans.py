r"""
=============================================================================
Day 12 — Reading EXPLAIN QUERY PLAN: SEARCH vs SCAN, Selectivity, Cardinality
=============================================================================

Probed at: Google, Amazon, Stripe, Databricks — "this query is slow, here's the
plan, what's wrong?" is the single highest-yield indexing question. If you can
read a plan, you can diagnose 80% of real database performance problems.

Runs REAL SQL via `sqlite3`. `EXPLAIN QUERY PLAN` (EQP) shows HOW the engine
will execute a query without running it — the same instinct as reading a
Postgres `EXPLAIN (ANALYZE)` or a MySQL `EXPLAIN`.

-----------------------------------------------------------------------------
THE TWO WORDS THAT MATTER: SEARCH vs SCAN
-----------------------------------------------------------------------------
    SCAN t                     -> full table scan: read EVERY row. O(n). Bad on
                                  big tables when you wanted a few rows.
    SEARCH t USING INDEX ...    -> B+-tree seek: jump to matching rows. O(log n).
    SEARCH t USING COVERING ... -> seek AND answered from the index (no table hop)
    SEARCH t USING PRIMARY KEY  -> seek via the clustered key.

A SCAN is not ALWAYS bad: to read most of a table, scanning beats thrashing an
index with millions of random bookmark lookups. The planner weighs this using
SELECTIVITY.

-----------------------------------------------------------------------------
SELECTIVITY & CARDINALITY (why the planner sometimes IGNORES your index)
-----------------------------------------------------------------------------
- CARDINALITY = number of distinct values in a column.
- SELECTIVITY = fraction of rows a predicate keeps. `WHERE id = 7` is highly
  selective (~1 row); `WHERE is_active = 1` on a 50/50 column is unselective
  (~half the table).

An index helps most on a HIGHLY SELECTIVE predicate. Indexing a low-cardinality
column (e.g. boolean `is_active`) is often useless: the planner correctly
chooses a SCAN because fetching half the rows via random index lookups is slower
than reading them sequentially. This is why a naive "just add an index" doesn't
always help — and interviewers love to probe that you know it.

The planner needs STATISTICS to make this call. Run `ANALYZE` to populate
`sqlite_stat1`; Postgres autovacuum keeps `pg_statistic` fresh. Stale stats ->
bad plans. Naming ANALYZE / auto-analyze is a senior signal.

-----------------------------------------------------------------------------
HOW TO READ AN EQP TREE
-----------------------------------------------------------------------------
Each row is a node. Indentation / parent id shows nesting; a JOIN lists one line
per table in join order; subqueries and sorts show up too:

    SEARCH orders USING INDEX idx_orders_cust (cust_id=?)   <- driving table, seek
    SEARCH customers USING INTEGER PRIMARY KEY (rowid=?)     <- joined, per-row seek
    USE TEMP B-TREE FOR ORDER BY                             <- a sort the index
                                                                could have avoided
Red flags: "SCAN <big table>", "USE TEMP B-TREE FOR ORDER BY / GROUP BY",
"SCAN ... USING INDEX" (an index scan, not a seek — better than a table scan but
still every-row).
=============================================================================
"""

import sqlite3


def build_shop_db(n_orders: int = 20000, n_customers: int = 500) -> sqlite3.Connection:
    """Orders + customers. Deterministic data so plans are reproducible."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE customers (
            id     INTEGER PRIMARY KEY,
            name   TEXT NOT NULL,
            region TEXT NOT NULL
        );
        CREATE TABLE orders (
            id          INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            status      TEXT NOT NULL,     -- low cardinality: 'paid'/'pending'
            total       INTEGER NOT NULL,
            created_at  INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO customers (id, name, region) VALUES (?, ?, ?)",
        [(i, f"Cust {i}", ("US", "EU", "APAC")[i % 3]) for i in range(1, n_customers + 1)],
    )
    conn.executemany(
        "INSERT INTO orders (id, customer_id, status, total, created_at) VALUES (?, ?, ?, ?, ?)",
        [
            (i, (i % n_customers) + 1, "paid" if i % 2 == 0 else "pending",
             (i * 7) % 1000, 1_700_000_000 + i)
            for i in range(1, n_orders + 1)
        ],
    )
    conn.commit()
    return conn


def query_plan(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[str]:
    """EXPLAIN QUERY PLAN detail strings (importable, deterministic)."""
    return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()]


def plan_kind(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> str:
    """Classify the top-level access for `sql` as 'search', 'scan', or 'other'.

    Deterministic, importable summary used by demos and tests. Looks at the plan
    lines and reports whether the driving access is an index SEARCH (seek) or a
    full SCAN.
    """
    plan = query_plan(conn, sql, params)
    joined = " ".join(plan)
    if "SEARCH" in joined:
        return "search"
    if "SCAN" in joined:
        return "scan"
    return "other"


def demo_scan_becomes_search(conn: sqlite3.Connection) -> None:
    print("Demo 1: the same query, before and after adding the right index")
    q = "SELECT * FROM orders WHERE customer_id = ?"
    before = query_plan(conn, q, (7,))
    print(f"  no index -> {before}")
    assert plan_kind(conn, q, (7,)) == "scan"

    conn.execute("CREATE INDEX idx_orders_cust ON orders(customer_id)")
    conn.commit()
    after = query_plan(conn, q, (7,))
    print(f"  indexed  -> {after}")
    assert plan_kind(conn, q, (7,)) == "search"
    print("  -> full SCAN of 20k rows became an O(log n) index SEARCH")


def demo_low_selectivity_index_ignored(conn: sqlite3.Connection) -> None:
    print("Demo 2: an index on a LOW-selectivity column may be (correctly) ignored")
    # status is ~50/50 'paid'/'pending' -> a predicate keeping half the table.
    conn.execute("CREATE INDEX idx_orders_status ON orders(status)")
    conn.execute("ANALYZE")  # give the planner statistics to reason with
    conn.commit()
    plan = query_plan(conn, "SELECT * FROM orders WHERE status = ?", ("paid",))
    print(f"  WHERE status='paid' (matches ~50%) -> {plan}")
    # Reading half the rows by random index lookups is slower than a scan; the
    # planner keeps the SCAN. (Exact choice can vary by version/stats, so we just
    # show the plan and assert the index on a highly-selective col IS used.)
    sel = query_plan(conn, "SELECT * FROM orders WHERE customer_id = ? AND status = ?", (7, "paid"))
    print(f"  WHERE customer_id=7 AND status='paid' -> {sel}")
    assert any("SEARCH" in p for p in sel)
    print("  -> selective customer_id drives the seek; status is a residual filter")


def demo_covering_avoids_table(conn: sqlite3.Connection) -> None:
    print("Demo 3: a COVERING index turns a two-step lookup into one")
    conn.execute("CREATE INDEX idx_cust_total ON orders(customer_id, total)")
    conn.commit()
    plan = query_plan(conn, "SELECT customer_id, total FROM orders WHERE customer_id = ?", (7,))
    print(f"  SELECT customer_id,total WHERE customer_id=7 -> {plan}")
    assert any("COVERING INDEX" in p for p in plan)
    print("  -> answered entirely from the index; the orders table is never read")


def demo_order_by_temp_btree(conn: sqlite3.Connection) -> None:
    print("Demo 4: ORDER BY on an unindexed column forces a TEMP B-TREE sort")
    plan_sort = query_plan(conn, "SELECT * FROM orders ORDER BY total")
    print(f"  ORDER BY total (unindexed) -> {plan_sort}")
    assert any("TEMP B-TREE" in p or "SCAN" in p for p in plan_sort)

    # An index whose order matches ORDER BY lets the engine READ in order — no sort.
    conn.execute("CREATE INDEX idx_orders_created ON orders(created_at)")
    conn.commit()
    plan_nosort = query_plan(conn, "SELECT id FROM orders ORDER BY created_at")
    print(f"  ORDER BY created_at (indexed) -> {plan_nosort}")
    assert not any("TEMP B-TREE" in p for p in plan_nosort)
    print("  -> index provides pre-sorted order; the expensive sort disappears")


def demo_join_order(conn: sqlite3.Connection) -> None:
    print("Demo 5: reading a JOIN plan — one line per table, in join order")
    plan = query_plan(
        conn,
        """
        SELECT o.id, c.name
        FROM orders o
        JOIN customers c ON c.id = o.customer_id
        WHERE o.customer_id = ?
        """,
        (7,),
    )
    for line in plan:
        print(f"  {line}")
    # orders (alias o) seeks via its index; customers (c) via its PRIMARY KEY.
    assert any("SEARCH" in p and ("idx_" in p or "INDEX" in p) for p in plan)
    assert any("SEARCH" in p and "PRIMARY KEY" in p for p in plan)


def main() -> None:
    conn = build_shop_db()
    demo_scan_becomes_search(conn)
    print()
    demo_low_selectivity_index_ignored(conn)
    print()
    demo_covering_avoids_table(conn)
    print()
    demo_order_by_temp_btree(conn)
    print()
    demo_join_order(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - EXPLAIN QUERY PLAN shows HOW a query runs without running it. The verbs:
#   SEARCH = index seek (O(log n), good); SCAN = read every row (O(n)); COVERING
#   = answered from the index alone.
# - A SCAN isn't always a bug: for an UNSELECTIVE predicate (keeps most rows) a
#   sequential scan beats millions of random index lookups, so the planner skips
#   the index on purpose.
# - SELECTIVITY (fraction of rows kept) and CARDINALITY (distinct values) decide
#   whether an index pays off. Index high-cardinality / highly-selective columns;
#   a boolean/status column is usually a waste.
# - The planner needs fresh STATISTICS: run ANALYZE (SQLite) / rely on autovacuum
#   (Postgres). Stale stats cause bad plans — a classic production incident.
# - Red flags in a plan: "SCAN <big table>", "USE TEMP B-TREE FOR ORDER BY/GROUP
#   BY" (a sort an index could have provided), per-row lookups in a hot loop.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - PostgreSQL — Using EXPLAIN — reading a plan, seq scan vs index scan, and
#   the row/cost estimates the planner prints —
#   https://www.postgresql.org/docs/current/using-explain.html
# - SQLite — EXPLAIN QUERY PLAN — how to read SEARCH vs SCAN and the USING
#   INDEX / COVERING INDEX output — https://www.sqlite.org/eqp.html
# - Use The Index, Luke — "Execution Plans" — how selectivity and statistics
#   drive the planner's index-vs-scan decision across engines —
#   https://use-the-index-luke.com/sql/explain-plan
# - SQLite — The Query Optimizer Overview — the concrete rules SQLite uses to
#   pick an index or fall back to a scan —
#   https://www.sqlite.org/optoverview.html
# =============================================================================
