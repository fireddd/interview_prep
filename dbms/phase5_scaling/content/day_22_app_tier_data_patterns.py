"""
=============================================================================
Day 22 — App-Tier Data Patterns (pooling, N+1, cache-aside, outbox/idempotency)
=============================================================================

Probed at: Stripe, Uber, Amazon, Airbnb — the "your service talks to a DB"
system-design and code-review rounds.

The database is only half the story; how the APPLICATION talks to it decides
your p99 latency and your data-integrity bugs. This lesson runs REAL SQL via
`sqlite3` where the effect is a real query (the N+1 problem, cache-aside, the
outbox), and uses a tiny in-process SIMULATION for the connection pool. Every
claim is executed and asserted.

-----------------------------------------------------------------------------
1. CONNECTION POOLING
-----------------------------------------------------------------------------
Opening a DB connection is expensive (TCP + TLS + auth + session setup). Under
load you cannot afford one-per-request, and databases cap total connections. A
POOL keeps a small set of live connections and hands them out / takes them back.
Sized right, a handful of pooled connections serve thousands of requests. Too
many app instances × too-large pools is the classic "why is Postgres out of
connections?" outage — the pool is a SEMAPHORE on a scarce resource.

-----------------------------------------------------------------------------
2. THE N+1 QUERY PROBLEM (the single most common ORM performance bug)
-----------------------------------------------------------------------------
Fetch a list of N parents, then loop and fire one query PER parent to get its
children: 1 + N round trips. Each round trip is latency; N+1 of them is a p99
disaster. FIX: fetch the children in ONE query with a JOIN or `WHERE id IN
(...)`, then stitch in memory. We COUNT real sqlite3 statements to prove the
drop from N+1 to 2.

-----------------------------------------------------------------------------
3. CACHE-ASIDE (lazy caching)
-----------------------------------------------------------------------------
On read: check the cache; on a HIT return it; on a MISS load from the DB, put it
in the cache, return it. On write: update the DB and INVALIDATE (or update) the
cache entry. It's "aside" because the app, not the cache, owns the DB. The
gotcha is invalidation: forget to invalidate on write and you serve stale reads.

-----------------------------------------------------------------------------
4. OUTBOX PATTERN + IDEMPOTENCY KEYS (reliable cross-service writes)
-----------------------------------------------------------------------------
You must "update the DB AND publish an event" atomically, but the DB and the
message broker are two systems — no shared transaction (the dual-write problem).
If you write the DB then crash before publishing, the event is lost. THE OUTBOX:
in the SAME local transaction, write the business row AND an `outbox` row. A
separate relay reads unpublished outbox rows and delivers them, marking them
sent. Delivery is AT-LEAST-ONCE (a crash after publish, before marking, re-sends),
so consumers must be IDEMPOTENT — dedupe on an IDEMPOTENCY KEY so applying the
same event twice has the same effect as once.
=============================================================================
"""

from __future__ import annotations

import sqlite3
from typing import Any, Callable, Optional


# --- Query-counting connection (to PROVE the N+1 -> 2 improvement) -----------

class CountingConnection:
    """Wraps a sqlite3 connection and counts execute() calls. Purely for the
    demo: it lets us assert 'this code issued exactly K statements'."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self.query_count = 0

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        self.query_count += 1
        return self._conn.execute(sql, params)

    def executemany(self, sql: str, seq) -> sqlite3.Cursor:
        self.query_count += 1
        return self._conn.executemany(sql, seq)

    def executescript(self, sql: str) -> sqlite3.Cursor:
        return self._conn.executescript(sql)

    def commit(self) -> None:
        self._conn.commit()


def build_blog_db() -> CountingConnection:
    """In-memory blog: posts and their comments (a classic 1:N)."""
    raw = sqlite3.connect(":memory:")
    conn = CountingConnection(raw)
    conn.executescript(
        """
        CREATE TABLE posts (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
        CREATE TABLE comments (
            id      INTEGER PRIMARY KEY,
            post_id INTEGER NOT NULL REFERENCES posts(id),
            body    TEXT NOT NULL
        );
        CREATE INDEX idx_comments_post ON comments(post_id);
        """
    )
    posts = [(i, f"Post {i}") for i in range(1, 6)]        # 5 posts
    comments = [(cid, pid, f"c{cid}")
                for pid in range(1, 6)
                for cid in range((pid - 1) * 3 + 1, (pid - 1) * 3 + 4)]  # 3 each
    raw.executemany("INSERT INTO posts VALUES (?, ?)", posts)
    raw.executemany("INSERT INTO comments VALUES (?, ?, ?)", comments)
    raw.commit()
    return conn


def load_posts_n_plus_1(conn: CountingConnection) -> dict[int, int]:
    """The ANTIPATTERN: 1 query for posts + 1 query PER post for its comments.

    Returns {post_id: comment_count}. Watch conn.query_count climb to N+1.
    """
    posts = conn.execute("SELECT id FROM posts ORDER BY id").fetchall()   # 1
    counts: dict[int, int] = {}
    for (pid,) in posts:
        rows = conn.execute(                                              # +N
            "SELECT COUNT(*) FROM comments WHERE post_id = ?", (pid,)
        ).fetchone()
        counts[pid] = rows[0]
    return counts


def load_posts_batched(conn: CountingConnection) -> dict[int, int]:
    """The FIX: 1 query for posts + 1 grouped query for ALL comments = 2 total.

    Same result as the N+1 version but a constant number of round trips.
    """
    posts = conn.execute("SELECT id FROM posts ORDER BY id").fetchall()   # 1
    counts = {pid: 0 for (pid,) in posts}
    grouped = conn.execute(                                              # +1
        "SELECT post_id, COUNT(*) FROM comments GROUP BY post_id"
    ).fetchall()
    for pid, cnt in grouped:
        counts[pid] = cnt
    return counts


# --- Connection pool (in-process SIMULATION of the acquire/release cycle) ----

class ConnectionPool:
    """A tiny fixed-size pool. Real pools (PgBouncer, HikariCP) add health
    checks, timeouts, and blocking; the essential idea — REUSE a bounded set of
    connections instead of opening one per request — is captured here."""

    def __init__(self, factory: Callable[[], sqlite3.Connection], size: int):
        self._factory = factory
        self._idle = [factory() for _ in range(size)]
        self._in_use: set[int] = set()
        self.connections_created = size        # count opens to prove reuse
        self._size = size

    def acquire(self) -> sqlite3.Connection:
        if not self._idle:
            raise RuntimeError("pool exhausted (would block/timeout in reality)")
        conn = self._idle.pop()
        self._in_use.add(id(conn))
        return conn

    def release(self, conn: sqlite3.Connection) -> None:
        self._in_use.discard(id(conn))
        self._idle.append(conn)

    def stats(self) -> tuple[int, int]:
        return len(self._idle), len(self._in_use)


# --- Cache-aside -------------------------------------------------------------

class CacheAside:
    """Read-through-on-miss cache in front of a sqlite table. Counts DB hits so
    we can prove the second read is served from cache."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self._cache: dict[int, str] = {}
        self.db_reads = 0

    def get_name(self, user_id: int) -> Optional[str]:
        if user_id in self._cache:                 # cache HIT
            return self._cache[user_id]
        self.db_reads += 1                          # cache MISS -> hit the DB
        row = self._conn.execute(
            "SELECT name FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return None
        self._cache[user_id] = row[0]               # populate the cache
        return row[0]

    def update_name(self, user_id: int, name: str) -> None:
        self._conn.execute(
            "UPDATE users SET name = ? WHERE id = ?", (name, user_id)
        )
        self._conn.commit()
        self._cache.pop(user_id, None)              # INVALIDATE (the crucial step)


# --- Outbox + idempotency (real sqlite3, atomic dual-write avoided) ----------

def build_orders_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE orders (id INTEGER PRIMARY KEY, status TEXT NOT NULL);
        CREATE TABLE outbox (
            id           INTEGER PRIMARY KEY,
            event_type   TEXT NOT NULL,
            payload      TEXT NOT NULL,
            published    INTEGER NOT NULL DEFAULT 0
        );
        -- consumer-side dedupe store keyed by idempotency key
        CREATE TABLE processed_events (idem_key TEXT PRIMARY KEY);
        """
    )
    return conn


def place_order_with_outbox(conn: sqlite3.Connection, order_id: int) -> None:
    """Write the order AND its event in ONE local transaction (the outbox).

    Either both rows commit or neither does — no window where the order exists
    but the event was lost. This sidesteps the dual-write problem.
    """
    with conn:                                      # atomic: BEGIN/COMMIT/ROLLBACK
        conn.execute("INSERT INTO orders VALUES (?, 'PLACED')", (order_id,))
        conn.execute(
            "INSERT INTO outbox (event_type, payload) VALUES ('order_placed', ?)",
            (f"order:{order_id}",),
        )


def relay_publish_idempotent(conn: sqlite3.Connection,
                             consumer_seen: set[str]) -> int:
    """Deliver unpublished outbox rows to a (simulated) consumer that dedupes on
    an idempotency key. AT-LEAST-ONCE: we mark published only AFTER the consumer
    accepts, so a crash in between re-delivers — and the idempotency key makes
    that reprocessing a no-op. Returns the count of NEW (non-duplicate) applies.
    """
    rows = conn.execute(
        "SELECT id, payload FROM outbox WHERE published = 0 ORDER BY id"
    ).fetchall()
    new_applies = 0
    for outbox_id, payload in rows:
        idem_key = payload                          # payload doubles as idem key
        if idem_key not in consumer_seen:           # first time -> apply effect
            consumer_seen.add(idem_key)
            new_applies += 1
        # duplicate delivery -> consumer ignores it (idempotent)
        conn.execute("UPDATE outbox SET published = 1 WHERE id = ?", (outbox_id,))
    conn.commit()
    return new_applies


# --- Demos ------------------------------------------------------------------

def demo_n_plus_1() -> None:
    print("Demo 1: the N+1 query problem, then the batched fix (real sqlite3)")
    conn = build_blog_db()

    conn.query_count = 0
    counts_bad = load_posts_n_plus_1(conn)
    bad = conn.query_count
    print(f"  N+1 version: {bad} queries for 5 posts (1 + 5)")
    assert bad == 6                                 # 1 + N, N=5

    conn.query_count = 0
    counts_good = load_posts_batched(conn)
    good = conn.query_count
    print(f"  batched version: {good} queries (1 posts + 1 grouped comments)")
    assert good == 2
    assert counts_bad == counts_good                # identical result, fewer trips
    assert counts_good == {1: 3, 2: 3, 3: 3, 4: 3, 5: 3}


def demo_connection_pool() -> None:
    print("Demo 2: a connection pool REUSES a bounded set of connections")
    pool = ConnectionPool(lambda: sqlite3.connect(":memory:"), size=2)
    served = 0
    for _ in range(100):                            # 100 'requests'
        conn = pool.acquire()
        conn.execute("SELECT 1").fetchone()
        pool.release(conn)
        served += 1
    idle, in_use = pool.stats()
    print(f"  served {served} requests using only {pool.connections_created} "
          f"connections (idle={idle}, in_use={in_use})")
    assert pool.connections_created == 2            # never opened more than the pool
    assert (idle, in_use) == (2, 0)                 # all returned after use


def demo_cache_aside() -> None:
    print("Demo 3: cache-aside serves repeat reads without touching the DB")
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO users VALUES (1, 'Ada')")
    conn.commit()
    cache = CacheAside(conn)

    assert cache.get_name(1) == "Ada"               # MISS -> DB read #1
    assert cache.get_name(1) == "Ada"               # HIT  -> no DB read
    assert cache.db_reads == 1
    print(f"  two reads of user 1 -> {cache.db_reads} DB hit (2nd from cache)")

    cache.update_name(1, "Ada Lovelace")            # write invalidates the entry
    assert cache.get_name(1) == "Ada Lovelace"      # MISS -> DB read #2 (fresh)
    assert cache.db_reads == 2
    print(f"  after update+invalidate, next read is fresh (DB hits now {cache.db_reads})")


def demo_outbox_idempotency() -> None:
    print("Demo 4: outbox + idempotency for a reliable cross-service write")
    conn = build_orders_db()
    place_order_with_outbox(conn, 1)

    # Order and its event committed together, atomically.
    assert conn.execute("SELECT status FROM orders WHERE id=1").fetchone()[0] == "PLACED"
    unpublished = conn.execute("SELECT COUNT(*) FROM outbox WHERE published=0").fetchone()[0]
    assert unpublished == 1
    print("  order row + outbox event committed in ONE transaction")

    consumer_seen: set[str] = set()
    applied_first = relay_publish_idempotent(conn, consumer_seen)
    assert applied_first == 1                        # consumer applied it once
    print(f"  relay delivered 1 event; consumer applied {applied_first} effect")

    # Simulate an at-least-once REDELIVERY of the same event (crash-and-retry):
    conn.execute("UPDATE outbox SET published = 0")  # relay never marked it (crash)
    applied_again = relay_publish_idempotent(conn, consumer_seen)
    print(f"  redelivery of the same event -> consumer applied {applied_again} NEW "
          f"effects (idempotency key deduped it)")
    assert applied_again == 0                         # duplicate had no effect


def main() -> None:
    demo_n_plus_1()
    print()
    demo_connection_pool()
    print()
    demo_cache_aside()
    print()
    demo_outbox_idempotency()
    print("\nAll app-tier pattern demos passed (real sqlite3 + SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Connection pooling reuses a BOUNDED set of expensive connections; it's a
#   semaphore on a scarce DB resource. Oversized pools × many app instances is
#   the classic "database out of connections" outage.
# - The N+1 problem (1 parent query + 1 child query per parent) is the #1 ORM
#   performance bug. Fix with a single JOIN or `WHERE id IN (...)` + in-memory
#   stitch — the demo proves 6 queries collapse to 2 for the same result.
# - Cache-aside: read checks cache then DB-on-miss (and populates); WRITE must
#   invalidate the entry or you serve stale data. Invalidation is the hard part.
# - The dual-write problem (update DB + publish event = two systems) is solved
#   by the OUTBOX: write the business row and an outbox row in ONE transaction,
#   then a relay publishes. Delivery is at-least-once, so consumers must be
#   IDEMPOTENT — dedupe on an idempotency key so replays are no-ops.
# - These are application concerns, not engine features: the same patterns apply
#   whether the store behind them is Postgres, MySQL, or (mostly) DynamoDB.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - microservices.io — "Transactional outbox" — write the business row and an
#   outbox row in ONE local txn, then a relay publishes (solves dual-write) —
#   https://microservices.io/patterns/data/transactional-outbox.html
# - microservices.io — "Idempotent Consumer" — dedupe at-least-once delivery
#   by recording processed message IDs so replays are no-ops —
#   https://microservices.io/patterns/communication-style/idempotent-consumer.html
# - Azure Architecture Center — "Cache-Aside pattern" — load-on-miss and the
#   invalidate-AFTER-DB-write ordering that avoids caching stale data —
#   https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside
# =============================================================================
