"""
=============================================================================
Day 9 — Window Functions (the highest-yield SQL topic in interviews)
=============================================================================

Probed at: Meta, Amazon, Stripe, Uber, Airbnb, DE Shaw — "top 3 earners per
department", "each user's 2nd purchase", "7-day running total", "gap between
consecutive events". If you can write window functions fluently you are ahead of
most candidates, because they let you compute per-row analytics WITHOUT
collapsing rows (unlike GROUP BY) and WITHOUT a self-join.

-----------------------------------------------------------------------------
GROUP BY collapses; a WINDOW does NOT
-----------------------------------------------------------------------------
GROUP BY dept -> ONE row per dept. A window function keeps EVERY row and, for
each one, looks through a "window" of related rows to compute a value.

    SELECT name, dept, salary,
           AVG(salary) OVER (PARTITION BY dept) AS dept_avg
    FROM emp;
    -- every employee row survives, each annotated with its dept's average.

Anatomy of OVER:

    func(...) OVER ( PARTITION BY <cols>     -- split rows into independent groups
                     ORDER BY   <cols>       -- order WITHIN each partition
                     <frame> )               -- which rows around "current" count

Without PARTITION BY the whole result is one partition. ORDER BY inside OVER is
unrelated to the query's final ORDER BY — it defines ranking / running order.

-----------------------------------------------------------------------------
RANKING: ROW_NUMBER vs RANK vs DENSE_RANK — know the tie behavior
-----------------------------------------------------------------------------
Salaries 100, 90, 90, 80 ordered DESC:

    salary  ROW_NUMBER  RANK  DENSE_RANK
    100        1         1        1
     90        2         2        2
     90        3         2        2      <- ties share; RANK/DENSE_RANK tie here
     80        4         4        3      <- RANK SKIPS 3; DENSE_RANK does not

ROW_NUMBER: always distinct 1..N (arbitrary tie-break unless ORDER BY is unique).
RANK: ties share a rank, then it SKIPS (…,2,2,4).
DENSE_RANK: ties share, NO gap (…,2,2,3).
Pick ROW_NUMBER for "give me exactly one per group / the Nth row"; DENSE_RANK for
"top 3 distinct salary levels".

-----------------------------------------------------------------------------
OFFSET: LAG / LEAD — reach to a neighbor row
-----------------------------------------------------------------------------
LAG(col, k, default) = value k rows BEFORE current in the partition order.
LEAD(col, k, default) = value k rows AFTER. Perfect for deltas ("change vs
previous day") and gaps ("time since last event") with no self-join.

-----------------------------------------------------------------------------
FRAMES: running totals and moving windows
-----------------------------------------------------------------------------
The frame narrows the partition to a moving band around the current row:

    SUM(x) OVER (PARTITION BY u ORDER BY d
                 ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)  -- running total
    AVG(x) OVER (ORDER BY d ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) -- 3-row moving avg

GOTCHA: an aggregate with `OVER (ORDER BY ...)` but NO explicit frame defaults to
`RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW` — which is a running total,
BUT with RANGE, PEER rows sharing the ORDER BY value are summed together (not
row-by-row). Use `ROWS` for a true per-row running total. This RANGE-vs-ROWS
default trips up a lot of people.
=============================================================================
"""

import sqlite3


def build_perf_db() -> sqlite3.Connection:
    """Employees (with salary ties, to expose RANK vs DENSE_RANK) and a daily
    sales log (for running totals and LAG/LEAD deltas)."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE emp (
            id     INTEGER PRIMARY KEY,
            name   TEXT NOT NULL,
            dept   TEXT NOT NULL,
            salary INTEGER NOT NULL
        );
        CREATE TABLE daily_sales (
            day    INTEGER NOT NULL,   -- 1..N, a simple day index
            region TEXT NOT NULL,
            amount INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO emp (id, name, dept, salary) VALUES (?,?,?,?)",
        [
            (1, "Ada",   "Eng",   150000),
            (2, "Boris", "Eng",   140000),
            (3, "Cleo",  "Eng",   140000),   # tie with Boris
            (4, "Dev",   "Eng",   120000),
            (5, "Ivy",   "Sales", 130000),
            (6, "Finn",  "Sales", 110000),
            (7, "Gus",   "Sales", 110000),   # tie with Finn
        ],
    )
    conn.executemany(
        "INSERT INTO daily_sales (day, region, amount) VALUES (?,?,?)",
        [
            (1, "US", 100), (2, "US", 120), (3, "US", 90), (4, "US", 200),
            (1, "EU", 50),  (2, "EU", 80),  (3, "EU", 80),  (4, "EU", 60),
        ],
    )
    conn.commit()
    return conn


def top_n_per_dept(conn: sqlite3.Connection, n: int) -> list[tuple]:
    """Importable helper: the top-`n` earners per department using ROW_NUMBER in a
    subquery (you CANNOT filter a window function in WHERE directly — it is
    computed after WHERE, so you wrap it). Returns (dept, name, salary, rn)."""
    rows = conn.execute(
        """
        SELECT dept, name, salary, rn
        FROM (
            SELECT dept, name, salary,
                   ROW_NUMBER() OVER (
                       PARTITION BY dept ORDER BY salary DESC, name
                   ) AS rn
            FROM emp
        )
        WHERE rn <= ?
        ORDER BY dept, rn
        """,
        (n,),
    ).fetchall()
    return rows


def running_total(conn: sqlite3.Connection, region: str) -> list[tuple]:
    """Importable helper: (day, amount, running_sum) for a region, using a proper
    ROWS frame so it is a true per-row running total."""
    rows = conn.execute(
        """
        SELECT day, amount,
               SUM(amount) OVER (
                   ORDER BY day
                   ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
               ) AS running
        FROM daily_sales
        WHERE region = ?
        ORDER BY day
        """,
        (region,),
    ).fetchall()
    return rows


def demo_partition_avg_keeps_rows(conn: sqlite3.Connection) -> None:
    print("Demo 1: PARTITION BY annotates every row (vs GROUP BY collapsing)")
    rows = conn.execute(
        """
        SELECT name, dept, salary,
               AVG(salary) OVER (PARTITION BY dept) AS dept_avg
        FROM emp
        ORDER BY dept, name
        """
    ).fetchall()
    for name, dept, sal, avg in rows:
        print(f"  {name:<6} {dept:<6} salary={sal} dept_avg={avg:.0f}")
    assert len(rows) == 7    # all 7 rows survive; nothing collapsed


def demo_rank_variants(conn: sqlite3.Connection) -> None:
    print("Demo 2: ROW_NUMBER vs RANK vs DENSE_RANK on tied salaries (Eng)")
    rows = conn.execute(
        """
        SELECT name, salary,
               ROW_NUMBER() OVER w AS rn,
               RANK()       OVER w AS rnk,
               DENSE_RANK() OVER w AS drnk
        FROM emp
        WHERE dept = 'Eng'
        WINDOW w AS (ORDER BY salary DESC)
        ORDER BY salary DESC, name
        """
    ).fetchall()
    for name, sal, rn, rnk, drnk in rows:
        print(f"  {name:<6} salary={sal}  row_number={rn} rank={rnk} dense_rank={drnk}")
    # Boris & Cleo tie at 140k: RANK gives them 2 & 2 then SKIPS to 4 for Dev;
    # DENSE_RANK gives 2 & 2 then 3.
    by_name = {r[0]: r for r in rows}
    assert by_name["Boris"][3] == by_name["Cleo"][3] == 2      # RANK tie
    assert by_name["Dev"][3] == 4                              # RANK skipped 3
    assert by_name["Dev"][4] == 3                              # DENSE_RANK no gap


def demo_top_n_per_group(conn: sqlite3.Connection) -> None:
    print("Demo 3: TOP-N per group — the #1 window-function interview question")
    rows = top_n_per_dept(conn, n=2)
    for dept, name, sal, rn in rows:
        print(f"  {dept:<6} #{rn} {name} ({sal})")
    # Top 2 Eng: Ada, Boris. Top 2 Sales: Ivy, Finn (name tie-break over Gus).
    assert [r[1] for r in rows] == ["Ada", "Boris", "Ivy", "Finn"]


def demo_lag_lead_delta(conn: sqlite3.Connection) -> None:
    print("Demo 4: LAG/LEAD — day-over-day change with no self-join")
    rows = conn.execute(
        """
        SELECT day, amount,
               LAG(amount) OVER (ORDER BY day)              AS prev_amount,
               amount - LAG(amount, 1, 0) OVER (ORDER BY day) AS delta_vs_prev,
               LEAD(amount) OVER (ORDER BY day)             AS next_amount
        FROM daily_sales
        WHERE region = 'US'
        ORDER BY day
        """
    ).fetchall()
    for day, amt, prev, delta, nxt in rows:
        print(f"  day {day}: amount={amt} prev={prev} delta={delta} next={nxt}")
    # Day 1 has no prior row -> LAG is NULL; with default 0, delta = 100.
    assert rows[0][2] is None and rows[0][3] == 100
    # Day 2: 120 - 100 = +20.
    assert rows[1][3] == 20


def demo_running_total_rows_vs_range(conn: sqlite3.Connection) -> None:
    print("Demo 5: running total — ROWS (per-row) vs RANGE (peers summed together)")
    rows = conn.execute(
        """
        SELECT day, amount,
               SUM(amount) OVER (ORDER BY amount
                   ROWS  BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS by_rows,
               SUM(amount) OVER (ORDER BY amount
                   RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS by_range
        FROM daily_sales
        WHERE region = 'EU'
        ORDER BY amount, day
        """
    ).fetchall()
    for day, amt, by_rows, by_range in rows:
        print(f"  day {day}: amount={amt} sum_ROWS={by_rows} sum_RANGE={by_range}")
    # EU amounts sorted: 50, 60, 80, 80. The two 80s are PEERS under ORDER BY
    # amount: RANGE sums BOTH into each peer's total; ROWS advances one at a time.
    eighties = [r for r in rows if r[1] == 80]
    assert eighties[0][2] != eighties[1][2]        # ROWS: distinct running values
    assert eighties[0][3] == eighties[1][3]        # RANGE: peers share the total


def demo_running_total_helper(conn: sqlite3.Connection) -> None:
    print("Demo 6: a clean per-region running total via the importable helper")
    rows = running_total(conn, "US")
    print(f"  US (day, amount, running): {rows}")
    # 100, +120=220, +90=310, +200=510
    assert [r[2] for r in rows] == [100, 220, 310, 510]


def main() -> None:
    conn = build_perf_db()
    demo_partition_avg_keeps_rows(conn)
    print()
    demo_rank_variants(conn)
    print()
    demo_top_n_per_group(conn)
    print()
    demo_lag_lead_delta(conn)
    print()
    demo_running_total_rows_vs_range(conn)
    print()
    demo_running_total_helper(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A window function computes a per-row value over a "window" of related rows
#   WITHOUT collapsing rows — the key difference from GROUP BY. Anatomy:
#   func() OVER (PARTITION BY ... ORDER BY ... <frame>).
# - Ranking ties: ROW_NUMBER is always 1..N distinct; RANK shares then SKIPS
#   (2,2,4); DENSE_RANK shares with NO gap (2,2,3). Top-N-per-group = ROW_NUMBER
#   in a subquery, then filter rn <= N (you can't filter a window func in WHERE).
# - LAG/LEAD(col, k, default) read a neighbor k rows back/forward in partition
#   order — deltas and gaps with zero self-joins.
# - Running total / moving average come from the FRAME clause. Use ROWS BETWEEN
#   UNBOUNDED PRECEDING AND CURRENT ROW for a true per-row running total.
# - GOTCHA: an ordered aggregate with no explicit frame defaults to RANGE, which
#   lumps PEER rows (equal ORDER BY value) into one total. Say ROWS to get
#   strict per-row accumulation.
# - Window functions run AFTER WHERE/GROUP BY/HAVING and BEFORE the final ORDER
#   BY, so filtering on their output requires a wrapping subquery/CTE.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - PostgreSQL — "Window Functions" (tutorial) — OVER, PARTITION BY, and how a
#   window keeps every row —
#   https://www.postgresql.org/docs/current/tutorial-window.html
# - PostgreSQL — "Window Function Reference" — ROW_NUMBER/RANK/DENSE_RANK,
#   LAG/LEAD, NTILE with exact tie semantics —
#   https://www.postgresql.org/docs/current/functions-window.html
# - Markus Winand, "PostgreSQL 11 Window Functions" (modern-sql.com) — frames
#   (ROWS/RANGE/GROUPS) and running-total patterns —
#   https://modern-sql.com/blog/2019-02/postgresql-11
# =============================================================================
