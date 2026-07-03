"""
Exercise — Day 11: Composite Indexes & the Leftmost-Prefix Rule

Asked (in various forms) at: Amazon, Stripe, Meta.

-----------------------------------------------------------------------------
QUIZ (answer before you code)
-----------------------------------------------------------------------------
Q1. You have INDEX (a, b, c). List which of these can SEEK the index:
    (i) WHERE a=?  (ii) WHERE b=?  (iii) WHERE a=? AND c=?  (iv) WHERE a=? AND b=? AND c=?
Q2. Why does `WHERE b=?` (skipping a) fall back to a full scan even though b is
    in the index?
Q3. On INDEX (a, b): why does `a > ? AND b = ?` use only `a` for the seek, while
    `a = ? AND b > ?` uses both?
Q4. What makes an index "covering", and why is a covering index faster?
Q5. When can a PARTIAL index `... WHERE status='active'` be used by a query?

--- ANSWERS ---
A1. (i) yes — prefix {a}. (ii) no — skips the leading column. (iii) partial:
    seeks on a, filters c as a residual (c is not a contiguous seek key without
    b). (iv) yes — the full key.
A2. The index is sorted by a FIRST; rows for a given b are scattered across every
    a-block, so there's no contiguous range to seek. No usable left prefix.
A3. A range on the leading column means the trailing column is NOT globally
    sorted across that range (it only sorts within one fixed a). So after a range
    on a, b can't be a seek key. With a fixed by equality, b IS sorted within
    that block, so the range on b seeks fine. Equality-first, range-last.
A4. It contains every column the query reads (SELECT + WHERE + ORDER BY), so the
    engine answers from the index alone and skips the bookmark lookup into the
    table. Fewer page reads => faster.
A5. Only when the query's WHERE implies the index's predicate (e.g. the query
    also filters status='active'); otherwise the planner can't prove the index
    contains the needed rows.

=============================================================================
HANDS-ON TASK
=============================================================================
A table `logins(tenant_id, user_id, ts, ip)` has a composite index
(tenant_id, user_id, ts). Implement a pure classifier:

    can_use_prefix(index_cols, equality_cols) -> bool
        Given the ordered index columns and the SET of columns pinned by
        equality in a WHERE clause, return True iff those equality columns form a
        NON-EMPTY LEFTMOST PREFIX of the index (i.e. the index can seek).
        Example: index ['tenant_id','user_id','ts'],
          {'tenant_id'} -> True; {'tenant_id','user_id'} -> True;
          {'user_id'} -> False; {'tenant_id','ts'} -> True (prefix {tenant_id}
          is non-empty, so the index seeks on tenant_id).

    verify_against_sqlite(conn) -> bool
        Cross-check your classifier against a real EXPLAIN QUERY PLAN for at
        least the {'user_id'} (miss) and {'tenant_id'} (hit) cases. Return True
        if the classifier agrees with SQLite.

Fill in the stubs; tests() must pass.
=============================================================================
"""

import sqlite3


def build_logins_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE logins (
            tenant_id INTEGER NOT NULL,
            user_id   INTEGER NOT NULL,
            ts        INTEGER NOT NULL,
            ip        TEXT NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO logins (tenant_id, user_id, ts, ip) VALUES (?, ?, ?, ?)",
        [(i % 8, i % 300, 1_700_000_000 + i, f"10.0.0.{i % 256}") for i in range(5000)],
    )
    conn.execute("CREATE INDEX idx_logins ON logins(tenant_id, user_id, ts)")
    conn.commit()
    return conn


# --- YOUR IMPLEMENTATION (fill in the stubs) --------------------------------

def can_use_prefix(index_cols: list[str], equality_cols: set[str]) -> bool:
    """True iff equality_cols cover a non-empty leftmost prefix of index_cols."""
    raise NotImplementedError


def verify_against_sqlite(conn: sqlite3.Connection) -> bool:
    """Cross-check the classifier against real EXPLAIN QUERY PLAN output."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_can_use_prefix(index_cols: list[str], equality_cols: set[str]) -> bool:
    # The index can seek iff its FIRST column is pinned by equality. (Whether
    # deeper columns also seek depends on contiguity, but any non-empty left
    # prefix — at minimum the leading column — enables a seek.)
    if not index_cols:
        return False
    return index_cols[0] in equality_cols


def _plan_seeks(conn: sqlite3.Connection, where: str, params: tuple) -> bool:
    rows = conn.execute(
        f"EXPLAIN QUERY PLAN SELECT ip FROM logins WHERE {where}", params
    ).fetchall()
    plan = " ".join(r[3] for r in rows)
    return "SEARCH" in plan and "idx_logins" in plan


def _ref_verify_against_sqlite(conn: sqlite3.Connection) -> bool:
    cols = ["tenant_id", "user_id", "ts"]
    cases = [
        ("tenant_id = ?", (3,), {"tenant_id"}),
        ("user_id = ?", (10,), {"user_id"}),
        ("tenant_id = ? AND user_id = ?", (3, 10), {"tenant_id", "user_id"}),
        ("tenant_id = ? AND ts = ?", (3, 1_700_000_030), {"tenant_id", "ts"}),
    ]
    for where, params, eq in cases:
        predicted = _ref_can_use_prefix(cols, eq)
        actual = _plan_seeks(conn, where, params)
        if predicted != actual:
            return False
    return True


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    cols = ["tenant_id", "user_id", "ts"]
    # Pure classifier behavior.
    assert _ref_can_use_prefix(cols, {"tenant_id"}) is True
    assert _ref_can_use_prefix(cols, {"tenant_id", "user_id"}) is True
    assert _ref_can_use_prefix(cols, {"tenant_id", "ts"}) is True
    assert _ref_can_use_prefix(cols, {"user_id"}) is False
    assert _ref_can_use_prefix(cols, {"ts"}) is False
    assert _ref_can_use_prefix(cols, set()) is False
    assert _ref_can_use_prefix([], {"x"}) is False

    # Cross-checked against real SQLite plans.
    conn = build_logins_db()
    assert _ref_verify_against_sqlite(conn) is True
    conn.close()

    # Exercise learner stubs if implemented.
    try:
        c2 = build_logins_db()
        assert can_use_prefix(cols, {"tenant_id"}) is True
        assert can_use_prefix(cols, {"user_id"}) is False
        assert verify_against_sqlite(c2) is True
        c2.close()
        print("Learner implementation matches the reference.")
    except NotImplementedError:
        print("(stubs not implemented yet — reference solution verified)")


if __name__ == "__main__":
    tests()
    print("All tests passed.")
