"""
=============================================================================
CAPSTONE — Analytics Query Lab (one schema, escalating SQL, all asserted)
=============================================================================

Probed at: Meta, Amazon, Stripe, Uber, Airbnb, DE Shaw — the live "write this
query" round. This capstone ties Phase 2 together (Day 5 SELECT/WHERE & NULL's
three-valued logic, Day 6 joins/anti-joins/self-joins, Day 7 GROUP BY/HAVING &
COUNT caveats, Day 8 subqueries & recursive CTEs, Day 9 window functions).

REAL SQL on `sqlite3` (in-memory), stdlib only. One small employee/department
schema; every query below is checked against a HAND-COMPUTED expected result, so
each interview claim is proven by execution.

-----------------------------------------------------------------------------
THE SCHEMA
-----------------------------------------------------------------------------
  departments(id, name)                    -- 'Legal' has NO employees (anti-join)
  employees(id, name, dept_id FK, manager_id FK->employees, salary, commission)
  monthly_sales(ym, amount)                -- company revenue per month (LAG/running)

Deliberate data choices that expose the classic traps:
  * Ada is CEO: manager_id IS NULL      -> the NOT IN(...NULL...) landmine.
  * commission is NULL for most         -> COUNT(*) vs COUNT(col); AVG ignores NULL.
  * Eng salaries are 100, 90, 90, 80    -> a TIE, so RANK != DENSE_RANK != ROW_NUMBER.
  * 'Legal' has zero employees          -> INNER vs LEFT row-count difference; anti-join.

-----------------------------------------------------------------------------
WHAT EACH SECTION PROVES
-----------------------------------------------------------------------------
  1. NULL three-valued logic: `WHERE commission <> 10` silently drops NULL rows;
     `NOT IN (subquery containing NULL)` returns ZERO rows. Both are proven, and
     both fixes shown.
  2. Joins: INNER vs LEFT row counts differ by the empty department; an anti-join
     (NOT EXISTS) finds departments with no employees; a self-join resolves each
     employee's manager name.
  3. Aggregation: GROUP BY + HAVING; COUNT(*) vs COUNT(commission) differ by the
     NULL count.
  4. Recursive CTE: the org chart under the CEO, with an explicit level column.
  5. Windows: ROW_NUMBER vs RANK vs DENSE_RANK on a tie; a running total; per-dept
     top-2 via a windowed filter; LAG for month-over-month change.

SQLite has had window functions since 3.25 (like Postgres and MySQL 8), so this
all runs natively.
=============================================================================
"""

from __future__ import annotations

import sqlite3


# --- Schema + deterministic seed --------------------------------------------

def build_db() -> sqlite3.Connection:
    """In-memory org DB. See the module docstring for the deliberate data traps."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE departments (
            id   INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE employees (
            id         INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            dept_id    INTEGER REFERENCES departments(id),
            manager_id INTEGER REFERENCES employees(id),   -- NULL for the CEO
            salary     INTEGER NOT NULL,
            commission INTEGER                              -- nullable on purpose
        );
        CREATE TABLE monthly_sales (
            ym     TEXT PRIMARY KEY,     -- 'YYYY-MM'
            amount INTEGER NOT NULL
        );
        """
    )
    conn.executemany("INSERT INTO departments VALUES (?,?)",
                     [(1, "Eng"), (2, "Sales"), (3, "Legal")])   # Legal is empty
    conn.executemany(
        "INSERT INTO employees VALUES (?,?,?,?,?,?)",
        [
            # id, name, dept, manager, salary, commission
            (1, "Ada",  1, None, 100, None),   # CEO (manager NULL)
            (2, "Bem",  1, 1,     90, None),
            (3, "Cyd",  1, 1,     90, 10),      # salary tie with Bem (90)
            (4, "Dot",  1, 2,     80, None),
            (5, "Eli",  2, 1,     90, 20),
            (6, "Fay",  2, 5,     70, 5),
            (7, "Gus",  2, 5,     70, None),
        ],
    )
    conn.executemany("INSERT INTO monthly_sales VALUES (?,?)",
                     [("2026-01", 100), ("2026-02", 150), ("2026-03", 120)])
    conn.commit()
    return conn


# --- Importable query helpers -----------------------------------------------

def top_n_salary_per_dept(conn: sqlite3.Connection, n: int = 2) -> list[tuple]:
    """Per-department top-N by salary via a windowed ROW_NUMBER filter.

    ROW_NUMBER (not RANK) gives EXACTLY n rows per group even under ties, breaking
    ties deterministically with a secondary ORDER BY id.
    """
    return conn.execute(
        """
        WITH ranked AS (
            SELECT e.name, d.name AS dept, e.salary,
                   ROW_NUMBER() OVER (PARTITION BY e.dept_id
                                      ORDER BY e.salary DESC, e.id) AS rn
            FROM employees e JOIN departments d ON d.id = e.dept_id
        )
        SELECT dept, name, salary FROM ranked
        WHERE rn <= ?
        ORDER BY dept, salary DESC, name
        """,
        (n,),
    ).fetchall()


def org_chart(conn: sqlite3.Connection, root_id: int) -> list[tuple]:
    """Recursive CTE: everyone under `root_id` with their depth (root = level 0)."""
    return conn.execute(
        """
        WITH RECURSIVE chart(id, name, mgr, lvl) AS (
            SELECT id, name, manager_id, 0 FROM employees WHERE id = ?  -- ANCHOR
            UNION ALL
            SELECT e.id, e.name, e.manager_id, c.lvl + 1                -- RECURSE
            FROM employees e JOIN chart c ON e.manager_id = c.id
        )
        SELECT lvl, name FROM chart ORDER BY lvl, name
        """,
        (root_id,),
    ).fetchall()


# --- Demos ------------------------------------------------------------------

def demo_null_three_valued_logic() -> None:
    print("Demo 1: NULL's three-valued logic (the two interview landmines)")
    conn = build_db()

    # `WHERE commission <> 10` keeps rows where commission is neither 10 NOR NULL.
    # Naively you'd expect "all 7 employees except the one with commission=10" = 6,
    # but the 4 NULL-commission rows evaluate `NULL <> 10` -> UNKNOWN -> dropped.
    not_ten = conn.execute(
        "SELECT COUNT(*) FROM employees WHERE commission <> 10").fetchone()[0]
    non_null = conn.execute(
        "SELECT COUNT(*) FROM employees WHERE commission IS NOT NULL").fetchone()[0]
    print(f"  WHERE commission <> 10 -> {not_ten} rows (NOT 6): NULLs silently gone")
    assert not_ten == 2                 # Eli(20), Fay(5) only; NULLs & the 10 excluded
    assert non_null == 3                # the <> also dropped nothing extra vs non-null-1
    # To include the NULLs you must ask explicitly:
    incl = conn.execute(
        "SELECT COUNT(*) FROM employees WHERE commission <> 10 OR commission IS NULL"
    ).fetchone()[0]
    assert incl == 6                    # now the 4 NULLs are back in

    # `NOT IN (subquery with a NULL)` returns ZERO rows. manager_id includes the
    # CEO's NULL, so `id NOT IN (...NULL...)` is never TRUE for anyone.
    landmine = conn.execute(
        "SELECT COUNT(*) FROM employees WHERE id NOT IN (SELECT manager_id FROM employees)"
    ).fetchone()[0]
    print(f"  id NOT IN (manager_id incl. NULL) -> {landmine} rows (the classic 0)")
    assert landmine == 0
    # Fix: exclude NULLs (or use NOT EXISTS). Non-managers = ids {3,4,6,7}.
    fixed = conn.execute(
        "SELECT COUNT(*) FROM employees "
        "WHERE id NOT IN (SELECT manager_id FROM employees WHERE manager_id IS NOT NULL)"
    ).fetchone()[0]
    print(f"  fixed with 'IS NOT NULL' -> {fixed} non-managers")
    assert fixed == 4
    conn.close()


def demo_joins_and_selfjoin() -> None:
    print("Demo 2: INNER vs LEFT counts, an anti-join, and a self-join")
    conn = build_db()

    inner = conn.execute(
        "SELECT COUNT(*) FROM departments d JOIN employees e ON e.dept_id = d.id"
    ).fetchone()[0]
    left = conn.execute(
        "SELECT COUNT(*) FROM departments d LEFT JOIN employees e ON e.dept_id = d.id"
    ).fetchone()[0]
    print(f"  INNER={inner} rows, LEFT={left} rows (LEFT keeps empty 'Legal' as NULL)")
    assert inner == 7 and left == 8      # 7 employees; LEFT adds one row for Legal

    # Anti-join: departments with NO employees (NOT EXISTS).
    empty = [r[0] for r in conn.execute(
        "SELECT d.name FROM departments d "
        "WHERE NOT EXISTS (SELECT 1 FROM employees e WHERE e.dept_id = d.id)"
    ).fetchall()]
    print(f"  anti-join (dept with no employees) -> {empty}")
    assert empty == ["Legal"]

    # Self-join: each employee to their manager's name.
    pairs = dict(conn.execute(
        "SELECT e.name, m.name FROM employees e JOIN employees m ON e.manager_id = m.id"
    ).fetchall())
    print(f"  self-join manager lookup: Bem->{pairs['Bem']}, Fay->{pairs['Fay']}")
    assert pairs["Bem"] == "Ada" and pairs["Fay"] == "Eli"
    conn.close()


def demo_aggregation() -> None:
    print("Demo 3: GROUP BY + HAVING, and COUNT(*) vs COUNT(col) on NULLs")
    conn = build_db()

    # Department salary totals, keeping only groups over 300.
    rows = conn.execute(
        """
        SELECT d.name, SUM(e.salary) AS total
        FROM employees e JOIN departments d ON d.id = e.dept_id
        GROUP BY d.id
        HAVING SUM(e.salary) > 300
        ORDER BY total DESC
        """
    ).fetchall()
    print(f"  GROUP BY dept HAVING SUM(salary)>300 -> {rows}")
    assert rows == [("Eng", 360)]        # Eng 360 > 300; Sales 230 filtered out

    # COUNT(*) counts rows; COUNT(commission) skips the 4 NULLs.
    star, col = conn.execute(
        "SELECT COUNT(*), COUNT(commission) FROM employees").fetchone()
    print(f"  COUNT(*)={star} vs COUNT(commission)={col} (differ by the 4 NULLs)")
    assert star == 7 and col == 3
    conn.close()


def demo_recursive_org_chart() -> None:
    print("Demo 4: recursive CTE walks the org chart under the CEO")
    conn = build_db()
    rows = org_chart(conn, root_id=1)
    levels = {}
    for lvl, name in rows:
        levels.setdefault(lvl, []).append(name)
    for lvl in sorted(levels):
        print(f"  level {lvl}: {levels[lvl]}")
    assert levels[0] == ["Ada"]                          # the root
    assert levels[1] == ["Bem", "Cyd", "Eli"]            # direct reports of Ada
    assert levels[2] == ["Dot", "Fay", "Gus"]            # their reports
    assert len(rows) == 7 and max(levels) == 2           # whole tree, depth 2
    conn.close()


def demo_window_functions() -> None:
    print("Demo 5: ranking on ties, running total, top-N per group, LAG")
    conn = build_db()

    # Eng salaries DESC are 100, 90, 90, 80 -> the three rankers diverge on the tie.
    ranks = conn.execute(
        """
        SELECT name, salary,
               ROW_NUMBER() OVER (ORDER BY salary DESC, id) AS rn,
               RANK()       OVER (ORDER BY salary DESC)     AS rnk,
               DENSE_RANK() OVER (ORDER BY salary DESC)     AS drnk
        FROM employees WHERE dept_id = 1
        ORDER BY salary DESC, id
        """
    ).fetchall()
    for name, sal, rn, rnk, drnk in ranks:
        print(f"  {name:4s} sal={sal:3d}  ROW_NUMBER={rn} RANK={rnk} DENSE_RANK={drnk}")
    # (name, salary, row_number, rank, dense_rank)
    assert ranks == [
        ("Ada", 100, 1, 1, 1),
        ("Bem",  90, 2, 2, 2),
        ("Cyd",  90, 3, 2, 2),      # tie: RANK/DENSE share 2, ROW_NUMBER is 3
        ("Dot",  80, 4, 4, 3),      # after the tie RANK SKIPS to 4; DENSE stays 3
    ]

    # Running total of monthly revenue (window frame), plus month-over-month LAG.
    series = conn.execute(
        """
        SELECT ym, amount,
               SUM(amount) OVER (ORDER BY ym
                                 ROWS BETWEEN UNBOUNDED PRECEDING
                                 AND CURRENT ROW) AS running,
               amount - LAG(amount) OVER (ORDER BY ym) AS mom_change
        FROM monthly_sales ORDER BY ym
        """
    ).fetchall()
    for ym, amt, run, mom in series:
        print(f"  {ym}  amount={amt:3d}  running={run:3d}  MoM={mom}")
    assert series == [
        ("2026-01", 100, 100, None),   # first month has no prior -> LAG is NULL
        ("2026-02", 150, 250,  50),    # 150-100 = +50
        ("2026-03", 120, 370, -30),    # 120-150 = -30
    ]

    # Per-department top-2 earners via the windowed ROW_NUMBER filter.
    top2 = top_n_salary_per_dept(conn, n=2)
    print(f"  top-2 per dept -> {top2}")
    assert top2 == [
        ("Eng",   "Ada", 100), ("Eng", "Bem", 90),
        ("Sales", "Eli",  90), ("Sales", "Fay", 70),
    ]
    conn.close()


def main() -> None:
    demo_null_three_valued_logic()
    print()
    demo_joins_and_selfjoin()
    print()
    demo_aggregation()
    print()
    demo_recursive_org_chart()
    print()
    demo_window_functions()
    print("\nCapstone passed: NULL logic, joins, aggregation, recursive CTE, and "
          "window functions — all asserted on real sqlite3.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - NULL is UNKNOWN, not zero: `col <> x` and `col = x` both DROP NULL rows, and
#   `NOT IN (subquery with a NULL)` returns ZERO rows. Use IS NULL / NOT EXISTS.
# - INNER vs LEFT differ exactly on unmatched rows; an anti-join (NOT EXISTS) is
#   how you find "rows in A with no partner in B"; a self-join resolves hierarchies.
# - COUNT(*) counts rows; COUNT(col) and SUM/AVG IGNORE NULLs — so AVG divides by
#   the non-null count, a favorite gotcha. WHERE filters rows, HAVING filters groups.
# - A recursive CTE (anchor + UNION ALL recursive step) walks org charts, category
#   trees, and bills-of-material without N self-joins.
# - Window functions keep every row: ROW_NUMBER is always distinct, RANK ties then
#   SKIPS, DENSE_RANK ties with no gap; frames give running totals; LAG/LEAD give
#   period-over-period deltas without a self-join. This is the #1 advanced-SQL ask.
# =============================================================================
