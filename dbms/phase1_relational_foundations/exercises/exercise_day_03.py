"""
Exercise — Day 3: ER Modeling & Translating to DDL
Time limit: 40 minutes

Asked (in various forms) at: Amazon, Google, Airbnb.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model a movie-streaming domain and translate it to DDL with REAL `sqlite3`:

  - Entities: `users` and `movies`.
  - Relationship: a user can WATCH many movies; a movie is watched by many users
    (M:N). The relationship carries an attribute: `rating` (nullable, 1-5).
  - Build the junction table `watches` with a composite PK and both FKs enforced.
  - Write `viewers_of(conn, title) -> list[str]` returning the usernames who
    watched a given movie, ordered.
  - Write `avg_rating(conn, title) -> float | None` averaging that movie's
    ratings (None if nobody rated it).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why can't a plain relational table express an M:N relationship directly?
Q2. Where does the `rating` attribute belong: on users, on movies, or on the
    junction table? Why?
Q3. What does the composite PK (user_id, movie_id) give you for free besides
    modeling the relationship?
Q4. A 1:N relationship (one director, many movies) — where does the foreign key
    go, and do you need a junction table?
Q5. What is wrong with storing a user's watched movies as a comma-separated
    `movie_ids` TEXT column?

--- ANSWERS ---
A1. A relational cell holds ONE value; M:N needs many-on-both-sides, so you
    decompose it into two 1:N relationships through a junction (associative)
    table whose rows are the (a, b) pairings.
A2. On the junction table `watches`. A rating describes the PAIRING of one user
    with one movie, not the user alone or the movie alone.
A3. It prevents duplicates — a user can't have two `watches` rows for the same
    movie — enforcing "watched at most once" without extra code.
A4. The FK goes on the MANY side: movies.director_id -> directors(id). No
    junction table is needed for 1:N.
A5. It breaks 1NF (non-atomic cell), can't be indexed or FK-checked, makes
    "who watched movie X" a substring scan, and corrupts easily. Use a junction.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

import sqlite3


def build_streaming_db() -> sqlite3.Connection:
    """users, movies, and the M:N junction `watches(user_id, movie_id, rating)`.

    Requirements:
      - PRAGMA foreign_keys = ON
      - watches PK = (user_id, movie_id); FKs to users and movies
      - rating column nullable with CHECK (rating BETWEEN 1 AND 5)
      - seed a few users, movies, and watch rows.
    """
    raise NotImplementedError


def viewers_of(conn: sqlite3.Connection, title: str) -> list[str]:
    """Usernames who watched the movie titled `title`, ordered by username."""
    raise NotImplementedError


def avg_rating(conn: sqlite3.Connection, title: str):
    """Average rating for `title`, or None if it has no ratings."""
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_build_streaming_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE users (
            user_id  INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE
        );
        CREATE TABLE movies (
            movie_id INTEGER PRIMARY KEY,
            title    TEXT NOT NULL UNIQUE
        );
        CREATE TABLE watches (
            user_id  INTEGER NOT NULL,
            movie_id INTEGER NOT NULL,
            rating   INTEGER CHECK (rating BETWEEN 1 AND 5),
            PRIMARY KEY (user_id, movie_id),
            FOREIGN KEY (user_id)  REFERENCES users(user_id)   ON DELETE CASCADE,
            FOREIGN KEY (movie_id) REFERENCES movies(movie_id) ON DELETE CASCADE
        );
        """
    )
    conn.executemany(
        "INSERT INTO users VALUES (?, ?)",
        [(1, "alice"), (2, "bob"), (3, "carol")],
    )
    conn.executemany(
        "INSERT INTO movies VALUES (?, ?)",
        [(10, "Inception"), (11, "Dune"), (12, "Arrival")],
    )
    conn.executemany(
        "INSERT INTO watches VALUES (?, ?, ?)",
        [
            (1, 10, 5),
            (2, 10, 3),
            (1, 11, 4),
            (3, 12, None),  # watched but not rated
        ],
    )
    conn.commit()
    return conn


def _ref_viewers_of(conn: sqlite3.Connection, title: str) -> list[str]:
    rows = conn.execute(
        """
        SELECT u.username
        FROM watches w
        JOIN users u  ON u.user_id  = w.user_id
        JOIN movies m ON m.movie_id = w.movie_id
        WHERE m.title = ?
        ORDER BY u.username
        """,
        (title,),
    ).fetchall()
    return [r[0] for r in rows]


def _ref_avg_rating(conn: sqlite3.Connection, title: str):
    row = conn.execute(
        """
        SELECT AVG(w.rating)
        FROM watches w
        JOIN movies m ON m.movie_id = w.movie_id
        WHERE m.title = ?
        """,
        (title,),
    ).fetchone()
    return row[0]  # AVG ignores NULLs; returns None if no non-null ratings


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = _ref_build_streaming_db()

    # M:N traversal both ways
    assert _ref_viewers_of(conn, "Inception") == ["alice", "bob"]
    assert _ref_viewers_of(conn, "Dune") == ["alice"]

    # average ignores the null rating; Inception = (5+3)/2 = 4.0
    assert _ref_avg_rating(conn, "Inception") == 4.0
    # Arrival watched but unrated -> None
    assert _ref_avg_rating(conn, "Arrival") is None

    # composite PK blocks a duplicate watch
    try:
        conn.execute("INSERT INTO watches VALUES (1, 10, 2)")
        conn.commit()
        raise AssertionError("duplicate watch should have failed")
    except sqlite3.IntegrityError:
        conn.rollback()

    # FK blocks a watch of a non-existent movie
    try:
        conn.execute("INSERT INTO watches VALUES (2, 999, 5)")
        conn.commit()
        raise AssertionError("orphan watch should have failed")
    except sqlite3.IntegrityError:
        conn.rollback()

    # CHECK blocks an out-of-range rating
    try:
        conn.execute("INSERT INTO watches VALUES (2, 11, 9)")
        conn.commit()
        raise AssertionError("rating=9 should have failed")
    except sqlite3.IntegrityError:
        conn.rollback()

    conn.close()


if __name__ == "__main__":
    tests()
    print("All tests passed.")
