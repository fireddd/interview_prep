"""
=============================================================================
CAPSTONE — Index Tuning Lab (prove every claim with EXPLAIN QUERY PLAN)
=============================================================================

Probed at: Google, Amazon, Stripe, Uber, Databricks — the "this query is slow,
here's the plan, fix it" round. This capstone ties Phase 3 together (Day 10
B+-tree internals, Day 11 composite indexes & the leftmost-prefix rule, Day 12
EXPLAIN QUERY PLAN, Day 12b join algorithms, Day 12c the cost-based optimizer,
Day 13 index-design pitfalls).

REAL SQL on `sqlite3` (in-memory), stdlib only. We generate 20,000 rows with a
SEEDED RNG (deterministic, runs in well under a second) so the planner's choices
are real, then read `EXPLAIN QUERY PLAN` (EQP) to PROVE — not assert in prose —
each of the following:

  1. A full SCAN becomes an index SEARCH after CREATE INDEX.
  2. The leftmost-prefix rule: a composite index on (amount, status) serves
     `WHERE amount=?` and `WHERE amount=? AND status=?` but NOT `WHERE status=?`
     (we use a HIGH-CARDINALITY leading column so SQLite's skip-scan doesn't apply).
  3. A COVERING index answers a query from the index alone ("USING COVERING
     INDEX") with no table lookup.
  4. Index-killing predicates — `WHERE lower(email)=?`, `WHERE amount+0=?`, and a
     leading-wildcard `LIKE '%x'` — fall back to a SCAN, and an EXPRESSION index
     rescues the `lower(email)` case.
  5. The N+1 query pattern (1 + N round trips) vs a single JOIN (1 query), with a
     real statement tally taken from the driver.

-----------------------------------------------------------------------------
HOW TO READ EQP
-----------------------------------------------------------------------------
  SCAN t                       -> full table scan, O(n): read every row.
  SEARCH t USING INDEX ...     -> B+-tree seek, O(log n): jump to matches.
  SEARCH t USING COVERING ...  -> seek AND answered from the index (no table hop).
The last column of each EQP row is the human-readable 'detail' string; we match
on it.

-----------------------------------------------------------------------------
HONEST SQLITE CAVEAT
-----------------------------------------------------------------------------
SQLite's query planner is deliberately SIMPLER than Postgres's cost-based
optimizer: it leans on the leftmost-column stats from `sqlite_stat1` (populated
by ANALYZE) and a small set of heuristics, and it picks at most one index per
table per query. The SHAPES it exposes — SCAN vs SEARCH, covering indexes,
SARGability, the leftmost-prefix rule — are exactly the ones Postgres/MySQL show,
which is why they transfer. But do not read SQLite's specific cost numbers as if
they were Postgres's. We run ANALYZE so the planner has real statistics.
=============================================================================
"""

from __future__ import annotations

import random
import sqlite3

N_ROWS = 20_000
N_USERS = 500
STATUSES = ("new", "paid", "shipped", "refunded")


# --- Deterministic data generation ------------------------------------------

def build_events(n: int = N_ROWS) -> sqlite3.Connection:
    """In-memory `events` (+ `users`) table seeded deterministically.

    20k rows is enough that a full SCAN and an index SEARCH make genuinely
    different plans, while a single transaction + executemany keeps it fast.
    """
    rng = random.Random(20260709)                 # fixed seed -> reproducible
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE users (
            id   INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE events (
            id         INTEGER PRIMARY KEY,
            user_id    INTEGER NOT NULL,
            status     TEXT NOT NULL,
            email      TEXT NOT NULL,
            created_day TEXT NOT NULL,             -- 'YYYY-MM-DD'
            amount     INTEGER NOT NULL
        );
        """
    )
    conn.executemany("INSERT INTO users VALUES (?,?)",
                     [(u, f"User{u}") for u in range(1, N_USERS + 1)])
    rows = []
    for i in range(1, n + 1):
        uid = rng.randint(1, N_USERS)
        rows.append((
            i,
            uid,
            STATUSES[rng.randrange(len(STATUSES))],
            f"user{uid}@ex.com",
            f"2026-{rng.randint(1, 3):02d}-{rng.randint(1, 28):02d}",
            rng.randint(1, 10_000),
        ))
    conn.executemany("INSERT INTO events VALUES (?,?,?,?,?,?)", rows)
    conn.commit()
    return conn


# --- EQP helpers -------------------------------------------------------------

def plan_detail(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> str:
    """Return the concatenated EXPLAIN QUERY PLAN 'detail' text for a query."""
    plan = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
    return " | ".join(row[-1] for row in plan)


def uses_search(detail: str) -> bool:
    """True when the planner SEARCHes an index rather than SCANning the table."""
    return "SEARCH" in detail and "INDEX" in detail


# --- Demos ------------------------------------------------------------------

def demo_scan_becomes_search() -> None:
    print("Demo 1: a SCAN becomes a SEARCH after CREATE INDEX")
    conn = build_events()
    sql = "SELECT id FROM events WHERE created_day = ?"
    before = plan_detail(conn, sql, ("2026-02-15",))
    print(f"  before: {before}")
    assert before.startswith("SCAN")                    # no index yet -> full scan

    conn.execute("CREATE INDEX idx_day ON events(created_day)")
    conn.execute("ANALYZE")                             # give the planner real stats
    after = plan_detail(conn, sql, ("2026-02-15",))
    print(f"  after : {after}")
    assert uses_search(after), "expected an index SEARCH after CREATE INDEX"
    conn.close()


def demo_leftmost_prefix() -> None:
    print("Demo 2: the leftmost-prefix rule on composite index (amount, status)")
    conn = build_events()
    # `amount` is high-cardinality (~8.6k distinct in 20k rows), so SQLite will
    # NOT fall back to a skip-scan for the non-prefix query — the rule shows cleanly.
    conn.execute("CREATE INDEX idx_amount_status ON events(amount, status)")
    conn.execute("ANALYZE")

    # Leftmost column alone -> usable (SEEK).
    d_amount = plan_detail(conn, "SELECT id FROM events WHERE amount = ?", (500,))
    # Full prefix -> usable (SEEK).
    d_both = plan_detail(
        conn, "SELECT id FROM events WHERE amount = ? AND status = ?", (500, "paid"))
    # Skips the leftmost column -> NOT a usable prefix -> no seek, must SCAN.
    d_status = plan_detail(conn, "SELECT id FROM events WHERE status = ?", ("paid",))

    print(f"  WHERE amount=?             -> {d_amount}")
    print(f"  WHERE amount=? AND status=? -> {d_both}")
    print(f"  WHERE status=?             -> {d_status}")
    assert uses_search(d_amount), "leftmost column should seek the index"
    assert uses_search(d_both), "full prefix should seek the index"
    # 'SCAN ... USING COVERING INDEX' is still a full scan (no seek): the point is
    # `status` alone cannot jump to matching rows.
    assert d_status.startswith("SCAN"), "status alone skips the prefix -> scan"
    conn.close()


def demo_covering_index() -> None:
    print("Demo 3: a COVERING index answers from the index (no table lookup)")
    conn = build_events()

    # A plain index on user_id: the seek finds row ids, then hops to the table
    # to read `amount` -> 'USING INDEX' (not covering).
    conn.execute("CREATE INDEX idx_user ON events(user_id)")
    conn.execute("ANALYZE")
    non_cover = plan_detail(
        conn, "SELECT amount FROM events WHERE user_id = ?", (42,))
    print(f"  index(user_id):        {non_cover}")
    assert "USING INDEX" in non_cover and "COVERING" not in non_cover

    # Widen the index to (user_id, amount): now every column the query reads lives
    # in the index -> 'USING COVERING INDEX', the table is never touched.
    conn.execute("DROP INDEX idx_user")
    conn.execute("CREATE INDEX idx_user_amount ON events(user_id, amount)")
    conn.execute("ANALYZE")
    cover = plan_detail(conn, "SELECT amount FROM events WHERE user_id = ?", (42,))
    print(f"  index(user_id,amount): {cover}")
    assert "USING COVERING INDEX" in cover, "expected a covering-index plan"
    conn.close()


def demo_index_killers() -> None:
    print("Demo 4: index-killing predicates fall back to SCAN (and the fixes)")
    conn = build_events()
    conn.execute("CREATE INDEX idx_email ON events(email)")
    conn.execute("CREATE INDEX idx_amount ON events(amount)")
    conn.execute("ANALYZE")

    # A function on the column defeats the raw-value index -> SCAN.
    killed = plan_detail(
        conn, "SELECT id FROM events WHERE lower(email) = ?", ("user42@ex.com",))
    print(f"  WHERE lower(email)=?  -> {killed}")
    assert killed.startswith("SCAN")

    # Arithmetic on the column is non-SARGable -> SCAN.
    arith = plan_detail(conn, "SELECT id FROM events WHERE amount + 0 = ?", (500,))
    print(f"  WHERE amount+0=?      -> {arith}")
    assert arith.startswith("SCAN")

    # Leading-wildcard LIKE can't seek a prefix -> SCAN; trailing wildcard can.
    lead = plan_detail(conn, "SELECT id FROM events WHERE email LIKE ?", ("%42@ex.com",))
    print(f"  WHERE email LIKE '%x' -> {lead}")
    assert lead.startswith("SCAN")

    # Fix the lower(email) case with an EXPRESSION index on the exact expression.
    conn.execute("CREATE INDEX idx_lower_email ON events(lower(email))")
    conn.execute("ANALYZE")
    fixed = plan_detail(
        conn, "SELECT id FROM events WHERE lower(email) = ?", ("user42@ex.com",))
    print(f"  after expression index -> {fixed}")
    assert uses_search(fixed), "expression index should rescue the query"
    conn.close()


class _StmtCounter:
    """Counts SQL statements the driver actually executes, via a trace callback.

    Proves the N+1 vs single-JOIN difference with a REAL tally rather than by
    inspecting the code path.
    """

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, sql: str) -> None:
        self.count += 1


def demo_n_plus_1_vs_join() -> None:
    print("Demo 5: the N+1 pattern (1+N queries) vs one JOIN (1 query)")
    conn = build_events()
    conn.execute("CREATE INDEX idx_user ON events(user_id)")
    user_ids = list(range(1, 21))                       # 20 users

    # N+1: one query for the list, then one per user for their event count.
    counter = _StmtCounter()
    conn.set_trace_callback(counter)
    users = conn.execute(
        "SELECT id FROM users WHERE id <= 20 ORDER BY id").fetchall()   # query #1
    n_plus_1_total = 0
    for (uid,) in users:                                # +N queries
        cnt = conn.execute(
            "SELECT COUNT(*) FROM events WHERE user_id = ?", (uid,)).fetchone()[0]
        n_plus_1_total += cnt
    conn.set_trace_callback(None)
    n_plus_1_queries = counter.count
    print(f"  N+1: {n_plus_1_queries} queries issued for {len(user_ids)} users")
    assert n_plus_1_queries == 1 + len(user_ids)        # exactly 1 + N

    # Single JOIN: one grouped query returns every user's count at once.
    counter2 = _StmtCounter()
    conn.set_trace_callback(counter2)
    joined = conn.execute(
        """
        SELECT u.id, COUNT(e.id)
        FROM users u LEFT JOIN events e ON e.user_id = u.id
        WHERE u.id <= 20
        GROUP BY u.id
        """
    ).fetchall()
    conn.set_trace_callback(None)
    join_total = sum(c for _, c in joined)
    print(f"  JOIN: {counter2.count} query returns all {len(joined)} counts")
    assert counter2.count == 1                          # a single round trip
    assert join_total == n_plus_1_total                 # identical answer, less work
    conn.close()


def main() -> None:
    demo_scan_becomes_search()
    print()
    demo_leftmost_prefix()
    print()
    demo_covering_index()
    print()
    demo_index_killers()
    print()
    demo_n_plus_1_vs_join()
    print("\nCapstone passed: SCAN->SEARCH, leftmost prefix, covering index, "
          "index killers, and N+1 vs JOIN — all proven via EXPLAIN QUERY PLAN.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - EXPLAIN QUERY PLAN turns "I think this is slow" into proof: SCAN = read every
#   row (O(n)); SEARCH USING INDEX = B+-tree seek (O(log n)). Read the plan first.
# - The leftmost-prefix rule decides composite-index usability: index (a,b) serves
#   WHERE a and WHERE a AND b, but NOT WHERE b alone — a gap on the left kills it.
# - A COVERING index (every column the query reads) answers straight from the
#   index ("USING COVERING INDEX"), skipping the table lookup entirely.
# - Predicates must be SARGable: a function/arithmetic on the column or a leading
#   wildcard forces a SCAN. Fix by transforming the constant, storing normalized
#   data, or building an EXPRESSION index on the exact expression.
# - An index cannot fix N+1: 1+N round trips is an application problem — collapse
#   it to ONE JOIN (or WHERE id IN (...)). SQLite's planner is simpler than
#   Postgres's CBO, but the plan SHAPES it reveals transfer directly.
# =============================================================================
