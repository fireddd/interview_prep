"""
=============================================================================
Day 7 — Aggregation: GROUP BY, HAVING, and the COUNT/NULL caveats
=============================================================================

Probed at: Amazon, Meta, Stripe, Databricks — "give me revenue per category,
but only categories over $X" is the canonical analytics screen. Getting it
right means knowing WHERE vs HAVING and what the aggregates do with NULLs.

An aggregate collapses many rows into one value: COUNT, SUM, AVG, MIN, MAX.
GROUP BY splits the table into groups first, then aggregates EACH group.

    sales                         GROUP BY category
    +----+---------+--------+     +----------+--------------+
    | id | cat     | amount |     | cat      | SUM(amount)  |
    +----+---------+--------+     +----------+--------------+
    | 1  | books   | 30     | --> | books    | 30+20 = 50   |
    | 2  | books   | 20     |     | toys     | 99           |
    | 3  | toys    | 99     |     | (null)   | 15           |
    | 4  | (null)  | 15     |     +----------+--------------+
    +----+---------+--------+     NB: NULL forms its OWN group

-----------------------------------------------------------------------------
WHERE vs HAVING — the distinction they are testing
-----------------------------------------------------------------------------
WHERE filters ROWS *before* grouping (cannot see aggregates).
HAVING filters GROUPS *after* aggregation (can see aggregates).

    SELECT cat, SUM(amount) AS rev
    FROM sales
    WHERE amount > 0          -- per-row filter, runs FIRST
    GROUP BY cat
    HAVING SUM(amount) > 40    -- per-group filter, runs AFTER
                               -- (can't be in WHERE: no groups exist yet)

Rule of thumb: if the condition mentions an aggregate, it MUST go in HAVING.
Put everything else in WHERE — it shrinks the input before the expensive group.

-----------------------------------------------------------------------------
COUNT(*) vs COUNT(col) vs COUNT(DISTINCT col) — the NULL caveat
-----------------------------------------------------------------------------
    COUNT(*)            -> number of ROWS in the group (NULLs included).
    COUNT(col)          -> number of NON-NULL values of col (NULLs skipped!).
    COUNT(DISTINCT col) -> number of distinct non-null values.

Same for SUM/AVG/MIN/MAX: they IGNORE NULLs. So AVG(col) divides the sum by the
count of NON-NULL values — not by the row count. If you want NULLs to count as
zero, you must `COALESCE(col, 0)` yourself. This "AVG ignores NULLs" fact is a
favorite gotcha.

-----------------------------------------------------------------------------
THE "bare column" GROUP BY caveat
-----------------------------------------------------------------------------
In standard SQL, every non-aggregated column in SELECT must appear in GROUP BY.
SQLite and (old) MySQL LET you select a bare column not in GROUP BY and return
an ARBITRARY row's value for it — silently wrong. Postgres rejects it. Don't
rely on the leniency.
=============================================================================
"""

import sqlite3


def build_sales_db() -> sqlite3.Connection:
    """Sales rows with a NULL category and a NULL amount so the COUNT/AVG-vs-NULL
    behavior is observable, not hypothetical."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE sales (
            id     INTEGER PRIMARY KEY,
            cat    TEXT,        -- NULLable: forms its own group
            region TEXT NOT NULL,
            amount INTEGER      -- NULLable: skipped by SUM/AVG/COUNT(col)
        );
        """
    )
    conn.executemany(
        "INSERT INTO sales (id, cat, region, amount) VALUES (?,?,?,?)",
        [
            (1, "books", "US", 30),
            (2, "books", "US", 20),
            (3, "books", "EU", 40),
            (4, "toys",  "US", 99),
            (5, "toys",  "EU", None),   # amount unknown -> skipped by SUM/AVG
            (6, None,    "EU", 15),     # category unknown -> its own group
        ],
    )
    conn.commit()
    return conn


def revenue_by_category(conn: sqlite3.Connection, min_rev: int) -> list[tuple]:
    """Importable helper: (cat, revenue) for categories whose SUM(amount) exceeds
    `min_rev`, ordered by revenue desc. Shows GROUP BY + HAVING together."""
    rows = conn.execute(
        """
        SELECT cat, SUM(amount) AS rev
        FROM sales
        GROUP BY cat
        HAVING SUM(amount) > ?
        ORDER BY rev DESC
        """,
        (min_rev,),
    ).fetchall()
    return rows


def demo_group_by_basic(conn: sqlite3.Connection) -> None:
    print("Demo 1: GROUP BY splits into groups; NULL category is its OWN group")
    rows = conn.execute(
        "SELECT cat, SUM(amount) AS rev FROM sales GROUP BY cat ORDER BY cat"
    ).fetchall()
    print(f"  (cat, revenue): {rows}")
    # NULL group leads (SQLite sorts NULL first); toys sum skips the NULL amount.
    assert (None, 15) in rows
    assert ("toys", 99) in rows       # the NULL amount was ignored, not 0


def demo_where_vs_having(conn: sqlite3.Connection) -> None:
    print("Demo 2: WHERE filters rows BEFORE grouping; HAVING filters groups AFTER")
    # WHERE region='US' shrinks input first; HAVING keeps big groups after.
    rows = conn.execute(
        """
        SELECT cat, SUM(amount) AS rev
        FROM sales
        WHERE region = 'US'
        GROUP BY cat
        HAVING SUM(amount) >= 50
        ORDER BY rev DESC
        """
    ).fetchall()
    print(f"  US categories with rev>=50: {rows}")
    assert rows == [("toys", 99), ("books", 50)]

    # Proof that an aggregate cannot live in WHERE (no groups exist yet).
    try:
        conn.execute("SELECT cat FROM sales WHERE SUM(amount) > 1 GROUP BY cat")
        raise AssertionError("expected misuse-of-aggregate error")
    except sqlite3.OperationalError as e:
        print(f"  aggregate in WHERE -> OperationalError: {e}")


def demo_count_variants(conn: sqlite3.Connection) -> None:
    print("Demo 3: COUNT(*) vs COUNT(col) vs COUNT(DISTINCT col)")
    row = conn.execute(
        """
        SELECT COUNT(*)               AS rows_all,
               COUNT(amount)          AS non_null_amounts,
               COUNT(DISTINCT cat)    AS distinct_cats,
               COUNT(cat)             AS non_null_cats
        FROM sales
        """
    ).fetchone()
    print(f"  COUNT(*)={row[0]}  COUNT(amount)={row[1]}  "
          f"COUNT(DISTINCT cat)={row[2]}  COUNT(cat)={row[3]}")
    assert row[0] == 6        # 6 rows total
    assert row[1] == 5        # amount NULL on id=5 skipped
    assert row[2] == 2        # 'books','toys'; NULL not counted as distinct value
    assert row[3] == 5        # NULL cat on id=6 skipped


def demo_avg_ignores_nulls(conn: sqlite3.Connection) -> None:
    print("Demo 4: SUM/AVG IGNORE NULLs — AVG divides by NON-NULL count")
    row = conn.execute(
        """
        SELECT SUM(amount)               AS s,
               COUNT(amount)             AS n_non_null,
               AVG(amount)               AS avg_skip_null,
               AVG(COALESCE(amount, 0))  AS avg_null_as_zero
        FROM sales
        WHERE cat = 'toys'
        """
    ).fetchone()
    print(f"  toys: SUM={row[0]}, non-null count={row[1]}, "
          f"AVG(skip null)={row[2]}, AVG(null as 0)={row[3]}")
    # toys has amounts [99, NULL]. AVG ignores NULL -> 99/1 = 99.
    assert row[2] == 99.0
    # Treating NULL as 0 -> (99+0)/2 = 49.5. Different answer!
    assert row[3] == 49.5


def demo_having_with_helper(conn: sqlite3.Connection) -> None:
    print("Demo 5: GROUP BY + HAVING via the importable helper")
    rows = revenue_by_category(conn, min_rev=40)
    print(f"  categories with revenue > 40: {rows}")
    # books=90, toys=99 pass; NULL group (15) filtered out.
    assert rows == [("toys", 99), ("books", 90)]


def demo_multi_key_group(conn: sqlite3.Connection) -> None:
    print("Demo 6: multi-column GROUP BY (cat, region) — a 2-D breakdown")
    rows = conn.execute(
        """
        SELECT cat, region, COUNT(*) AS n, SUM(amount) AS rev
        FROM sales
        GROUP BY cat, region
        ORDER BY cat, region
        """
    ).fetchall()
    for r in rows:
        print(f"  cat={r[0]!s:<6} region={r[1]:<3} n={r[2]} rev={r[3]}")
    # (books, US) has two rows summing 50.
    assert ("books", "US", 2, 50) in rows


def refresh_revenue_mv(conn: sqlite3.Connection) -> None:
    """Recompute the materialized view from the base table.

    Postgres spells this `REFRESH MATERIALIZED VIEW revenue_mv;` (and
    `... CONCURRENTLY` to avoid taking an exclusive lock, at the cost of needing
    a unique index and doing more work). SQLite has no materialized views, so we
    do what every such implementation does underneath: truncate and recompute.
    """
    conn.execute("DELETE FROM revenue_mv")
    conn.execute(
        """
        INSERT INTO revenue_mv (cat, rev)
        SELECT cat, SUM(amount) FROM sales GROUP BY cat
        """
    )
    conn.commit()


def demo_view_vs_materialized_view(conn: sqlite3.Connection) -> None:
    """A VIEW stores the QUERY. A MATERIALIZED VIEW stores the RESULT.

    That one difference is the whole trade: a view is always fresh and pays the
    aggregation cost on every read; a materialized view is a precomputed answer
    that is fast to read, can carry its own indexes, and is STALE the moment the
    base table changes. You refresh it on a schedule (or on write) and you accept
    a staleness window in exchange for read latency.

    Use one when the aggregate is expensive, read often, and changes rarely — the
    nightly-refreshed reporting rollup. It is a cache with SQL semantics, and it
    has a cache's problem: invalidation.
    """
    print("Demo 7: VIEW (stores the query) vs MATERIALIZED VIEW (stores the result)")

    conn.execute(
        "CREATE VIEW IF NOT EXISTS revenue_v AS "
        "SELECT cat, SUM(amount) AS rev FROM sales GROUP BY cat"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS revenue_mv (cat TEXT, rev INTEGER)")
    refresh_revenue_mv(conn)

    def books(sql: str) -> int:
        row = conn.execute(sql).fetchone()
        return row[0] if row else 0

    v_sql = "SELECT rev FROM revenue_v WHERE cat = 'books'"
    mv_sql = "SELECT rev FROM revenue_mv WHERE cat = 'books'"
    assert books(v_sql) == books(mv_sql) == 90       # 30 + 20 + 40
    print(f"  after refresh: view={books(v_sql)}  matview={books(mv_sql)}  (agree)")

    # A new sale lands. The view re-runs the query; the matview is frozen.
    conn.execute("INSERT INTO sales (cat, region, amount) VALUES ('books','US',7)")
    conn.commit()
    assert books(v_sql) == 97, "a plain VIEW always re-reads the base table"
    assert books(mv_sql) == 90, "a MATERIALIZED VIEW is stale until refreshed"
    print(f"  after INSERT:  view={books(v_sql)}  matview={books(mv_sql)}  "
          f"<- the staleness window")

    refresh_revenue_mv(conn)
    assert books(mv_sql) == 97
    print(f"  after REFRESH: view={books(v_sql)}  matview={books(mv_sql)}  (agree again)")

    # Clean up so re-running main() twice is idempotent.
    conn.execute("DELETE FROM sales WHERE amount = 7")
    conn.commit()


def main() -> None:
    conn = build_sales_db()
    demo_group_by_basic(conn)
    print()
    demo_where_vs_having(conn)
    print()
    demo_count_variants(conn)
    print()
    demo_avg_ignores_nulls(conn)
    print()
    demo_having_with_helper(conn)
    print()
    demo_multi_key_group(conn)
    print()
    demo_view_vs_materialized_view(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - GROUP BY splits rows into groups; aggregates (COUNT/SUM/AVG/MIN/MAX) collapse
#   each group to one row. A NULL grouping key forms its OWN single group.
# - WHERE filters ROWS before grouping and cannot mention aggregates; HAVING
#   filters GROUPS after aggregation and is where aggregate conditions belong.
# - Push non-aggregate filters into WHERE (smaller input = cheaper group), keep
#   only aggregate conditions in HAVING.
# - COUNT(*) counts rows; COUNT(col) and COUNT(DISTINCT col) skip NULLs. SUM/AVG/
#   MIN/MAX also ignore NULLs — AVG divides by the NON-NULL count, so COALESCE to
#   0 first if you want NULLs to count.
# - Standard SQL requires every bare SELECT column to be in GROUP BY; SQLite/old
#   MySQL return an arbitrary row's value instead of erroring — Postgres rejects
#   it. Don't depend on the leniency.
# - A VIEW stores the QUERY (always fresh, pays the cost on every read). A
#   MATERIALIZED VIEW stores the RESULT (fast to read, can be indexed, STALE
#   until refreshed). Reach for a matview when an expensive aggregate is read
#   often and changes rarely — and remember you have just bought a cache, with a
#   cache's invalidation problem. `REFRESH MATERIALIZED VIEW CONCURRENTLY` avoids
#   the exclusive lock but needs a unique index and does more work.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - PostgreSQL — "Aggregate Functions" (tutorial) — GROUP BY, HAVING, and the
#   WHERE-vs-HAVING distinction worked by example —
#   https://www.postgresql.org/docs/current/tutorial-agg.html
# - SQLite — "Aggregate Functions" — exactly how COUNT(*), COUNT(X), and
#   COUNT(DISTINCT X) treat NULLs — https://www.sqlite.org/lang_aggfunc.html
# =============================================================================
