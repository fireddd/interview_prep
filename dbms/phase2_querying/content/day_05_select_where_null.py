"""
=============================================================================
Day 5 — SELECT / WHERE, Three-Valued Logic & the NULL Traps
=============================================================================

Probed at: Amazon, Stripe, Meta, Uber — the "do you actually understand NULL"
screen that eliminates people who only ever wrote happy-path SQL.

SELECT is projection (pick columns); WHERE is selection (pick rows). Simple —
until NULL enters. SQL is not two-valued (TRUE/FALSE); it is THREE-valued:
TRUE, FALSE, and UNKNOWN. Almost every subtle query bug in production traces
back to someone forgetting the third value exists. This lesson runs REAL SQL
via stdlib `sqlite3` so every trap below is demonstrated, not asserted in prose.

-----------------------------------------------------------------------------
PROJECTION vs SELECTION vs the rest of the pipeline
-----------------------------------------------------------------------------
Logical evaluation order (NOT the written order):

    FROM  ->  WHERE  ->  GROUP BY  ->  HAVING  ->  SELECT  ->  DISTINCT
          ->  ORDER BY  ->  LIMIT/OFFSET

This is why you cannot reference a SELECT alias in WHERE (WHERE runs first) but
you CAN reference it in ORDER BY (ORDER BY runs after SELECT). Interviewers
love this "why doesn't my alias work in WHERE" question.

-----------------------------------------------------------------------------
THREE-VALUED LOGIC — the heart of the lesson
-----------------------------------------------------------------------------
NULL means "unknown / not applicable", NOT "zero" and NOT "empty string". Any
arithmetic or comparison WITH a NULL yields NULL (UNKNOWN), and WHERE keeps a
row only if its predicate is TRUE — UNKNOWN is discarded just like FALSE.

    x = NULL      -> UNKNOWN   (NEVER TRUE, even when x IS NULL)
    x <> NULL     -> UNKNOWN
    NULL = NULL   -> UNKNOWN   (two unknowns aren't "equal")
    x IS NULL     -> TRUE/FALSE (the ONLY correct NULL test)

Truth tables you should be able to reproduce:

    A     B     A AND B     A OR B
    T     U       U           T
    F     U       F           U
    U     U       U           U

Note AND/OR can "short-circuit" UNKNOWN: F AND U = F, T OR U = T.

-----------------------------------------------------------------------------
THE CLASSIC "NOT IN with a NULL" LANDMINE
-----------------------------------------------------------------------------
    WHERE id NOT IN (SELECT mgr_id FROM emp)      -- mgr_id can be NULL

`NOT IN (…, NULL, …)` expands to `id <> a AND id <> b AND id <> NULL`. That last
term is UNKNOWN, so the whole AND can never be TRUE — the query returns ZERO
rows. This silently breaks anti-join queries in production. Fixes: filter the
NULLs out of the subquery, or use `NOT EXISTS` (covered on Day 6).
=============================================================================
"""

import sqlite3


def build_people_db() -> sqlite3.Connection:
    """In-memory DB of people; `manager_id` and `salary` are intentionally NULLable.

    NULLs here model real gaps: the CEO has no manager, an intern has no salary
    on record yet. Those NULLs are what make the traps below fire.
    """
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE emp (
            id         INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            dept       TEXT,
            salary     INTEGER,          -- NULLable: unknown/unrecorded
            manager_id INTEGER           -- NULLable: CEO reports to nobody
        );
        """
    )
    conn.executemany(
        "INSERT INTO emp (id, name, dept, salary, manager_id) VALUES (?,?,?,?,?)",
        [
            (1, "Ada",   "Eng",   200000, None),   # CEO, no manager
            (2, "Boris", "Eng",   150000, 1),
            (3, "Cleo",  "Eng",   150000, 1),
            (4, "Dev",   "Sales", 120000, 1),
            (5, "Ева",   "Sales", None,   4),       # salary unknown
            (6, "Finn",  None,    90000,  4),        # dept unknown
        ],
    )
    conn.commit()
    return conn


def count_matching(conn: sqlite3.Connection, where_clause: str) -> int:
    """Importable helper: return how many emp rows satisfy `where_clause`.

    Pure-ish (reads only). Lets tests probe three-valued logic by passing raw
    predicates, e.g. count_matching(conn, "salary = NULL") == 0.
    """
    sql = f"SELECT COUNT(*) FROM emp WHERE {where_clause}"
    return conn.execute(sql).fetchone()[0]


def non_managers_correct(conn: sqlite3.Connection) -> list[str]:
    """Return names of employees who manage nobody, done the SAFE way.

    Uses NOT EXISTS so a NULL manager_id in the subquery cannot swallow the
    result (unlike the NOT IN landmine demonstrated below).
    """
    rows = conn.execute(
        """
        SELECT e.name
        FROM emp e
        WHERE NOT EXISTS (
            SELECT 1 FROM emp m WHERE m.manager_id = e.id
        )
        ORDER BY e.name
        """
    ).fetchall()
    return [r[0] for r in rows]


def demo_projection_and_selection(conn: sqlite3.Connection) -> None:
    print("Demo 1: SELECT = projection (columns), WHERE = selection (rows)")
    rows = conn.execute(
        "SELECT name, salary FROM emp WHERE dept = 'Eng' ORDER BY name"
    ).fetchall()
    print(f"  Eng people (name, salary): {rows}")
    assert [r[0] for r in rows] == ["Ada", "Boris", "Cleo"]


def demo_equals_null_is_wrong(conn: sqlite3.Connection) -> None:
    print("Demo 2: `= NULL` NEVER matches — the #1 NULL bug")
    wrong = count_matching(conn, "salary = NULL")     # UNKNOWN for every row
    right = count_matching(conn, "salary IS NULL")     # the correct test
    print(f"  WHERE salary = NULL   -> {wrong} rows (always 0, silently wrong)")
    print(f"  WHERE salary IS NULL  -> {right} rows (Ева)")
    assert wrong == 0 and right == 1


def demo_three_valued_where(conn: sqlite3.Connection) -> None:
    print("Demo 3: UNKNOWN is discarded by WHERE, just like FALSE")
    # 'salary > 100000' is UNKNOWN for Ева (NULL salary), so she is dropped.
    kept = count_matching(conn, "salary > 100000")
    # The complement does NOT get her back — UNKNOWN both ways.
    complement = count_matching(conn, "salary <= 100000")
    total = conn.execute("SELECT COUNT(*) FROM emp").fetchone()[0]
    print(f"  salary > 100000 -> {kept},  salary <= 100000 -> {complement},"
          f"  total {total}")
    print("  -> kept + complement != total, because Ева's NULL is in NEITHER.")
    assert kept + complement == total - 1  # Ева missing from both


def demo_not_in_null_landmine(conn: sqlite3.Connection) -> None:
    print("Demo 4: NOT IN over a NULL-containing subquery returns ZERO rows")
    # manager_id includes NULL (Ada). NOT IN (..., NULL) is never TRUE.
    naive = conn.execute(
        """
        SELECT COUNT(*) FROM emp
        WHERE id NOT IN (SELECT manager_id FROM emp)
        """
    ).fetchone()[0]
    # Fix A: strip NULLs from the subquery.
    fixed = conn.execute(
        """
        SELECT COUNT(*) FROM emp
        WHERE id NOT IN (SELECT manager_id FROM emp WHERE manager_id IS NOT NULL)
        """
    ).fetchone()[0]
    # Fix B: NOT EXISTS is immune to the trap.
    safe = len(non_managers_correct(conn))
    print(f"  NOT IN (has NULL)                 -> {naive} rows (BUG: swallowed all)")
    print(f"  NOT IN (... WHERE IS NOT NULL)    -> {fixed} rows")
    print(f"  NOT EXISTS (recommended)          -> {safe} rows")
    assert naive == 0
    assert fixed == safe and safe > 0


def demo_distinct_order_limit(conn: sqlite3.Connection) -> None:
    print("Demo 5: DISTINCT dedups, ORDER BY sorts (NULLs sort FIRST in SQLite)")
    depts = conn.execute(
        "SELECT DISTINCT dept FROM emp ORDER BY dept"
    ).fetchall()
    print(f"  DISTINCT dept (ASC): {[r[0] for r in depts]}")
    # SQLite sorts NULL as the smallest value, so it leads in ASC order.
    assert depts[0][0] is None

    top2 = conn.execute(
        "SELECT name, salary FROM emp ORDER BY salary DESC LIMIT 2"
    ).fetchall()
    print(f"  top 2 by salary (NULL excluded from top via DESC): {top2}")
    assert top2[0] == ("Ada", 200000)


def demo_alias_scope(conn: sqlite3.Connection) -> None:
    print("Demo 6: a SELECT alias is guaranteed in ORDER BY (SELECT runs first)")
    # ORDER BY runs AFTER SELECT, so the alias 'bonus' is visible portably here.
    rows = conn.execute(
        """
        SELECT name, salary / 10 AS bonus
        FROM emp
        WHERE salary IS NOT NULL
        ORDER BY bonus DESC
        LIMIT 1
        """
    ).fetchall()
    print(f"  highest bonus row (ORDER BY bonus): {rows[0]}")
    assert rows[0] == ("Ada", 20000)

    # STANDARD SQL forbids the alias in WHERE (WHERE evaluates before SELECT), so
    # Postgres/MySQL reject `WHERE bonus > 0` with "column bonus does not exist".
    # SQLite is LENIENT and resolves it anyway — a portability trap. We prove
    # SQLite accepts it; do NOT rely on this on a real engine.
    portable = conn.execute(
        "SELECT COUNT(*) FROM (SELECT salary/10 AS bonus FROM emp) WHERE bonus > 0"
    ).fetchone()[0]
    print(f"  portable form (alias in a derived table): {portable} rows")
    print("  NOTE: SQLite also allows `WHERE bonus>0` directly — Postgres/MySQL do NOT.")
    assert portable == 5  # Ева's NULL salary yields NULL bonus, not > 0


def main() -> None:
    conn = build_people_db()
    demo_projection_and_selection(conn)
    print()
    demo_equals_null_is_wrong(conn)
    print()
    demo_three_valued_where(conn)
    print()
    demo_not_in_null_landmine(conn)
    print()
    demo_distinct_order_limit(conn)
    print()
    demo_alias_scope(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Logical order is FROM->WHERE->GROUP BY->HAVING->SELECT->DISTINCT->ORDER BY->
#   LIMIT. That is why a SELECT alias is invisible to WHERE but usable in ORDER BY.
# - SQL is THREE-valued: TRUE / FALSE / UNKNOWN. WHERE keeps a row only when the
#   predicate is TRUE; UNKNOWN is dropped exactly like FALSE.
# - `= NULL` and `<> NULL` are ALWAYS UNKNOWN. The only correct null test is
#   `IS NULL` / `IS NOT NULL`. NULL means "unknown", not 0 and not ''.
# - `col > x` and `col <= x` together do NOT cover all rows — NULLs fall out of
#   both halves. A predicate and its "complement" are not complementary under NULL.
# - `NOT IN (subquery)` where the subquery yields a NULL returns ZERO rows —
#   a silent production landmine. Filter the NULLs or use NOT EXISTS.
# - Sort/dedupe: DISTINCT removes duplicate rows; ORDER BY has engine-specific
#   NULL placement (SQLite: NULLs first in ASC). Postgres lets you say
#   NULLS FIRST/LAST explicitly.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Markus Winand, "Three-Valued Logic" (modern-sql.com) — how TRUE/FALSE/
#   UNKNOWN propagate and why WHERE keeps only TRUE rows —
#   https://modern-sql.com/concept/three-valued-logic
# - SQLite — "NULL Handling" — engine-by-engine quirks of NULL in comparisons,
#   DISTINCT, and aggregates — https://www.sqlite.org/nulls.html
# - Use-The-Index-Luke — "NULL in the WHERE Clause" — IS NULL and why NULLs
#   are (usually) missing from indexes —
#   https://use-the-index-luke.com/sql/where-clause/null
# =============================================================================
