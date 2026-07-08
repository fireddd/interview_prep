"""
=============================================================================
Day 8 — Subqueries, CTEs (WITH), and Recursive CTEs
=============================================================================

Probed at: Meta, Airbnb, Stripe, DE Shaw — "find employees earning above their
department average" and "print the full org chart under a manager" are the two
archetypes. The first needs a CORRELATED subquery; the second a RECURSIVE CTE.

A SUBQUERY is a SELECT nested inside another statement. Three flavors by shape:

    SCALAR  : returns ONE row, ONE column -> usable like a value.
              WHERE salary > (SELECT AVG(salary) FROM emp)
    IN / ANY: returns a column -> membership test.
              WHERE dept_id IN (SELECT id FROM dept WHERE region='EU')
    EXISTS  : returns rows or not -> boolean; the semi/anti-join tool (Day 6).

CORRELATED vs UNCORRELATED:
    Uncorrelated: the inner query does NOT reference the outer row; it can be
      evaluated ONCE.
    Correlated: the inner query references a column from the OUTER row, so
      conceptually it re-runs per outer row (the optimizer may rewrite it to a
      join). "above your OWN department's average" is correlated.

-----------------------------------------------------------------------------
CTE — Common Table Expression (the WITH clause)
-----------------------------------------------------------------------------
A CTE names a subquery so you can reference it (possibly several times) and read
top-to-bottom instead of inside-out. It is mostly READABILITY; treat it as a
named, query-scoped view.

    WITH dept_avg AS (
        SELECT dept, AVG(salary) AS avg_sal FROM emp GROUP BY dept
    )
    SELECT e.name
    FROM emp e JOIN dept_avg d ON d.dept = e.dept
    WHERE e.salary > d.avg_sal;

-----------------------------------------------------------------------------
RECURSIVE CTE — walking a hierarchy / generating series
-----------------------------------------------------------------------------
    WITH RECURSIVE chain(id, name, lvl) AS (
        SELECT id, name, 0 FROM emp WHERE id = :root      -- ANCHOR (base case)
        UNION ALL
        SELECT e.id, e.name, c.lvl + 1                    -- RECURSIVE step
        FROM emp e JOIN chain c ON e.manager_id = c.id
    )
    SELECT * FROM chain;

Mechanics: run the ANCHOR, then repeatedly run the recursive term against the
rows produced last iteration, UNION-ing results, until an iteration adds no new
rows. Use UNION (not UNION ALL) or a depth guard if the graph may have cycles,
or you get an infinite loop. This is how you print org charts, category trees,
bill-of-materials, and generate number/date series without a numbers table.
=============================================================================
"""

import sqlite3


def build_org_db() -> sqlite3.Connection:
    """Employees with a self-referential manager_id (a tree) plus salaries, so we
    can demo correlated subqueries AND a recursive org-chart walk on one table."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE emp (
            id         INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            dept       TEXT NOT NULL,
            salary     INTEGER NOT NULL,
            manager_id INTEGER REFERENCES emp(id)
        );
        """
    )
    conn.executemany(
        "INSERT INTO emp (id, name, dept, salary, manager_id) VALUES (?,?,?,?,?)",
        [
            (1, "Ada",   "Eng",   300000, None),  # root / CEO
            (2, "Boris", "Eng",   200000, 1),
            (3, "Cleo",  "Eng",   120000, 2),
            (4, "Dev",   "Eng",   130000, 2),
            (5, "Ivy",   "Sales", 180000, 1),
            (6, "Finn",  "Sales", 100000, 5),
        ],
    )
    conn.commit()
    return conn


def above_dept_average(conn: sqlite3.Connection) -> list[str]:
    """Importable helper: names of employees paid above their OWN department's
    average — the canonical CORRELATED-subquery interview question."""
    rows = conn.execute(
        """
        SELECT e.name
        FROM emp e
        WHERE e.salary > (
            SELECT AVG(m.salary) FROM emp m WHERE m.dept = e.dept   -- correlated
        )
        ORDER BY e.name
        """
    ).fetchall()
    return [r[0] for r in rows]


def reports_under(conn: sqlite3.Connection, root_id: int) -> list[tuple]:
    """Importable helper: every employee in the subtree under `root_id`, with
    depth level, via a RECURSIVE CTE. Returns (name, level) ordered by level."""
    rows = conn.execute(
        """
        WITH RECURSIVE chain(id, name, lvl) AS (
            SELECT id, name, 0 FROM emp WHERE id = ?
            UNION ALL
            SELECT e.id, e.name, c.lvl + 1
            FROM emp e JOIN chain c ON e.manager_id = c.id
        )
        SELECT name, lvl FROM chain WHERE id != ? ORDER BY lvl, name
        """,
        (root_id, root_id),
    ).fetchall()
    return rows


def demo_scalar_subquery(conn: sqlite3.Connection) -> None:
    print("Demo 1: SCALAR subquery — compare each row to a single computed value")
    company_avg = conn.execute("SELECT AVG(salary) FROM emp").fetchone()[0]
    rows = conn.execute(
        """
        SELECT name, salary
        FROM emp
        WHERE salary > (SELECT AVG(salary) FROM emp)   -- uncorrelated, runs once
        ORDER BY salary DESC
        """
    ).fetchall()
    print(f"  company avg = {company_avg:.0f}; above it: {[r[0] for r in rows]}")
    assert [r[0] for r in rows] == ["Ada", "Boris", "Ivy"]


def demo_in_subquery(conn: sqlite3.Connection) -> None:
    print("Demo 2: IN subquery — membership against a computed set")
    rows = conn.execute(
        """
        SELECT name FROM emp
        WHERE manager_id IN (SELECT id FROM emp WHERE dept = 'Eng')
        ORDER BY name
        """
    ).fetchall()
    print(f"  people whose manager is in Eng: {[r[0] for r in rows]}")
    # Boris(mgr Ada/Eng), Cleo & Dev (mgr Boris/Eng). Ivy's mgr Ada is Eng too.
    assert set(r[0] for r in rows) == {"Boris", "Cleo", "Dev", "Ivy"}


def demo_correlated_subquery(conn: sqlite3.Connection) -> None:
    print("Demo 3: CORRELATED subquery — 'above your OWN department average'")
    names = above_dept_average(conn)
    print(f"  above dept avg: {names}")
    # Eng avg = (300+200+120+130)/4 = 187.5k -> Ada, Boris above.
    # Sales avg = (180+100)/2 = 140k -> Ivy above.
    assert names == ["Ada", "Boris", "Ivy"]


def demo_cte_readability(conn: sqlite3.Connection) -> None:
    print("Demo 4: CTE (WITH) — same result as Demo 3, read top-to-bottom")
    rows = conn.execute(
        """
        WITH dept_avg AS (
            SELECT dept, AVG(salary) AS avg_sal FROM emp GROUP BY dept
        )
        SELECT e.name
        FROM emp e
        JOIN dept_avg d ON d.dept = e.dept
        WHERE e.salary > d.avg_sal
        ORDER BY e.name
        """
    ).fetchall()
    print(f"  via CTE: {[r[0] for r in rows]}")
    assert [r[0] for r in rows] == above_dept_average(conn)  # identical result


def demo_recursive_cte(conn: sqlite3.Connection) -> None:
    print("Demo 5: RECURSIVE CTE — walk the org tree under the CEO")
    subtree = reports_under(conn, root_id=1)   # everyone under Ada
    for name, lvl in subtree:
        print(f"  {'  ' * lvl}L{lvl} {name}")
    # Boris & Ivy at level 1; Cleo, Dev, Finn deeper.
    assert ("Boris", 1) in subtree and ("Cleo", 2) in subtree
    assert ("Finn", 2) in subtree
    assert len(subtree) == 5   # everyone except Ada herself


def demo_recursive_series(conn: sqlite3.Connection) -> None:
    print("Demo 6: RECURSIVE CTE as a number generator (no numbers table needed)")
    rows = conn.execute(
        """
        WITH RECURSIVE seq(n) AS (
            SELECT 1
            UNION ALL
            SELECT n + 1 FROM seq WHERE n < 5     -- guard stops the recursion
        )
        SELECT n, n * n AS square FROM seq
        """
    ).fetchall()
    print(f"  1..5 with squares: {rows}")
    assert rows == [(1, 1), (2, 4), (3, 9), (4, 16), (5, 25)]


def main() -> None:
    conn = build_org_db()
    demo_scalar_subquery(conn)
    print()
    demo_in_subquery(conn)
    print()
    demo_correlated_subquery(conn)
    print()
    demo_cte_readability(conn)
    print()
    demo_recursive_cte(conn)
    print()
    demo_recursive_series(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Subqueries come in three shapes: SCALAR (one value, used like a constant),
#   IN/ANY (a set for membership), and EXISTS (a boolean for semi/anti-joins).
# - UNCORRELATED subqueries reference nothing outside and evaluate once;
#   CORRELATED subqueries reference the outer row ("your OWN dept average") and
#   conceptually re-run per row — though the optimizer often rewrites to a join.
# - A CTE (WITH) names a subquery for readability and reuse; it reads top-to-
#   bottom and can be referenced multiple times, like a query-scoped view.
# - A RECURSIVE CTE = ANCHOR (base rows) UNION [ALL] a RECURSIVE term that joins
#   back to the CTE; it iterates until no new rows appear. It walks hierarchies
#   (org charts, category trees, BOM) and generates number/date series.
# - Guard recursion against infinite loops: use a depth/termination predicate,
#   or UNION (dedup) instead of UNION ALL when the graph may contain cycles.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Markus Winand, "The WITH Clause" (modern-sql.com) — CTEs as named,
#   query-scoped subqueries and where they aid readability —
#   https://modern-sql.com/feature/with
# - PostgreSQL — "WITH Queries (Common Table Expressions)" — non-recursive and
#   WITH RECURSIVE for hierarchies and generated series —
#   https://www.postgresql.org/docs/current/queries-with.html
# =============================================================================
