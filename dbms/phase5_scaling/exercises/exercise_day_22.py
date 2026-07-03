"""
Exercise — Day 22: App-tier data patterns (N+1 fix, cache-aside, outbox)

SQL exercise on real sqlite3 (:memory:). Fill in the stubs, then check against
the reference and run tests().

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Schema: posts(id, title) and comments(id, post_id, body).
  1. batched_comment_counts(conn) -> {post_id: count}
     Return comment counts for ALL posts in exactly TWO queries (not 1-per-post).
  2. CacheAside.get_name(user_id): read-through cache over users(id, name);
     count DB reads so a repeat read is a cache hit. update_name must INVALIDATE.
  3. deliver_once(conn, seen): read unpublished `outbox` rows, apply to a
     consumer that dedupes on an idempotency key (the payload), mark published,
     and return the number of NEW (non-duplicate) applies — at-least-once safe.

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1. What is the N+1 query problem and how do you fix it?
Q2. In cache-aside, what are the read path and the write path? What's the bug if
    you forget the write-path step?
Q3. Why is a connection pool necessary, and what happens if pools are too big?
Q4. What is the dual-write problem, and how does the outbox pattern solve it?
Q5. Why must outbox consumers be idempotent, and how do idempotency keys help?

--- ANSWERS ---
A1. Fetching N parents then firing one child query per parent = 1 + N round
    trips; latency explodes. Fix with a single JOIN or `WHERE id IN (...)` (or a
    GROUP BY) and stitch in memory — a constant number of queries.
A2. Read: check cache; on miss load from DB and populate; return. Write: update
    DB then INVALIDATE (or update) the cache entry. Forget the invalidation and
    you serve stale reads forever after an update.
A3. Opening connections is expensive and the DB caps total connections; a pool
    reuses a bounded set. Too-large pools × many app instances exhaust the DB's
    connection limit — a classic outage.
A4. "Update the DB AND publish an event" spans two systems with no shared
    transaction; a crash between them loses the event. The outbox writes the
    business row and an outbox row in ONE local transaction, and a relay
    publishes the outbox rows separately.
A5. Relay delivery is at-least-once (a crash after publish, before marking sent,
    re-delivers). An idempotency key lets the consumer detect and ignore a
    duplicate so applying the same event twice equals applying it once.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

import sqlite3
from typing import Optional


def build_blog(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE posts (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
        CREATE TABLE comments (id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL,
                               body TEXT NOT NULL);
        """
    )
    conn.executemany("INSERT INTO posts VALUES (?, ?)",
                     [(1, "A"), (2, "B"), (3, "C")])
    conn.executemany(
        "INSERT INTO comments VALUES (?, ?, ?)",
        [(1, 1, "x"), (2, 1, "y"), (3, 2, "z")],   # post1:2, post2:1, post3:0
    )
    conn.commit()


def batched_comment_counts(conn: sqlite3.Connection) -> dict[int, int]:
    # TODO(you): TWO queries total: all posts, then a GROUP BY over comments.
    #   Return {post_id: count}, including posts with zero comments (count 0).
    raise NotImplementedError


class CacheAside:
    def __init__(self, conn: sqlite3.Connection):
        # TODO(you): store conn, an empty cache dict, db_reads = 0
        raise NotImplementedError

    def get_name(self, user_id: int) -> Optional[str]:
        # TODO(you): cache hit -> return; miss -> count a db read, load, populate
        raise NotImplementedError

    def update_name(self, user_id: int, name: str) -> None:
        # TODO(you): UPDATE the row, commit, then INVALIDATE the cache entry
        raise NotImplementedError


def deliver_once(conn: sqlite3.Connection, seen: set[str]) -> int:
    # TODO(you): SELECT unpublished outbox rows; for each, if payload not in
    #   `seen` add it and count a new apply; mark the row published. Return the
    #   number of NEW applies (duplicates count 0).
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_batched_comment_counts(conn: sqlite3.Connection) -> dict[int, int]:
    posts = conn.execute("SELECT id FROM posts").fetchall()          # query 1
    counts = {pid: 0 for (pid,) in posts}
    grouped = conn.execute(                                          # query 2
        "SELECT post_id, COUNT(*) FROM comments GROUP BY post_id"
    ).fetchall()
    for pid, cnt in grouped:
        counts[pid] = cnt
    return counts


class _RefCacheAside:
    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self._cache: dict[int, str] = {}
        self.db_reads = 0

    def get_name(self, user_id: int) -> Optional[str]:
        if user_id in self._cache:
            return self._cache[user_id]
        self.db_reads += 1
        row = self._conn.execute(
            "SELECT name FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return None
        self._cache[user_id] = row[0]
        return row[0]

    def update_name(self, user_id: int, name: str) -> None:
        self._conn.execute("UPDATE users SET name = ? WHERE id = ?", (name, user_id))
        self._conn.commit()
        self._cache.pop(user_id, None)


def _ref_deliver_once(conn: sqlite3.Connection, seen: set[str]) -> int:
    rows = conn.execute(
        "SELECT id, payload FROM outbox WHERE published = 0 ORDER BY id"
    ).fetchall()
    new_applies = 0
    for outbox_id, payload in rows:
        if payload not in seen:
            seen.add(payload)
            new_applies += 1
        conn.execute("UPDATE outbox SET published = 1 WHERE id = ?", (outbox_id,))
    conn.commit()
    return new_applies


# =============================================================================
# TESTS
# =============================================================================

class _CountingConn:
    """Wraps a connection and counts execute() calls (sqlite3.Connection.execute
    is read-only, so we can't monkeypatch it — wrap instead)."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self.count = 0

    def execute(self, sql, params=()):
        self.count += 1
        return self._conn.execute(sql, params)


def tests() -> None:
    # --- batched counts in exactly 2 queries ---
    raw = sqlite3.connect(":memory:")
    build_blog(raw)
    counting = _CountingConn(raw)
    counts = _ref_batched_comment_counts(counting)
    assert counts == {1: 2, 2: 1, 3: 0}, counts
    assert counting.count == 2, counting.count  # constant, not 1-per-post
    raw.close()

    # --- cache-aside: repeat read is a hit; update invalidates ---
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO users VALUES (1, 'Ada')")
    conn.commit()
    cache = _RefCacheAside(conn)
    assert cache.get_name(1) == "Ada"
    assert cache.get_name(1) == "Ada"
    assert cache.db_reads == 1                   # 2nd read from cache
    cache.update_name(1, "Grace")
    assert cache.get_name(1) == "Grace"          # invalidated -> fresh
    assert cache.db_reads == 2
    conn.close()

    # --- outbox delivery is at-least-once + idempotent ---
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE outbox (id INTEGER PRIMARY KEY, payload TEXT NOT NULL,
                             published INTEGER NOT NULL DEFAULT 0);
        INSERT INTO outbox (payload) VALUES ('evt:1'), ('evt:2');
        """
    )
    conn.commit()
    seen: set[str] = set()
    assert _ref_deliver_once(conn, seen) == 2    # both applied once
    conn.execute("UPDATE outbox SET published = 0")  # simulate redelivery
    conn.commit()
    assert _ref_deliver_once(conn, seen) == 0    # duplicates deduped
    conn.close()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
