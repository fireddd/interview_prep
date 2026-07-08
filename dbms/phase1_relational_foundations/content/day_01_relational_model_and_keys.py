"""
=============================================================================
Day 1 — The Relational Model & Keys
=============================================================================

Probed at: DE Shaw, Uber, Amazon, and essentially every backend SWE loop.

Before any SQL, an interviewer wants to know you can think in *relations*. This
lesson runs REAL SQL via Python's stdlib `sqlite3` — no server, no install — so
every claim below is executed, not just asserted in prose.

-----------------------------------------------------------------------------
THE RELATIONAL MODEL IN ONE PARAGRAPH
-----------------------------------------------------------------------------
A RELATION is a table: a set of TUPLES (rows) over named ATTRIBUTES (columns),
each column drawn from a DOMAIN (type). "Set" matters: there is no inherent row
order and, in the pure model, no duplicate rows. The model's power is that you
describe WHAT you want (declarative SQL) and the engine decides HOW to get it.

    authors                         books
    +----+------------------+       +----+---------------------+-----------+
    | id | name             |       | id | title               | author_id |
    +----+------------------+       +----+---------------------+-----------+
    | 1  | Ursula K. Le Guin|  <----| 10 | The Dispossessed    | 1         |
    | 2  | Ted Chiang       |   FK  | 11 | A Wizard of Earthsea| 1         |
    +----+------------------+       | 12 | Exhalation          | 2         |
       ^ PRIMARY KEY                +----+---------------------+-----------+
                                       ^ PK          author_id -> authors.id

-----------------------------------------------------------------------------
KEYS — the vocabulary you must have crisp
-----------------------------------------------------------------------------
- SUPERKEY: any set of columns that uniquely identifies a row.
- CANDIDATE KEY: a *minimal* superkey (remove any column and it stops being
  unique). A table can have several.
- PRIMARY KEY: the one candidate key you elect as the row's identity. It is
  UNIQUE and NOT NULL. (A natural key is real-world data, e.g. email; a
  surrogate key is a synthetic id, e.g. an autoincrement integer.)
- COMPOSITE KEY: a key made of >1 column (common on junction tables).
- FOREIGN KEY: a column whose values must exist as a key in another table. This
  is REFERENTIAL INTEGRITY — the database refuses to point at a row that isn't
  there, and can CASCADE changes.

-----------------------------------------------------------------------------
INTERVIEW-CRITICAL SQLite GOTCHA
-----------------------------------------------------------------------------
SQLite ships with foreign-key ENFORCEMENT OFF by default (for legacy reasons).
You must run `PRAGMA foreign_keys = ON` per connection. Postgres/MySQL enforce
FKs by default. Knowing this distinction is exactly the kind of detail that
signals you have actually used databases, not just read about them.
=============================================================================
"""

import sqlite3


def build_library_db() -> sqlite3.Connection:
    """Create an in-memory library DB with PK/FK constraints and sample rows.

    Returns an open connection. In-memory (`:memory:`) means no disk is touched
    and the DB vanishes when the connection closes — perfect for demos/tests.
    """
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")  # <-- required in SQLite!

    conn.executescript(
        """
        CREATE TABLE authors (
            id   INTEGER PRIMARY KEY,          -- surrogate primary key
            name TEXT NOT NULL,
            UNIQUE (name)                       -- 'name' is a candidate key too
        );

        CREATE TABLE books (
            id        INTEGER PRIMARY KEY,
            title     TEXT NOT NULL,
            author_id INTEGER NOT NULL,
            year      INTEGER CHECK (year > 0), -- domain constraint
            FOREIGN KEY (author_id) REFERENCES authors(id)
                ON DELETE CASCADE               -- delete author -> delete books
        );
        """
    )
    conn.executemany(
        "INSERT INTO authors (id, name) VALUES (?, ?)",
        [(1, "Ursula K. Le Guin"), (2, "Ted Chiang")],
    )
    conn.executemany(
        "INSERT INTO books (id, title, author_id, year) VALUES (?, ?, ?, ?)",
        [
            (10, "The Dispossessed", 1, 1974),
            (11, "A Wizard of Earthsea", 1, 1968),
            (12, "Exhalation", 2, 2019),
        ],
    )
    conn.commit()
    return conn


def books_by_author(conn: sqlite3.Connection, author_name: str) -> list[str]:
    """Return the titles written by `author_name`, using the FK join."""
    rows = conn.execute(
        """
        SELECT b.title
        FROM books b
        JOIN authors a ON a.id = b.author_id
        WHERE a.name = ?
        ORDER BY b.title
        """,
        (author_name,),
    ).fetchall()
    return [r[0] for r in rows]


def demo_keys_identify_rows(conn: sqlite3.Connection) -> None:
    print("Demo 1: the PRIMARY KEY makes a row addressable by identity")
    row = conn.execute("SELECT title FROM books WHERE id = 10").fetchone()
    print(f"  books.id=10 -> {row[0]!r}  (one row, guaranteed unique by the PK)")


def demo_primary_key_rejects_duplicates(conn: sqlite3.Connection) -> None:
    print("Demo 2: PRIMARY KEY / UNIQUE reject duplicates")
    try:
        conn.execute("INSERT INTO authors (id, name) VALUES (1, 'Someone Else')")
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        print(f"  duplicate id=1 rejected -> IntegrityError: {e}")


def demo_foreign_key_integrity(conn: sqlite3.Connection) -> None:
    print("Demo 3: FOREIGN KEY refuses to reference a non-existent author")
    try:
        conn.execute(
            "INSERT INTO books (id, title, author_id) VALUES (99, 'Orphan', 999)"
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        print(f"  author_id=999 rejected -> IntegrityError: {e}")


def demo_cascade_delete(conn: sqlite3.Connection) -> None:
    print("Demo 4: ON DELETE CASCADE removes dependent rows automatically")
    before = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    conn.execute("DELETE FROM authors WHERE id = 2")  # Ted Chiang
    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    print(f"  books before delete = {before}, after deleting author 2 = {after}")
    print("  -> 'Exhalation' was cascaded away with its author.")


def demo_join(conn: sqlite3.Connection) -> None:
    print("Demo 5: the FK is what lets a JOIN reconnect the two relations")
    titles = books_by_author(conn, "Ursula K. Le Guin")
    print(f"  Le Guin's titles: {titles}")


def main() -> None:
    conn = build_library_db()
    demo_keys_identify_rows(conn)
    print()
    demo_primary_key_rejects_duplicates(conn)
    print()
    demo_foreign_key_integrity(conn)
    print()
    demo_join(conn)
    print()
    demo_cascade_delete(conn)  # last: it mutates the data
    conn.close()

    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A relation is a SET of tuples over typed attributes; SQL is declarative —
#   you say what you want, the engine plans how.
# - Key vocabulary, in order of specificity: superkey ⊇ candidate key (minimal)
#   -> you elect one as the PRIMARY KEY (UNIQUE + NOT NULL, the row's identity).
# - A FOREIGN KEY enforces referential integrity: you cannot point at a row that
#   doesn't exist, and ON DELETE CASCADE/SET NULL/RESTRICT chooses what happens
#   when the referenced row goes away.
# - Surrogate (synthetic id) vs natural (real-world value) keys is a real design
#   choice: surrogates are stable and compact; natural keys avoid a join but can
#   change. Most schemas use a surrogate PK plus a UNIQUE natural candidate key.
# - SQLite gotcha to say out loud: FK enforcement is OFF unless you set
#   `PRAGMA foreign_keys = ON`; Postgres/MySQL enforce by default.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Codd, E. F., "A Relational Model of Data for Large Shared Data Banks"
#   (1970) — the founding paper: relations, tuples, keys, integrity —
#   https://www.seas.upenn.edu/~zives/03f/cis550/codd.pdf
# - CMU 15-445 — "Relational Model" lecture notes — relations and primary vs
#   foreign keys, and why the model is declarative —
#   https://15445.courses.cs.cmu.edu/spring2025/notes/01-relationalmodel.pdf
# =============================================================================
