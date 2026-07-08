"""
=============================================================================
Day 3 — ER Modeling & Translating to DDL
=============================================================================

Probed at: Amazon, Google, Uber, Stripe, Airbnb — the "design the schema" round.

An Entity-Relationship model is the whiteboard step BEFORE any CREATE TABLE. You
name the ENTITIES (nouns: Student, Course), their ATTRIBUTES (columns), and the
RELATIONSHIPS between them (verbs: enrolls-in), each carrying a CARDINALITY. Then
you translate — mechanically — into DDL. This lesson runs the translation for
real via `sqlite3`, building a classic students <-> courses M:N schema.

-----------------------------------------------------------------------------
THE THREE CARDINALITIES AND HOW EACH BECOMES DDL
-----------------------------------------------------------------------------
1:1  — one row here maps to at most one row there.
      DDL: a FK on either side with a UNIQUE constraint (or merge into one table).
      e.g. user <-> user_profile.

1:N  — one row here maps to many there; each "there" maps back to one.
      DDL: put the FK on the MANY side. No junction table.
      e.g. one instructor teaches many courses; courses.instructor_id -> ...

M:N  — many map to many. A relational table CANNOT express this directly, so
      you introduce a JUNCTION (associative) TABLE whose PRIMARY KEY is the pair
      of foreign keys. Relationship attributes (e.g. a grade, an enrolled_on
      date) live ON the junction row.

    students                 enrollments (junction)              courses
    +---------+              +----------+-----------+            +----------+
    | stud_id |----1:N------<| stud_id  | course_id |>----N:1----| course_id|
    | name    |              | grade    |           |            | title    |
    +---------+              +----------+-----------+            +----------+
                              PK = (stud_id, course_id)
      Two 1:N relationships THROUGH a junction table == one M:N.

-----------------------------------------------------------------------------
THE GOTCHA INTERVIEWERS PROBE
-----------------------------------------------------------------------------
Candidates try to model M:N with a comma-separated "course_ids" column, or with
arrays. That breaks 1NF, kills indexing, and makes "who is in CS101?" a full
scan of substrings. The correct, boring answer is the junction table with a
COMPOSITE PRIMARY KEY (stud_id, course_id) — which also, for free, prevents a
student from enrolling in the same course twice.

-----------------------------------------------------------------------------
SQLite note
-----------------------------------------------------------------------------
FK enforcement is off unless you `PRAGMA foreign_keys = ON` (see Day 1). We turn
it on so the junction table actually rejects orphan enrollments, matching how
Postgres/MySQL behave by default.
=============================================================================
"""

import sqlite3


def build_enrollment_db() -> sqlite3.Connection:
    """Translate the students <-> courses M:N ER model into DDL.

    - students / courses are the two entities (each a table with a surrogate PK).
    - enrollments is the JUNCTION table: PK is the composite (stud_id, course_id),
      and `grade` is a RELATIONSHIP ATTRIBUTE that belongs on the pairing itself.
    """
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE students (
            stud_id INTEGER PRIMARY KEY,
            name    TEXT NOT NULL
        );
        CREATE TABLE courses (
            course_id TEXT PRIMARY KEY,        -- natural key, e.g. 'CS101'
            title     TEXT NOT NULL
        );
        CREATE TABLE enrollments (             -- the M:N junction table
            stud_id     INTEGER NOT NULL,
            course_id   TEXT NOT NULL,
            grade       TEXT,                  -- relationship attribute, nullable
            enrolled_on TEXT NOT NULL,
            PRIMARY KEY (stud_id, course_id),  -- composite: no double-enroll
            FOREIGN KEY (stud_id)   REFERENCES students(stud_id)  ON DELETE CASCADE,
            FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
        );
        """
    )
    conn.executemany(
        "INSERT INTO students VALUES (?, ?)",
        [(1, "Alice"), (2, "Bob"), (3, "Carol")],
    )
    conn.executemany(
        "INSERT INTO courses VALUES (?, ?)",
        [("CS101", "Databases"), ("CS102", "Networks"), ("CS103", "Compilers")],
    )
    conn.executemany(
        "INSERT INTO enrollments VALUES (?, ?, ?, ?)",
        [
            (1, "CS101", "A", "2026-01-10"),
            (2, "CS101", "B", "2026-01-11"),
            (1, "CS102", None, "2026-01-12"),
            (3, "CS103", "A", "2026-01-13"),
        ],
    )
    conn.commit()
    return conn


def enrolled_students(conn: sqlite3.Connection, course: str) -> list[str]:
    """Return the names of students enrolled in `course`, alphabetically.

    Walks the M:N relationship: courses -> enrollments (junction) -> students.
    This is the query the CSV/array anti-pattern makes impossible to index.
    """
    rows = conn.execute(
        """
        SELECT s.name
        FROM enrollments e
        JOIN students s ON s.stud_id = e.stud_id
        WHERE e.course_id = ?
        ORDER BY s.name
        """,
        (course,),
    ).fetchall()
    return [r[0] for r in rows]


def demo_many_to_many_query(conn: sqlite3.Connection) -> None:
    print("Demo 1: traverse the M:N relationship via the junction table")
    for course in ("CS101", "CS102", "CS103"):
        students = enrolled_students(conn, course)
        print(f"  {course}: {students}")
    assert enrolled_students(conn, "CS101") == ["Alice", "Bob"]


def demo_reverse_direction(conn: sqlite3.Connection) -> None:
    print("Demo 2: the SAME junction answers the reverse question")
    rows = conn.execute(
        """
        SELECT c.title
        FROM enrollments e
        JOIN courses c ON c.course_id = e.course_id
        WHERE e.stud_id = 1
        ORDER BY c.title
        """
    ).fetchall()
    print(f"  Alice's courses: {[r[0] for r in rows]}")
    print("  -> One M:N table serves both 'who is in X' and 'what is Y taking'.")


def demo_composite_pk_blocks_duplicates(conn: sqlite3.Connection) -> None:
    print("Demo 3: the composite PK forbids enrolling twice in one course")
    try:
        conn.execute(
            "INSERT INTO enrollments VALUES (1, 'CS101', 'C', '2026-02-01')"
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        print(f"  duplicate (1, CS101) rejected -> IntegrityError: {e}")


def demo_fk_blocks_orphans(conn: sqlite3.Connection) -> None:
    print("Demo 4: FKs reject an enrollment in a non-existent course")
    try:
        conn.execute(
            "INSERT INTO enrollments VALUES (2, 'CS999', NULL, '2026-02-01')"
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        print(f"  course_id=CS999 rejected -> IntegrityError: {e}")


def demo_aggregate_over_relationship(conn: sqlite3.Connection) -> None:
    print("Demo 5: aggregate over the relationship — enrollment counts")
    rows = conn.execute(
        """
        SELECT c.course_id, COUNT(e.stud_id) AS n
        FROM courses c
        LEFT JOIN enrollments e ON e.course_id = c.course_id
        GROUP BY c.course_id
        ORDER BY c.course_id
        """
    ).fetchall()
    for cid, n in rows:
        print(f"  {cid}: {n} enrolled")
    print("  -> LEFT JOIN keeps CS103-with-1 and any zero-enrollment course.")


def main() -> None:
    conn = build_enrollment_db()
    demo_many_to_many_query(conn)
    print()
    demo_reverse_direction(conn)
    print()
    demo_composite_pk_blocks_duplicates(conn)
    print()
    demo_fk_blocks_orphans(conn)
    print()
    demo_aggregate_over_relationship(conn)
    conn.close()
    print("\nAll demos ran (real SQL via sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - ER modeling names entities (nouns -> tables), attributes (columns), and
#   relationships (verbs) with a cardinality; DDL translation is mechanical.
# - Cardinality -> DDL: 1:1 = FK + UNIQUE (or merge); 1:N = FK on the MANY side;
#   M:N = a JUNCTION table whose PK is the pair of FKs.
# - Relationship attributes (grade, enrolled_on, role) belong ON the junction
#   row, not on either entity — they describe the pairing, not the thing.
# - The composite PK (stud_id, course_id) both models the M:N and, for free,
#   forbids duplicate pairings; FKs forbid orphan rows.
# - Anti-pattern to reject out loud: a comma-separated "course_ids" column or an
#   array. It breaks 1NF, can't be indexed, and turns membership into a scan.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Peter Chen, "The Entity-Relationship Model — Toward a Unified View of Data"
#   (1976) — the paper that introduced ER diagrams and cardinalities —
#   https://comp.nus.edu.sg/~lingtw/papers/tods76.chen.pdf
# - Berkeley CS186 — "DB Design" notes — entities/relationships and the
#   mechanical translation of an ER diagram into relations —
#   https://cs186berkeley.net/notes/note13/
# =============================================================================
