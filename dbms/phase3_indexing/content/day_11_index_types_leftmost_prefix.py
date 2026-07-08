r"""
=============================================================================
Day 11 — Composite Indexes, the Leftmost-Prefix Rule, and Index Types
=============================================================================

Probed at: Amazon, Uber, Stripe, Meta — "you have index (a, b, c); which of
these queries can use it?" is a near-universal SQL screen.

Runs REAL SQL via `sqlite3`. Yesterday: one B+-tree per single column. Today:
what happens when the index key is MULTIPLE columns, and the precise rule that
decides whether a query can use it.

-----------------------------------------------------------------------------
THE LEFTMOST-PREFIX RULE (memorize this)
-----------------------------------------------------------------------------
A composite index on `(a, b, c)` sorts rows by a, then by b within equal a, then
by c within equal (a, b) — like a phone book sorted by (last, first, middle).

    INDEX (last, first)          rows physically ordered:
    +-----------+----------+     Adams, Bob
    | last      | first    |     Adams, Carol
    +-----------+----------+     Baker, Alice
    | Adams     | Bob      |     Baker, Zoe
    | Adams     | Carol    |     Chen,  Dan
    | Baker     | Alice    |
    +-----------+----------+     "Find everyone named Alice"  -> USELESS:
                                 Alices are scattered across every `last` block.

The index is usable only for a query that constrains a LEFTMOST PREFIX of its
columns. With index (a, b, c):

    WHERE a = ?                         -> YES (prefix {a})
    WHERE a = ? AND b = ?               -> YES (prefix {a, b})
    WHERE a = ? AND b = ? AND c = ?     -> YES (full key)
    WHERE a = ? AND c = ?               -> PARTIAL: uses a, then filters c by scan
    WHERE b = ?                         -> NO usable prefix (skips a) -> SCAN
    WHERE b = ? AND c = ?               -> NO (skips a) -> SCAN

The interviewer's trap: candidates think "the columns are all in the index, so
it's covered." Order is everything. A gap on the left kills the index.

RANGE STOPS THE PREFIX: once a column is used with a range (`>`, `<`, BETWEEN,
LIKE 'x%'), columns to its RIGHT can no longer be used for seeking — the index
is only sorted within an equality-pinned block. So on (a, b): `a = ? AND b > ?`
uses both, but `a > ? AND b = ?` uses only `a` for the seek.

-----------------------------------------------------------------------------
INDEX FLAVORS YOU SHOULD NAME
-----------------------------------------------------------------------------
- COVERING index: contains every column the query reads (SELECT + WHERE +
  ORDER BY), so the engine answers from the index alone — no bookmark lookup
  into the table. EXPLAIN shows "USING COVERING INDEX".
- UNIQUE index: enforces uniqueness AND accelerates lookups; a PRIMARY KEY /
  UNIQUE constraint is backed by one.
- PARTIAL index (SQLite & Postgres; MySQL lacks it): `... WHERE status='open'`
  indexes only the rows you care about — smaller, cheaper to maintain, and only
  usable when the query's WHERE implies the index predicate.
- HASH vs B-TREE: a hash index is O(1) for equality but CANNOT do ranges,
  ORDER BY, or prefix matches, and it can degrade on collisions. B-tree is the
  default because it does equality AND ordered access. SQLite only builds
  B-trees; Postgres offers HASH, GiST, GIN, BRIN for specialized workloads.
=============================================================================
"""

import sqlite3


def build_events_db(n: int = 4000) -> sqlite3.Connection:
    """Events table with a composite index (tenant_id, user_id, created_at)."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE events (
            id         INTEGER PRIMARY KEY,
            tenant_id  INTEGER NOT NULL,
            user_id    INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            kind       TEXT NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO events (tenant_id, user_id, created_at, kind) VALUES (?, ?, ?, ?)",
        [(i % 10, i % 200, 1_700_000_000 + i, "click" if i % 2 else "view") for i in range(n)],
    )
    # Composite index: order is (tenant_id, user_id, created_at).
    conn.execute(
        "CREATE INDEX idx_events_tuc ON events(tenant_id, user_id, created_at)"
    )
    conn.commit()
    return conn


def query_plan(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[str]:
    """EXPLAIN QUERY PLAN detail strings for `sql` (importable, deterministic)."""
    return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()]


def prefix_can_use_index(conn: sqlite3.Connection, where: str, params: tuple = ()) -> bool:
    """Return True iff `SELECT id FROM events WHERE <where>` uses idx_events_tuc.

    A compact, testable probe of the leftmost-prefix rule: pass a WHERE fragment,
    get back whether the planner could seek the composite index (vs full SCAN).
    """
    plan = " ".join(query_plan(conn, f"SELECT id FROM events WHERE {where}", params))
    return "idx_events_tuc" in plan and "SEARCH" in plan


def demo_full_and_partial_prefix(conn: sqlite3.Connection) -> None:
    print("Demo 1: leftmost prefixes CAN use index (tenant_id, user_id, created_at)")
    assert prefix_can_use_index(conn, "tenant_id = ?", (3,))
    assert prefix_can_use_index(conn, "tenant_id = ? AND user_id = ?", (3, 50))
    assert prefix_can_use_index(conn, "tenant_id = ? AND user_id = ? AND created_at = ?",
                                (3, 50, 1_700_000_000))
    print("  tenant_id / tenant_id+user_id / all three  -> all SEARCH via index")
    plan = query_plan(conn, "SELECT id FROM events WHERE tenant_id = ? AND user_id = ?", (3, 50))
    print(f"  example plan: {plan}")


def demo_gap_on_the_left_defeats_index(conn: sqlite3.Connection) -> None:
    print("Demo 2: skipping the leading column -> NO usable prefix -> full SCAN")
    # user_id is the 2nd column; without tenant_id there is no left prefix.
    assert not prefix_can_use_index(conn, "user_id = ?", (50,))
    assert not prefix_can_use_index(conn, "user_id = ? AND created_at = ?", (50, 1_700_000_000))
    plan = query_plan(conn, "SELECT id FROM events WHERE user_id = ?", (50,))
    print(f"  WHERE user_id = ...  -> {plan}  (all three cols indexed, but wrong ORDER)")
    assert any("SCAN" in p for p in plan)


def demo_middle_gap_uses_only_the_prefix(conn: sqlite3.Connection) -> None:
    print("Demo 3: a gap in the MIDDLE -> index seeks the prefix, filters the rest")
    # tenant_id = ? (usable) then created_at = ? but user_id is skipped: SQLite
    # seeks on tenant_id and filters created_at without seeking on it.
    plan = query_plan(
        conn, "SELECT id FROM events WHERE tenant_id = ? AND created_at = ?",
        (3, 1_700_000_030),
    )
    print(f"  WHERE tenant_id=? AND created_at=? -> {plan}")
    assert any("SEARCH" in p and "idx_events_tuc" in p for p in plan)
    print("  -> seeks tenant_id; created_at is a residual filter, not a seek key")


def demo_covering_index(conn: sqlite3.Connection) -> None:
    print("Demo 4: a COVERING index answers the query without touching the table")
    # Everything selected (tenant_id, user_id, created_at) lives in the index.
    plan = query_plan(
        conn, "SELECT tenant_id, user_id, created_at FROM events WHERE tenant_id = ?", (3,)
    )
    print(f"  SELECT indexed cols WHERE tenant_id=? -> {plan}")
    assert any("COVERING INDEX" in p for p in plan)
    # Add `kind` (not in the index) and the covering property is lost.
    plan2 = query_plan(conn, "SELECT tenant_id, kind FROM events WHERE tenant_id = ?", (3,))
    print(f"  SELECT ..., kind (not indexed)        -> {plan2}")
    assert not any("COVERING" in p for p in plan2)


def demo_partial_index(conn: sqlite3.Connection) -> None:
    print("Demo 5: a PARTIAL index only indexes rows matching its predicate")
    conn.execute("CREATE INDEX idx_clicks ON events(user_id) WHERE kind = 'click'")
    conn.commit()
    # Query whose WHERE implies the partial predicate -> can use it.
    plan_hit = query_plan(
        conn, "SELECT id FROM events WHERE kind = 'click' AND user_id = ?", (50,)
    )
    print(f"  WHERE kind='click' AND user_id=? -> {plan_hit}")
    assert any("idx_clicks" in p for p in plan_hit)
    # Query for the OTHER value can't use the partial index.
    plan_miss = query_plan(
        conn, "SELECT id FROM events WHERE kind = 'view' AND user_id = ?", (50,)
    )
    print(f"  WHERE kind='view'  AND user_id=? -> {plan_miss}")
    assert not any("idx_clicks" in p for p in plan_miss)


def demo_unique_index(conn: sqlite3.Connection) -> None:
    print("Demo 6: a UNIQUE index both enforces uniqueness and speeds lookups")
    conn.execute("CREATE UNIQUE INDEX idx_uq_slug ON events(id, kind)")
    # It rejects duplicates:
    try:
        conn.execute("CREATE UNIQUE INDEX idx_bad ON events(kind)")  # kind is NOT unique
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert raised
    print("  building UNIQUE index on a non-unique column -> IntegrityError (as expected)")


def main() -> None:
    conn = build_events_db()
    demo_full_and_partial_prefix(conn)
    print()
    demo_gap_on_the_left_defeats_index(conn)
    print()
    demo_middle_gap_uses_only_the_prefix(conn)
    print()
    demo_covering_index(conn)
    print()
    demo_partial_index(conn)
    print()
    demo_unique_index(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A composite index (a, b, c) is sorted by a, then b, then c. It is usable only
#   for a query constraining a LEFTMOST PREFIX: {a}, {a,b}, {a,b,c}. Skip the
#   leading column and the index is dead weight (full SCAN).
# - A RANGE on a column stops the prefix: columns to its right can't be seek keys.
#   Put equality columns first, the range/sort column last.
# - COVERING index = holds every column the query touches -> answered from the
#   index, no bookmark lookup ("USING COVERING INDEX"). Adding a non-indexed
#   column to the SELECT loses it.
# - PARTIAL index (SQLite/Postgres, not MySQL) indexes a subset via WHERE; only
#   usable when the query's predicate implies the index's. UNIQUE index enforces
#   uniqueness and accelerates lookups.
# - HASH = O(1) equality only; B-TREE = equality + ranges + ORDER BY, so it's the
#   default. SQLite only ships B-trees; Postgres adds hash/GIN/GiST/BRIN.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Use The Index, Luke — "The Right Column Order in Multi-Column Indexes" —
#   why a concatenated index serves only a leftmost prefix and column order
#   is everything —
#   https://use-the-index-luke.com/sql/where-clause/the-equals-operator/concatenated-keys
# - Use The Index, Luke — "Index-Only Scan: Avoiding Table Access" — how a
#   covering index answers a query without the bookmark lookup —
#   https://use-the-index-luke.com/sql/clustering/index-only-scan-covering-index
# - PostgreSQL — Multicolumn Indexes — the leftmost-prefix rule and which
#   index types (B-tree/GiST/GIN/BRIN) support multiple columns —
#   https://www.postgresql.org/docs/current/indexes-multicolumn.html
# =============================================================================
