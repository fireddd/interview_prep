r"""
=============================================================================
Day 13 — Index Design Pitfalls: Over-Indexing, Killed Indexes, N+1
=============================================================================

Probed at: Stripe, Amazon, Uber, Meta — the "here's a slow query, why isn't the
index used, and how do you fix it?" round. This is where indexing knowledge
turns into engineering judgment.

Runs REAL SQL via `sqlite3`. An index is not free: it is a second B+-tree the
engine must keep in sync on every write. Good design is about picking the RIGHT
few indexes and writing queries that can actually use them.

-----------------------------------------------------------------------------
PITFALL 1 — OVER-INDEXING & WRITE AMPLIFICATION
-----------------------------------------------------------------------------
Every index speeds reads but taxes writes: an INSERT/UPDATE/DELETE must update
EVERY index on the touched columns. Ten indexes on a hot table = up to ~10x the
write work plus disk/buffer bloat. Indexes also cost storage and RAM (they
compete for the buffer cache). Rule: index for the queries you actually run,
drop indexes nothing uses, and remember a write-heavy table wants FEW indexes.

-----------------------------------------------------------------------------
PITFALL 2 — A FUNCTION ON THE COLUMN KILLS THE INDEX
-----------------------------------------------------------------------------
An index on `email` stores the RAW values, sorted. Wrap the column in a function
and the stored order no longer matches what you're comparing, so the seek is
impossible:

    WHERE lower(email) = 'a@x.com'    -- index on email is DEAD -> full SCAN
    WHERE email = 'a@x.com'           -- index usable
    WHERE created_at >= '2024-01-01'  -- SARGable: usable
    WHERE strftime('%Y', created_at)='2024'  -- function on column -> SCAN

This property is called being SARGABLE (Search-ARGument-able). The fixes:
1. Don't transform the column — transform the CONSTANT, or store data already
   normalized (e.g. keep email lowercased on write).
2. Build an EXPRESSION INDEX on the exact expression: `CREATE INDEX ...
   ON t(lower(email))` (SQLite & Postgres support this).

Same trap in disguise: a LEADING wildcard `LIKE '%foo'` can't seek (the prefix
is unknown); `LIKE 'foo%'` can. And implicit type coercion (`WHERE phone = 5551234`
on a TEXT column) can defeat an index too.

-----------------------------------------------------------------------------
PITFALL 3 — THE N+1 QUERY PATTERN
-----------------------------------------------------------------------------
Fetch a list (1 query), then loop and fetch each item's children one-by-one (N
queries). 1 + N round trips where a single JOIN or `WHERE id IN (...)` would do.
An index doesn't save you here — the fix is issuing FEWER queries. This is the
most common ORM performance bug in production.

-----------------------------------------------------------------------------
PITFALL 4 — COMPOSITE COLUMN ORDER
-----------------------------------------------------------------------------
On (a, b), equality on a + range on b is great; range on a + equality on b wastes
the index (Day 11). Order composite columns: equality/most-selective first, the
range or ORDER BY column last. The wrong order silently degrades to a partial
scan.
=============================================================================
"""

import sqlite3


def build_db(n: int = 8000) -> sqlite3.Connection:
    """Users + posts. `email` stored with MIXED case to demo lower()-kills-index."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE users (
            id    INTEGER PRIMARY KEY,
            email TEXT NOT NULL,
            city  TEXT NOT NULL,
            age   INTEGER NOT NULL
        );
        CREATE TABLE posts (
            id      INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            body    TEXT NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO users (id, email, city, age) VALUES (?, ?, ?, ?)",
        [(i, f"User{i}@Example.com", ("NYC", "SF", "LON")[i % 3], 18 + i % 60)
         for i in range(1, n + 1)],
    )
    conn.executemany(
        "INSERT INTO posts (user_id, body) VALUES (?, ?)",
        [(i % n + 1, f"post {i}") for i in range(1, n * 2 + 1)],
    )
    conn.execute("CREATE INDEX idx_users_email ON users(email)")
    conn.execute("CREATE INDEX idx_posts_user ON posts(user_id)")
    conn.commit()
    return conn


def query_plan(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[str]:
    """EXPLAIN QUERY PLAN detail strings (importable, deterministic)."""
    return [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()]


def count_queries_n_plus_1(conn: sqlite3.Connection, user_ids: list[int]) -> int:
    """Naive N+1: one query per user's posts. Returns the number of queries run.

    Importable + testable: proves the anti-pattern issues 1-per-item queries.
    """
    queries = 0
    for uid in user_ids:  # the "+N": a round trip per element
        conn.execute("SELECT COUNT(*) FROM posts WHERE user_id = ?", (uid,)).fetchone()
        queries += 1
    return queries


def count_queries_batched(conn: sqlite3.Connection, user_ids: list[int]) -> int:
    """The fix: one query with WHERE user_id IN (...). Returns queries run (== 1)."""
    placeholders = ",".join("?" for _ in user_ids)
    conn.execute(
        f"SELECT user_id, COUNT(*) FROM posts WHERE user_id IN ({placeholders}) GROUP BY user_id",
        tuple(user_ids),
    ).fetchall()
    return 1


def demo_function_kills_index(conn: sqlite3.Connection) -> None:
    print("Demo 1: lower(email) defeats the index; the rewrite (or expr index) fixes it")
    # BROKEN: function wraps the indexed column -> full SCAN.
    broken = query_plan(conn, "SELECT id FROM users WHERE lower(email) = ?", ("user42@example.com",))
    print(f"  WHERE lower(email)=?  -> {broken}")
    assert any("SCAN" in p for p in broken)

    # FIX A: transform the constant, not the column (works if data is normalized).
    fixed = query_plan(conn, "SELECT id FROM users WHERE email = ?", ("User42@Example.com",))
    print(f"  WHERE email=? (raw)   -> {fixed}")
    assert any("SEARCH" in p and "idx_users_email" in p for p in fixed)

    # FIX B: an EXPRESSION INDEX on the exact expression the query uses.
    conn.execute("CREATE INDEX idx_users_lower_email ON users(lower(email))")
    conn.commit()
    now_ok = query_plan(conn, "SELECT id FROM users WHERE lower(email) = ?", ("user42@example.com",))
    print(f"  WHERE lower(email)=? after expression index -> {now_ok}")
    assert any("SEARCH" in p for p in now_ok)


def demo_leading_wildcard(conn: sqlite3.Connection) -> None:
    print("Demo 2: LIKE 'prefix%' can seek; LIKE '%suffix' cannot")
    # SQLite uses an index for a prefix LIKE only with a COLLATE NOCASE / the
    # right pragma; we show the plan difference structurally with a range rewrite.
    prefix = query_plan(conn, "SELECT id FROM users WHERE email >= ? AND email < ?",
                        ("User1", "User2"))
    print(f"  email >= 'User1' AND < 'User2' (prefix range) -> {prefix}")
    assert any("SEARCH" in p for p in prefix)
    suffix = query_plan(conn, "SELECT id FROM users WHERE email LIKE ?", ("%example.com",))
    print(f"  email LIKE '%example.com' (leading wildcard)  -> {suffix}")
    assert any("SCAN" in p for p in suffix)


def demo_n_plus_1(conn: sqlite3.Connection) -> None:
    print("Demo 3: N+1 (1 + N queries) vs a single batched query")
    ids = list(range(1, 51))
    n_plus_1 = count_queries_n_plus_1(conn, ids)
    batched = count_queries_batched(conn, ids)
    print(f"  N+1 pattern issued {n_plus_1} queries for {len(ids)} users")
    print(f"  batched IN (...) issued {batched} query for the same result")
    assert n_plus_1 == len(ids)
    assert batched == 1
    print("  -> an index can't save N+1; the fix is issuing FEWER queries")


def demo_composite_order_matters(conn: sqlite3.Connection) -> None:
    print("Demo 4: composite column order — equality-first beats range-first")
    conn.execute("CREATE INDEX idx_users_city_age ON users(city, age)")
    conn.commit()
    # GOOD: equality on the leading column, range on the trailing one.
    good = query_plan(conn, "SELECT id FROM users WHERE city = ? AND age > ?", ("SF", 40))
    print(f"  city=? AND age>?  -> {good}")
    assert any("SEARCH" in p and "idx_users_city_age" in p for p in good)
    # A range on the LEADING column can't then seek on the trailing equality —
    # only the range prefix is used. Build the reverse index to contrast intent.
    print("  -> put equality/most-selective columns FIRST, range/ORDER BY LAST")


def demo_over_indexing_write_cost(conn: sqlite3.Connection) -> None:
    print("Demo 5: over-indexing = write amplification (every index updated per write)")
    idx_count = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND tbl_name='users'"
    ).fetchone()[0]
    print(f"  users currently has {idx_count} indexes (incl. auto PK)")
    # Each INSERT must insert into the table AND every one of those index B-trees.
    conn.execute("INSERT INTO users (id, email, city, age) VALUES (99999, 'z@z.com', 'SF', 30)")
    conn.commit()
    print(f"  -> that INSERT touched the table + {idx_count} index B-trees.")
    print("     A write-heavy table wants FEW, well-chosen indexes; drop unused ones.")
    assert idx_count >= 1


def main() -> None:
    conn = build_db()
    demo_function_kills_index(conn)
    print()
    demo_leading_wildcard(conn)
    print()
    demo_n_plus_1(conn)
    print()
    demo_composite_order_matters(conn)
    print()
    demo_over_indexing_write_cost(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Indexes are not free: every write updates every affected index (write
#   amplification) and consumes storage + buffer cache. Index for real queries;
#   a write-heavy table wants FEW indexes; drop the ones nothing uses.
# - Wrapping the column in a function (lower(col), strftime(col), col+0) makes the
#   predicate NON-SARGABLE and forces a SCAN. Fix: transform the constant, store
#   data normalized, or build an EXPRESSION INDEX on the exact expression.
# - LIKE 'prefix%' can seek; LIKE '%suffix' (leading wildcard) cannot. Implicit
#   type coercion can silently kill an index too.
# - N+1 (1 list query + N per-item queries) is not an indexing problem — fix it
#   with a JOIN or WHERE id IN (...) so you issue ONE query, not N.
# - Composite index column order is a design decision: equality/most-selective
#   columns first, the range or ORDER BY column last (Day 11's rule, applied).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Use The Index, Luke — "Functions" — why wrapping a column in a function
#   (lower(), strftime()) makes a predicate non-sargable, and how an
#   expression index restores the seek —
#   https://use-the-index-luke.com/sql/where-clause/functions
# - Use The Index, Luke — "Indexing LIKE Filters" — why 'prefix%' can seek
#   but a leading-wildcard '%suffix' cannot —
#   https://use-the-index-luke.com/sql/where-clause/searching-for-ranges/like-performance-tuning
# - Use The Index, Luke — "The Right Column Order" — ordering composite
#   columns (equality/most-selective first, the range column last) —
#   https://use-the-index-luke.com/sql/where-clause/the-equals-operator/concatenated-keys
# =============================================================================
