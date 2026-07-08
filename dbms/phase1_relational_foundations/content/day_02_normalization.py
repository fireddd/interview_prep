"""
=============================================================================
Day 2 — Normalization (1NF → 2NF → 3NF → BCNF) & Anomalies
=============================================================================

Probed at: Amazon, Uber, Stripe, DE Shaw, and every schema-design discussion.

Normalization is the discipline of shaping tables so that ONE FACT lives in
exactly ONE PLACE. When a fact is duplicated across rows, the three anomalies
appear — and an interviewer will make you name them. This lesson runs REAL SQL
via `sqlite3`: we build a DENORMALIZED table, trigger a concrete UPDATE anomaly,
then show the normalized fix makes the anomaly impossible.

-----------------------------------------------------------------------------
FUNCTIONAL DEPENDENCIES — the whole theory in one arrow
-----------------------------------------------------------------------------
X -> Y ("X determines Y") means: any two rows agreeing on X must agree on Y.
Normalization is just: make every non-key column depend on THE KEY, THE WHOLE
KEY, and NOTHING BUT THE KEY (Bill Kent's mnemonic for 2NF/3NF).

    enrollments (BAD — one wide table)
    +---------+----------+------------+-------------+---------------+
    | stud_id | stud_name| course_id  | course_name | instructor    |
    +---------+----------+------------+-------------+---------------+
    | 1       | Alice    | CS101      | Databases   | Dr. Codd      |
    | 2       | Bob      | CS101      | Databases   | Dr. Codd      |  <-- Databases
    | 1       | Alice    | CS102      | Networks    | Dr. Cerf      |      repeated
    +---------+----------+------------+-------------+---------------+
      FDs:  stud_id -> stud_name        (name depends on only PART of a
            course_id -> course_name     composite key -> partial dependency)
            course_id -> instructor

-----------------------------------------------------------------------------
THE THREE ANOMALIES (name them out loud)
-----------------------------------------------------------------------------
- UPDATE anomaly: course CS101 is renamed. It appears on N rows; miss one and
  the DB now disagrees with itself (two "truths" for one fact).
- INSERT anomaly: you cannot record a new course that has no enrolled student
  yet — there is no row to hang it on without inventing NULLs.
- DELETE anomaly: the last student drops CS102 and the course's very existence
  (its name, its instructor) vanishes with the row.

-----------------------------------------------------------------------------
THE NORMAL FORMS — each removes one class of redundancy
-----------------------------------------------------------------------------
1NF: atomic columns, no repeating groups / arrays in a cell. One value per cell.
2NF: 1NF + no PARTIAL dependency (no non-key column depends on only PART of a
     composite key). Only relevant when the key is composite.
3NF: 2NF + no TRANSITIVE dependency (no non-key column depends on another
     non-key column). E.g. zip -> city is transitive if the key is order_id.
BCNF: stricter 3NF — for EVERY dependency X -> Y, X must be a superkey. It
     catches the rare case where a non-trivial FD's left side isn't a key even
     though 3NF is satisfied.

    De-normalized  --split by FD-->  students | courses | enrollments
                                     (fact stored once, joined on demand)

-----------------------------------------------------------------------------
WHEN TO DENORMALIZE (the senior answer)
-----------------------------------------------------------------------------
Normalize for WRITES/correctness; denormalize for READS/latency. A read-heavy
path that joins five tables per request may justify a materialized, duplicated
column — but only once you (a) have the metric, and (b) own the write path that
keeps the copy consistent (triggers, CDC, or a nightly rebuild). Denormalization
is a deliberate trade of write-complexity for read-speed, never a default.
=============================================================================
"""

import sqlite3


def build_denormalized_db() -> sqlite3.Connection:
    """One wide `enrollments` table — the anti-pattern we will break apart.

    course_name and instructor are duplicated on every enrollment row, so the
    fact "CS101 is called Databases" is stored many times. That redundancy is
    the seed of all three anomalies.
    """
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE enrollments (
            stud_id     INTEGER NOT NULL,
            stud_name   TEXT NOT NULL,
            course_id   TEXT NOT NULL,
            course_name TEXT NOT NULL,   -- depends on course_id only (partial)
            instructor  TEXT NOT NULL,   -- depends on course_id only (partial)
            PRIMARY KEY (stud_id, course_id)
        );
        """
    )
    conn.executemany(
        """INSERT INTO enrollments
           (stud_id, stud_name, course_id, course_name, instructor)
           VALUES (?, ?, ?, ?, ?)""",
        [
            (1, "Alice", "CS101", "Databases", "Dr. Codd"),
            (2, "Bob", "CS101", "Databases", "Dr. Codd"),
            (1, "Alice", "CS102", "Networks", "Dr. Cerf"),
        ],
    )
    conn.commit()
    return conn


def build_normalized_db() -> sqlite3.Connection:
    """3NF split: each fact lives once. students / courses / enrollments."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE students (
            stud_id   INTEGER PRIMARY KEY,
            stud_name TEXT NOT NULL
        );
        CREATE TABLE courses (
            course_id   TEXT PRIMARY KEY,
            course_name TEXT NOT NULL,
            instructor  TEXT NOT NULL
        );
        CREATE TABLE enrollments (
            stud_id   INTEGER NOT NULL,
            course_id TEXT NOT NULL,
            PRIMARY KEY (stud_id, course_id),
            FOREIGN KEY (stud_id)   REFERENCES students(stud_id),
            FOREIGN KEY (course_id) REFERENCES courses(course_id)
        );
        """
    )
    conn.executemany(
        "INSERT INTO students VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob")],
    )
    conn.executemany(
        "INSERT INTO courses VALUES (?, ?, ?)",
        [("CS101", "Databases", "Dr. Codd"), ("CS102", "Networks", "Dr. Cerf")],
    )
    conn.executemany(
        "INSERT INTO enrollments VALUES (?, ?)",
        [(1, "CS101"), (2, "CS101"), (1, "CS102")],
    )
    conn.commit()
    return conn


def distinct_course_names(conn: sqlite3.Connection, course_id: str) -> int:
    """How many DISTINCT names does one course_id have in `enrollments`?

    This is the testable heart of the update anomaly: in a consistent database a
    course_id maps to exactly one name (returns 1). If a partial update left the
    table disagreeing with itself, this returns > 1.
    """
    return conn.execute(
        "SELECT COUNT(DISTINCT course_name) FROM enrollments WHERE course_id = ?",
        (course_id,),
    ).fetchone()[0]


def demo_update_anomaly(conn: sqlite3.Connection) -> None:
    print("Demo 1: UPDATE anomaly on the denormalized table")
    print("  Renaming CS101 'Databases' -> 'Intro to Databases'...")
    # The realistic bug: an app updates by (stud_id, course_id) for one student
    # and forgets the others. The rename touches only Alice's row.
    conn.execute(
        """UPDATE enrollments SET course_name = 'Intro to Databases'
           WHERE stud_id = 1 AND course_id = 'CS101'"""
    )
    conn.commit()
    names = distinct_course_names(conn, "CS101")
    print(f"  distinct names now stored for CS101 = {names}")
    assert names == 2, "expected the table to disagree with itself"
    print("  -> The database now holds TWO truths for one course. Corruption.")


def demo_insert_anomaly(conn: sqlite3.Connection) -> None:
    print("Demo 2: INSERT anomaly — cannot add a course with no students")
    # There is nowhere to put CS103 without inventing a fake/NULL student.
    try:
        conn.execute(
            """INSERT INTO enrollments
               (stud_id, stud_name, course_id, course_name, instructor)
               VALUES (NULL, NULL, 'CS103', 'Compilers', 'Dr. Aho')"""
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        print(f"  cannot record CS103 (no student) -> IntegrityError: {e}")
        print("  -> A course fact requires a student row to exist. Anomaly.")


def demo_delete_anomaly(conn: sqlite3.Connection) -> None:
    print("Demo 3: DELETE anomaly — losing a course by dropping a student")
    conn.execute("DELETE FROM enrollments WHERE course_id = 'CS102'")
    conn.commit()
    exists = conn.execute(
        "SELECT COUNT(*) FROM enrollments WHERE course_id = 'CS102'"
    ).fetchone()[0]
    print(f"  rows mentioning CS102 after last drop = {exists}")
    print("  -> 'Networks' and 'Dr. Cerf' are gone. The course fact evaporated.")


def demo_normalized_fix(conn: sqlite3.Connection) -> None:
    print("Demo 4: the 3NF schema makes the update anomaly IMPOSSIBLE")
    # The course name lives in ONE row of `courses`. One update, one source.
    conn.execute(
        "UPDATE courses SET course_name = 'Intro to Databases' WHERE course_id = 'CS101'"
    )
    conn.commit()
    rows = conn.execute(
        "SELECT course_name FROM courses WHERE course_id = 'CS101'"
    ).fetchall()
    print(f"  course rows for CS101 = {len(rows)}, name = {rows[0][0]!r}")
    assert len(rows) == 1, "one fact, one row"
    # And a course can exist with zero enrollments (no INSERT anomaly):
    conn.execute("INSERT INTO courses VALUES ('CS103', 'Compilers', 'Dr. Aho')")
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0]
    print(f"  inserted CS103 with no students -> total courses = {n}")
    print("  -> One fact in one place: no partial update can ever disagree.")


def demo_join_reconstructs(conn: sqlite3.Connection) -> None:
    print("Demo 5: a JOIN reconstructs the original wide view on demand")
    rows = conn.execute(
        """
        SELECT s.stud_name, c.course_name, c.instructor
        FROM enrollments e
        JOIN students s ON s.stud_id = e.stud_id
        JOIN courses  c ON c.course_id = e.course_id
        ORDER BY s.stud_name, c.course_name
        """
    ).fetchall()
    for name, course, instr in rows:
        print(f"  {name:6} | {course:18} | {instr}")
    print("  -> Normalized storage, denormalized VIEW when the read needs it.")


def main() -> None:
    denorm = build_denormalized_db()
    demo_update_anomaly(denorm)
    print()
    demo_insert_anomaly(denorm)
    print()
    demo_delete_anomaly(denorm)
    denorm.close()
    print()

    norm = build_normalized_db()
    demo_normalized_fix(norm)
    print()
    demo_join_reconstructs(norm)
    norm.close()

    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A functional dependency X -> Y means rows agreeing on X must agree on Y;
#   normalization is just enforcing "one fact, one place" via those FDs.
# - Redundancy causes three anomalies you must name: UPDATE (partial edit leaves
#   the table disagreeing with itself), INSERT (can't record a fact without an
#   unrelated row), DELETE (removing a row destroys an unrelated fact).
# - The forms, each killing one redundancy: 1NF atomic cells; 2NF no partial
#   dependency on part of a composite key; 3NF no transitive non-key -> non-key;
#   BCNF every determinant is a superkey.
# - Mnemonic: every non-key column depends on THE KEY, THE WHOLE KEY, and
#   NOTHING BUT THE KEY. Split the wide table by its FDs; JOIN to rebuild views.
# - Denormalize deliberately, not by default: normalize for write correctness,
#   denormalize for read latency — and only when you own the code that keeps the
#   duplicated copy consistent (triggers/CDC/rebuild).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - William Kent, "A Simple Guide to Five Normal Forms in Relational Database
#   Theory" (1983) — 1NF-5NF each explained with one worked example —
#   http://www.mathe2.uni-bayreuth.de/axel/papers/kent:a_simple_guide_to_five_normal_forms_in_relational_database_theory.pdf
# - Berkeley CS186 — "DB Design" notes — functional dependencies and the BCNF
#   decomposition algorithm worked step by step —
#   https://cs186berkeley.net/notes/note13/
# =============================================================================
