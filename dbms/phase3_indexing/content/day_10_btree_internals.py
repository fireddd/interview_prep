r"""
=============================================================================
Day 10 — B+-Tree Internals: Why Indexes Are Fast
=============================================================================

Probed at: Uber, DE Shaw, Amazon, Google — the "how does an index actually
work" question that separates people who *use* databases from people who
*understand* them.

This lesson runs REAL SQL via Python's stdlib `sqlite3`. Indexes are the #1
performance lever in relational databases, and almost every mainstream engine
(SQLite, Postgres, MySQL/InnoDB, Oracle) implements them as B+-trees. Know the
data structure and the rest of indexing follows.

-----------------------------------------------------------------------------
WHY A B+-TREE (AND NOT A BINARY TREE / HASH MAP)?
-----------------------------------------------------------------------------
A table with no index is a HEAP: to find rows matching `WHERE x = 5` the engine
must read every row — a FULL TABLE SCAN, O(n). With n = 100M rows that is a
disaster. An index gives you O(log n) lookups instead.

Why a B+-tree specifically, rather than a balanced BINARY tree?
- Disk/SSD I/O happens in PAGES (SQLite default 4KB), not single values. A
  binary tree stores one key per node -> one page read per comparison -> ~log2(n)
  page reads. A B+-tree packs HUNDREDS of keys per page, so its fan-out is huge
  and its height is tiny: a 3-4 level tree indexes billions of rows. Fewer page
  reads = fewer disk seeks = faster.
- It stays BALANCED under inserts/deletes, so worst case == average case.

Why not a HASH map (O(1))? Hashes only do EQUALITY (`= 5`). A B+-tree keeps keys
SORTED, so it also serves RANGE queries (`BETWEEN`, `<`, `>`), prefix matches,
`ORDER BY`, and `MIN/MAX` — for free. That versatility is why B-tree is the
default index type everywhere.

    B+-TREE (fan-out shown tiny for the diagram; real fan-out ~hundreds)

                     [ 30 | 60 ]                <- internal (router) pages:
                    /     |     \                   keys guide the search,
              [10|20]  [40|50]  [70|80]             they hold NO row data
               |  |     |  |     |  |
    leaves -> [rows sorted by key, linked left->right for range scans ]
              10 20    40 50    70 80

    Search for 50:  root(50>30, 50<60 -> middle) -> leaf[40|50] -> found.
    3 pages read regardless of table size class. That is O(log n).

-----------------------------------------------------------------------------
CLUSTERED vs SECONDARY (the distinction interviewers push on)
-----------------------------------------------------------------------------
CLUSTERED index: the table's rows are stored IN the leaf pages of the index,
physically ordered by the key. There is exactly ONE per table (data can only be
laid out one way). In SQLite the clustered key is the hidden `rowid` (or, with
`WITHOUT ROWID`, your declared PRIMARY KEY). In MySQL/InnoDB the PRIMARY KEY is
always clustered. In Postgres, heap tables are NOT clustered (a caveat to name).

SECONDARY index: a separate B+-tree whose leaves hold (indexed-column, rowid).
Looking up via a secondary index finds the rowid, then does a second lookup into
the clustered structure to fetch the full row — the "bookmark lookup". This is
why a COVERING index (Day 11) that contains every column you SELECT is faster:
it skips the second hop.

    Secondary index on `email`        Clustered (by rowid)
    +-----------------+-------+       +-------+------------------+
    | email           | rowid |       | rowid | ...full row...   |
    +-----------------+-------+  -->  +-------+------------------+
    | a@x.com         |   42  | rowid | 42    | Alice, ...       |
    +-----------------+-------+  hop  +-------+------------------+

-----------------------------------------------------------------------------
HEAP STORAGE vs CLUSTERED STORAGE (and what the secondary index points AT)
-----------------------------------------------------------------------------
A table's rows live in one of two physical layouts, and this decides what a
secondary index's leaf actually stores:

  HEAP: rows are dumped wherever there is free space, in no order. Each row has a
    physical address — a ROW ID: `(file, page, slot)`. Postgres calls it the
    `ctid`. Secondary indexes point at that physical address. Inserts are fast
    (append to any page with room); range scans and ORDER BY must sort.

  CLUSTERED: the table IS the leaf level of the primary-key B+-tree, physically
    sorted by that key. Range scans and ORDER BY on the key are sequential reads.
    Inserts in random key order cause PAGE SPLITS, so a monotonically increasing
    PK (auto-increment) is the friendly case.

  Postgres   -> heap. PRIMARY KEY creates an ordinary (non-clustered) unique
                index; the `CLUSTER` command is a ONE-TIME physical reorder that
                is not maintained afterwards. Secondary index leaves store ctids.
                An UPDATE writes a new row version, so ctids move — which is why
                Postgres needs VACUUM and why HOT updates (same page, no indexed
                column changed) are an important optimization.
  InnoDB      -> clustered on the PK. Secondary index leaves store the PRIMARY
                KEY VALUE, not a physical address. Two consequences an
                interviewer will chase: (1) rows can move without touching any
                secondary index; (2) a WIDE primary key is copied into EVERY
                secondary index, bloating all of them — so prefer a narrow,
                monotonic PK (`BIGINT` id, not a UUIDv4 string, which is both
                wide and random and therefore also causes page splits).

-----------------------------------------------------------------------------
THE OTHER FAMILY: LSM TREES (the write-optimized alternative)
-----------------------------------------------------------------------------
A B+-tree updates a page IN PLACE: random I/O, read-modify-write, and a page
split when a leaf fills. That caps write throughput. An LSM tree instead buffers
writes in an in-memory sorted MEMTABLE (plus a write-ahead log), flushes it to an
immutable sorted SSTABLE, and merges SSTables in the background (COMPACTION). All
writes become sequential appends.

  B+ TREE                       LSM TREE
  in-place update, random I/O   append-only, sequential I/O
  low read amplification        higher read amp (check memtable + N SSTables,
    (one root-to-leaf path)       mitigated by BLOOM FILTERS per SSTable)
  low space amplification       higher (old versions + tombstones until compaction)
  lower write amp, but a        higher write amp (compaction rewrites data
    tiny update rewrites a page   repeatedly) — amortized, and sequential
  reads / balanced workloads    write-heavy ingest: logs, time series, events
  InnoDB, Postgres, SQL Server  RocksDB, Cassandra, HBase, LevelDB, ScyllaDB

Deletes in an LSM are TOMBSTONES (a marker that shadows older values) reclaimed
only at compaction — the same trick as Elasticsearch's deleted-doc markers and
Aerospike's durable-delete tombstones. Day 25/25b build a real LSM engine.
=============================================================================
"""

import sqlite3


def build_users_db(n: int = 5000) -> sqlite3.Connection:
    """In-memory users table with `n` rows and a secondary index on email.

    `id INTEGER PRIMARY KEY` aliases SQLite's clustered rowid, so lookups by id
    hit the clustered B+-tree. We add a secondary index on `email` to contrast.
    """
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE users (
            id    INTEGER PRIMARY KEY,   -- clustered key (rowid alias)
            email TEXT NOT NULL,
            name  TEXT NOT NULL,
            age   INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO users (id, email, name, age) VALUES (?, ?, ?, ?)",
        [(i, f"user{i}@example.com", f"User {i}", 18 + (i % 60)) for i in range(1, n + 1)],
    )
    conn.execute("CREATE INDEX idx_users_email ON users(email)")
    conn.commit()
    return conn


def query_plan(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[str]:
    """Return the EXPLAIN QUERY PLAN detail strings (the human-readable column).

    Importable + deterministic: given a connection and a query, returns the
    list of plan lines like 'SEARCH users USING INDEX idx_users_email (email=?)'.
    Assert on stable SUBSTRINGS ('SEARCH', 'SCAN', 'USING INDEX') — the exact
    text can vary between SQLite versions.
    """
    rows = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
    return [r[3] for r in rows]


def uses_index(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> bool:
    """True iff the planner chose an index SEARCH (not a full SCAN) for `sql`."""
    plan = " ".join(query_plan(conn, sql, params))
    return "USING INDEX" in plan or "USING COVERING INDEX" in plan or "USING PRIMARY KEY" in plan


def demo_scan_vs_search(conn: sqlite3.Connection) -> None:
    print("Demo 1: full SCAN (no index) vs index SEARCH")
    # `name` has no index -> the engine must read every row.
    plan_scan = query_plan(conn, "SELECT * FROM users WHERE name = ?", ("User 42",))
    print(f"  WHERE name = ...  -> {plan_scan}")
    assert any("SCAN" in p for p in plan_scan)

    # `email` is indexed -> O(log n) descent into the B+-tree.
    plan_search = query_plan(conn, "SELECT * FROM users WHERE email = ?", ("user42@example.com",))
    print(f"  WHERE email = ... -> {plan_search}")
    assert any("SEARCH" in p and "USING INDEX" in p for p in plan_search)


def demo_clustered_pk_lookup(conn: sqlite3.Connection) -> None:
    print("Demo 2: lookup by clustered key (INTEGER PRIMARY KEY = rowid)")
    plan = query_plan(conn, "SELECT name FROM users WHERE id = ?", (42,))
    print(f"  WHERE id = 42 -> {plan}")
    # The PK IS the clustered structure; no separate index needed.
    assert any("SEARCH" in p for p in plan)
    row = conn.execute("SELECT name FROM users WHERE id = 42").fetchone()
    assert row[0] == "User 42"
    print(f"  fetched row -> {row[0]!r}")


def demo_range_query_uses_sorted_index(conn: sqlite3.Connection) -> None:
    print("Demo 3: B+-tree serves RANGE queries because keys are kept SORTED")
    # A hash index could not do this; a B+-tree walks a contiguous leaf range.
    plan = query_plan(
        conn, "SELECT email FROM users WHERE email BETWEEN ? AND ?",
        ("user100@example.com", "user102@example.com"),
    )
    print(f"  WHERE email BETWEEN ... -> {plan}")
    # It's a SEARCH over an index range (may be COVERING since we select email).
    assert any("SEARCH" in p and "INDEX" in p for p in plan)


def demo_secondary_index_bookmark_lookup(conn: sqlite3.Connection) -> None:
    print("Demo 4: secondary index finds the rowid, then a second hop fetches the row")
    # Selecting non-indexed columns (name, age) forces the bookmark lookup into
    # the clustered table. A COVERING index (Day 11) would avoid the second hop.
    plan = query_plan(conn, "SELECT name, age FROM users WHERE email = ?", ("user7@example.com",))
    print(f"  SELECT name,age WHERE email=... -> {plan}")
    assert any("USING INDEX idx_users_email" in p for p in plan)
    # Not a COVERING index here: name/age are not in the index, so a hop happens.
    assert not any("COVERING" in p for p in plan)
    print("  -> non-covering: index gives rowid, clustered lookup fetches name/age")


def demo_without_rowid_clusters_your_key(conn: sqlite3.Connection) -> None:
    print("Demo 5: WITHOUT ROWID makes YOUR primary key the clustered index")
    conn.executescript(
        """
        CREATE TABLE sessions (
            token TEXT PRIMARY KEY,     -- becomes the clustered key
            uid   INTEGER NOT NULL
        ) WITHOUT ROWID;
        """
    )
    conn.executemany(
        "INSERT INTO sessions VALUES (?, ?)",
        [(f"tok{i:04d}", i) for i in range(200)],
    )
    conn.commit()
    plan = query_plan(conn, "SELECT uid FROM sessions WHERE token = ?", ("tok0100",))
    print(f"  WHERE token = ... -> {plan}")
    # Row data lives in the PK's leaves -> lookup uses the PRIMARY KEY directly.
    assert any("USING PRIMARY KEY" in p or "SEARCH" in p for p in plan)
    print("  -> rows are stored in PK order; no separate rowid heap")


def main() -> None:
    conn = build_users_db()
    demo_scan_vs_search(conn)
    print()
    demo_clustered_pk_lookup(conn)
    print()
    demo_range_query_uses_sorted_index(conn)
    print()
    demo_secondary_index_bookmark_lookup(conn)
    print()
    demo_without_rowid_clusters_your_key(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - No index => full table SCAN, O(n). A B+-tree index => O(log n) lookups by
#   descending a shallow, high-fan-out, always-balanced tree.
# - B+-tree beats a binary tree because I/O is per-PAGE: hundreds of keys per
#   page means height 3-4 indexes billions of rows. It beats a hash map because
#   sorted keys also serve ranges, ORDER BY, prefixes, and MIN/MAX.
# - CLUSTERED index = the table itself, stored in key order; exactly one per
#   table (SQLite rowid / your PK under WITHOUT ROWID; InnoDB's PK; Postgres heap
#   is NOT clustered — name that difference).
# - SECONDARY index leaves hold (key, rowid); reading non-indexed columns costs a
#   second "bookmark lookup" into the clustered table — the motivation for
#   covering indexes (Day 11).
# - Read plans with EXPLAIN QUERY PLAN and assert on substrings ('SEARCH',
#   'SCAN', 'USING INDEX') because exact wording varies by SQLite version.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Use The Index, Luke — "Anatomy of an Index: The B-Tree" — how branch vs
#   leaf nodes and the doubly-linked leaf list give O(log n) descent, drawn out
#   visually — https://use-the-index-luke.com/sql/anatomy/the-tree
# - Use The Index, Luke — "The Leaf Nodes" — an index entry is (key + row
#   pointer), and why order is maintained on two levels —
#   https://use-the-index-luke.com/sql/anatomy/the-leaf-nodes
# - UC Berkeley CS186 — B+ Trees notes — search / insert / node split & merge
#   worked step by step — https://cs186berkeley.net/notes/note4/
# - Comer, D., "The Ubiquitous B-Tree" (1979, ACM Computing Surveys) — the
#   classic survey if you want the theory — https://doi.org/10.1145/356770.356776
# =============================================================================
