"""
Exercise — Day 1: The Relational Model & Keys
Time limit: 30 minutes

Asked (in various forms) at: Amazon, Uber, DE Shaw.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
You are given a music schema: `artists` and `tracks` (each track belongs to one
artist). Using REAL SQL via `sqlite3`, write a helper that returns the set of
track titles for a given artist, ordered, using the foreign-key join. Then make
the schema enforce referential integrity (FKs ON) so an orphan track is refused.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is the difference between a candidate key and the primary key?
Q2. A table has columns (email, phone) both individually unique, plus a
    surrogate `id`. How many candidate keys does it have, and which should be
    the PK?
Q3. Why does SQLite let you insert a row that violates a foreign key by default,
    when Postgres would reject it?
Q4. What does `ON DELETE CASCADE` do, and when is `ON DELETE SET NULL` the
    better choice?
Q5. Is a composite primary key (a, b) the same as two separate UNIQUE
    constraints on a and on b? Why or why not?

--- ANSWERS ---
A1. A candidate key is any MINIMAL set of columns that uniquely identifies a
    row; a table can have several. The primary key is the ONE candidate key you
    elect as the row's official identity (UNIQUE + NOT NULL).
A2. Three candidate keys: {id}, {email}, {phone}. Elect the surrogate {id} as PK
    — it is stable and compact — and keep email/phone as UNIQUE constraints so
    they remain enforced candidate keys.
A3. SQLite ships with FK enforcement OFF for legacy compatibility; you must run
    `PRAGMA foreign_keys = ON` per connection. Postgres/MySQL enforce by default.
A4. CASCADE deletes the dependent (child) rows when the parent is deleted. SET
    NULL is better when the child should survive without a parent (e.g. keep an
    order but null out a deleted salesperson_id) rather than disappear.
A5. No. A composite PK (a, b) requires the PAIR to be unique — (1,2) and (1,3)
    are both allowed. Two separate UNIQUE constraints require a AND b each to be
    unique on their own, which is far stricter and usually wrong for junctions.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

import sqlite3


def build_music_db() -> sqlite3.Connection:
    """Create artists + tracks with a FK, FKs enforced, and sample rows.

    Requirements:
      - PRAGMA foreign_keys = ON
      - artists(id PK, name UNIQUE NOT NULL)
      - tracks(id PK, title NOT NULL, artist_id NOT NULL FK -> artists(id)
               ON DELETE CASCADE)
      - insert artists {1: 'Radiohead', 2: 'Aphex Twin'} and a few tracks.
    """
    raise NotImplementedError


def tracks_by_artist(conn: sqlite3.Connection, artist_name: str) -> list[str]:
    """Return the titles by `artist_name`, ordered by title, via the FK join."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_build_music_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE artists (
            id   INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE
        );
        CREATE TABLE tracks (
            id        INTEGER PRIMARY KEY,
            title     TEXT NOT NULL,
            artist_id INTEGER NOT NULL,
            FOREIGN KEY (artist_id) REFERENCES artists(id) ON DELETE CASCADE
        );
        """
    )
    conn.executemany(
        "INSERT INTO artists VALUES (?, ?)",
        [(1, "Radiohead"), (2, "Aphex Twin")],
    )
    conn.executemany(
        "INSERT INTO tracks VALUES (?, ?, ?)",
        [
            (10, "Idioteque", 1),
            (11, "Weird Fishes", 1),
            (12, "Xtal", 2),
        ],
    )
    conn.commit()
    return conn


def _ref_tracks_by_artist(conn: sqlite3.Connection, artist_name: str) -> list[str]:
    rows = conn.execute(
        """
        SELECT t.title
        FROM tracks t
        JOIN artists a ON a.id = t.artist_id
        WHERE a.name = ?
        ORDER BY t.title
        """,
        (artist_name,),
    ).fetchall()
    return [r[0] for r in rows]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = _ref_build_music_db()

    # the join helper returns ordered titles
    assert _ref_tracks_by_artist(conn, "Radiohead") == ["Idioteque", "Weird Fishes"]
    assert _ref_tracks_by_artist(conn, "Aphex Twin") == ["Xtal"]
    assert _ref_tracks_by_artist(conn, "Nobody") == []

    # UNIQUE rejects a duplicate artist name
    try:
        conn.execute("INSERT INTO artists VALUES (99, 'Radiohead')")
        conn.commit()
        raise AssertionError("duplicate name should have failed")
    except sqlite3.IntegrityError:
        conn.rollback()

    # FK rejects an orphan track (enforcement is ON)
    try:
        conn.execute("INSERT INTO tracks VALUES (13, 'Orphan', 999)")
        conn.commit()
        raise AssertionError("orphan track should have failed")
    except sqlite3.IntegrityError:
        conn.rollback()

    # CASCADE removes an artist's tracks
    conn.execute("DELETE FROM artists WHERE id = 2")
    conn.commit()
    assert _ref_tracks_by_artist(conn, "Aphex Twin") == []
    conn.close()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
