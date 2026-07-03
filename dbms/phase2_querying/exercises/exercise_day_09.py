"""
Exercise — Day 9: Window Functions

Asked (in various forms) at: Meta, Amazon, Stripe, Uber.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
You have a `scores` table (player, game, points). Write a query that returns,
for each player, their SECOND-HIGHEST scoring game (player, game, points). If a
player has fewer than two games, they should not appear. This is the "Nth per
group" pattern: number rows within each player by points desc, then keep rn = 2.

Watch the tie-break: use ROW_NUMBER (not RANK) so each player yields at most one
"second" row even when points tie, and add a deterministic secondary sort so the
result is reproducible.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why can't you write `WHERE ROW_NUMBER() OVER (...) = 2` directly?
Q2. For "the Nth row per group", why ROW_NUMBER rather than RANK or DENSE_RANK?
Q3. What does PARTITION BY do, and how is it different from GROUP BY?
Q4. Write the frame for a per-row running total. What's the trap with the
    default frame?
Q5. LAG(points, 1, 0) OVER (ORDER BY game) — what does each argument mean?

--- ANSWERS ---
A1. Window functions are computed AFTER WHERE (in the SELECT phase), so the alias
    doesn't exist when WHERE runs. You must compute it in a subquery/CTE and
    filter in an outer query.
A2. RANK/DENSE_RANK let ties SHARE rank 2, so a player with two games tied at the
    top could produce two "rank 2" rows or none. ROW_NUMBER assigns distinct
    1..N, guaranteeing exactly one row per position (given a deterministic ORDER
    BY tie-break).
A3. PARTITION BY splits rows into independent groups for the window computation
    but KEEPS every row. GROUP BY collapses each group into a single output row.
A4. `SUM(x) OVER (ORDER BY d ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)`.
    Trap: omitting the frame defaults to RANGE, which sums all PEER rows (equal
    ORDER BY value) together instead of accumulating one row at a time.
A5. LAG(points, 1, 0): take `points` from 1 row before the current row in the
    window's ORDER BY (game); if there is no such row, return 0 instead of NULL.

=============================================================================
YOUR TASK — fill in the stub, then check against the reference.
=============================================================================
"""

import sqlite3


def build_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE scores (
            player TEXT NOT NULL,
            game   TEXT NOT NULL,
            points INTEGER NOT NULL
        );
        """
    )
    conn.executemany(
        "INSERT INTO scores (player, game, points) VALUES (?,?,?)",
        [
            ("Ada", "g1", 90),
            ("Ada", "g2", 70),
            ("Ada", "g3", 80),   # Ada 2nd-highest = g3 (80)
            ("Bo",  "g1", 50),
            ("Bo",  "g2", 60),   # Bo 2nd-highest = g1 (50)
            ("Cy",  "g1", 100),  # Cy has only one game -> excluded
        ],
    )
    conn.commit()
    return conn


def second_best_game(conn: sqlite3.Connection) -> list[tuple]:
    """Return (player, game, points) of each player's SECOND-highest game,
    ordered by player. Players with <2 games are excluded.

    TODO(you): replace the stub (which returns each player's TOP game via MAX,
    the wrong thing) with a ROW_NUMBER-in-a-subquery query that keeps rn = 2.
    """
    rows = conn.execute(
        """
        SELECT player, game, MAX(points) AS points   -- BUG: this is the 1st, not 2nd
        FROM scores
        GROUP BY player
        ORDER BY player
        """
    ).fetchall()
    return rows


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_second_best(conn: sqlite3.Connection) -> list[tuple]:
    rows = conn.execute(
        """
        SELECT player, game, points
        FROM (
            SELECT player, game, points,
                   ROW_NUMBER() OVER (
                       PARTITION BY player
                       ORDER BY points DESC, game   -- deterministic tie-break
                   ) AS rn
            FROM scores
        )
        WHERE rn = 2
        ORDER BY player
        """
    ).fetchall()
    return rows


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    conn = build_db()

    # Ada's 2nd = g3(80); Bo's 2nd = g1(50); Cy excluded (one game).
    ref = _ref_second_best(conn)
    assert ref == [("Ada", "g3", 80), ("Bo", "g1", 50)], ref
    assert all(player != "Cy" for player, _, _ in ref)

    # Sanity: RANK vs ROW_NUMBER tie behavior on a constructed tie.
    conn.execute("INSERT INTO scores VALUES ('Dee', 'a', 40)")
    conn.execute("INSERT INTO scores VALUES ('Dee', 'b', 40)")  # tie at top
    conn.commit()
    ranks = conn.execute(
        """
        SELECT game,
               ROW_NUMBER() OVER (PARTITION BY player ORDER BY points DESC, game) AS rn,
               RANK()       OVER (PARTITION BY player ORDER BY points DESC, game) AS rk,
               DENSE_RANK() OVER (PARTITION BY player ORDER BY points DESC, game) AS dr
        FROM scores WHERE player = 'Dee' ORDER BY game
        """
    ).fetchall()
    # ROW_NUMBER breaks the tie 1,2 (via game); with points-only ties RANK would
    # give 1,1. Here our secondary sort makes them distinct.
    assert [r[1] for r in ranks] == [1, 2]

    # Running total with ROWS frame is per-row.
    running = conn.execute(
        """
        SELECT game, SUM(points) OVER (
            PARTITION BY player ORDER BY game
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS rt
        FROM scores WHERE player = 'Ada' ORDER BY game
        """
    ).fetchall()
    # Ada games g1=90,g2=70,g3=80 -> 90,160,240
    assert [r[1] for r in running] == [90, 160, 240]

    if second_best_game(conn) == _ref_second_best(conn):
        print("Learner solution matches reference. Nice.")
    else:
        print("Learner solution returns the wrong row — use ROW_NUMBER and keep rn=2.")

    conn.close()


if __name__ == "__main__":
    tests()
    print("Reference tests passed.")
