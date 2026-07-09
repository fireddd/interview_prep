"""
=============================================================================
CAPSTONE — Normalize & Model a University (wide table -> 3NF -> BCNF)
=============================================================================

Probed at: Amazon, Uber, Stripe, DE Shaw — the "design and defend a schema"
round that ties Phase 1 together (Day 1 relational model & keys, Day 2
normalization & anomalies, Day 3 ER modeling & cardinality, Day 4 DDL/DML +
constraints).

This capstone is REAL SQL on `sqlite3` (in-memory), stdlib only. We take one
domain — university course enrollment — from a single UNNORMALIZED wide table
all the way to 3NF, then push one relation to BCNF. Everything is executed and
asserted, so each claim is proven, not merely stated.

You will:
  (1) build the wide table and REPRODUCE all three anomalies (insert / update /
      delete) with real SQL, then show the normalized schema makes each one
      impossible or unnecessary;
  (2) translate an ER model to DDL — a 1:N relationship via a foreign key on the
      many side, and an M:N relationship via a junction table with a COMPOSITE
      primary key;
  (3) enforce integrity with PRAGMA foreign_keys=ON, UNIQUE, NOT NULL, CHECK,
      and PROVE each constraint rejects bad data (sqlite3.IntegrityError);
  (4) exhibit a functional dependency that satisfies 3NF but VIOLATES BCNF, do
      the decomposition that fixes it, and verify the join is LOSSLESS.

-----------------------------------------------------------------------------
THE UNNORMALIZED WIDE TABLE (one fact repeated on many rows)
-----------------------------------------------------------------------------
  enrollments_wide(
      student_id, student_name, student_email,     -- student_id -> name,email
      course_id,  course_name,  course_dept,       -- course_id  -> name,dept,instr
      instructor_id, instructor_name, instr_office,-- instructor_id -> name,office
      grade )                                       -- (student_id,course_id)->grade

Functional dependencies (the whole disease in four arrows):
      student_id            -> student_name, student_email
      course_id             -> course_name, course_dept, instructor_id
      instructor_id         -> instructor_name, instr_office     (transitive!)
      (student_id,course_id)-> grade                              (the real key)

Because course/instructor facts are duplicated across every enrolled student,
the three anomalies appear. Normalization = put each fact in exactly one place.

-----------------------------------------------------------------------------
THE 3NF SCHEMA (each FD gets its own table; ER -> DDL)
-----------------------------------------------------------------------------
  students(id PK, name, email UNIQUE)
  instructors(id PK, name, office)
  courses(id PK, name, dept, instructor_id FK->instructors)   -- 1:N (FK on many)
  enrollments(student_id FK, course_id FK, grade,
              PK(student_id, course_id))                       -- M:N junction

One instructor teaches many courses (1:N -> FK on the courses side). Students and
courses are many-to-many (M:N -> junction table whose PK is the pair of FKs,
which also blocks a student enrolling in the same course twice, for free).

-----------------------------------------------------------------------------
THE BCNF STEP (3NF is not always enough)
-----------------------------------------------------------------------------
Advising rule: each advisor advises exactly ONE subject, and each student has one
advisor per subject.
      advising(student_id, subject, advisor)
      FDs:  advisor -> subject                 (advisor is NOT a superkey!)
            (student_id, subject) -> advisor
Candidate keys are {student_id, subject} and {student_id, advisor}, so `subject`
is a prime attribute — which means the table is already in 3NF. But `advisor ->
subject` has a non-superkey determinant, so it VIOLATES BCNF. Decompose into
  R1(advisor, subject)   and   R2(student_id, advisor)
The join on `advisor` is lossless because `advisor` is a key of R1 (advisor ->
subject). We rebuild the original by joining and assert equality.

SQLite note: FK enforcement is OFF by default (legacy) — we `PRAGMA
foreign_keys = ON` per connection so FKs behave like Postgres/MySQL.
=============================================================================
"""

from __future__ import annotations

import sqlite3


# --- The unnormalized wide table --------------------------------------------

def build_wide() -> sqlite3.Connection:
    """One wide table with course/instructor facts duplicated per enrolled row."""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE enrollments_wide (
            student_id      INTEGER,
            student_name    TEXT,
            student_email   TEXT,
            course_id       TEXT,
            course_name     TEXT,
            course_dept     TEXT,
            instructor_id   INTEGER,
            instructor_name TEXT,
            instr_office    TEXT,
            grade           TEXT
        )
        """
    )
    conn.executemany(
        "INSERT INTO enrollments_wide VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            # CS101 "Databases" (Dr. Codd) appears on TWO rows -> duplication.
            (1, "Alice", "alice@u.edu", "CS101", "Databases", "CS",
             10, "Dr. Codd", "Turing-201", "A"),
            (2, "Bob", "bob@u.edu", "CS101", "Databases", "CS",
             10, "Dr. Codd", "Turing-201", "B"),
            (1, "Alice", "alice@u.edu", "CS102", "Networks", "CS",
             11, "Dr. Cerf", "Turing-305", "A"),
        ],
    )
    conn.commit()
    return conn


# --- The normalized 3NF schema (ER -> DDL) ----------------------------------

def build_normalized() -> sqlite3.Connection:
    """3NF schema with keys, FKs, UNIQUE/NOT NULL/CHECK constraints, seeded."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")          # SQLite: OFF by default!
    conn.executescript(
        """
        CREATE TABLE students (
            id    INTEGER PRIMARY KEY,
            name  TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE                 -- a second candidate key
        );
        CREATE TABLE instructors (
            id     INTEGER PRIMARY KEY,
            name   TEXT NOT NULL,
            office TEXT NOT NULL
        );
        CREATE TABLE courses (
            id            TEXT PRIMARY KEY,            -- natural key e.g. 'CS101'
            name          TEXT NOT NULL,
            dept          TEXT NOT NULL,
            instructor_id INTEGER NOT NULL REFERENCES instructors(id)  -- 1:N FK
        );
        CREATE TABLE enrollments (
            student_id INTEGER NOT NULL REFERENCES students(id),
            course_id  TEXT    NOT NULL REFERENCES courses(id),
            grade      TEXT CHECK (grade IN ('A','B','C','D','F')),
            PRIMARY KEY (student_id, course_id)        -- composite PK on junction
        );
        """
    )
    conn.executemany("INSERT INTO students VALUES (?,?,?)",
                     [(1, "Alice", "alice@u.edu"), (2, "Bob", "bob@u.edu")])
    conn.executemany("INSERT INTO instructors VALUES (?,?,?)",
                     [(10, "Dr. Codd", "Turing-201"), (11, "Dr. Cerf", "Turing-305")])
    conn.executemany("INSERT INTO courses VALUES (?,?,?,?)",
                     [("CS101", "Databases", "CS", 10),
                      ("CS102", "Networks", "CS", 11)])
    conn.executemany("INSERT INTO enrollments VALUES (?,?,?)",
                     [(1, "CS101", "A"), (2, "CS101", "B"), (1, "CS102", "A")])
    conn.commit()
    return conn


# --- BCNF decomposition helpers ---------------------------------------------

def build_advising() -> sqlite3.Connection:
    """A relation that is in 3NF but violates BCNF (advisor -> subject)."""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE advising (student_id INTEGER, subject TEXT, advisor TEXT)"
    )
    conn.executemany(
        "INSERT INTO advising VALUES (?,?,?)",
        [
            (1, "DB", "Codd"),     # Codd advises DB
            (2, "DB", "Codd"),     # Codd advises DB (subject duplicated w/ advisor)
            (1, "Net", "Cerf"),    # Cerf advises Net
            (3, "Net", "Cerf"),
        ],
    )
    conn.commit()
    return conn


def lossless_rebuild(conn: sqlite3.Connection) -> list[tuple]:
    """Decompose advising into R1(advisor,subject) + R2(student_id,advisor), then
    join back on `advisor`. Returns the reconstructed rows sorted for comparison.
    """
    return conn.execute(
        """
        WITH r1 AS (SELECT DISTINCT advisor, subject FROM advising),  -- advisor key
             r2 AS (SELECT DISTINCT student_id, advisor FROM advising)
        SELECT r2.student_id, r1.subject, r2.advisor
        FROM r2 JOIN r1 ON r1.advisor = r2.advisor
        ORDER BY r2.student_id, r1.subject, r2.advisor
        """
    ).fetchall()


# --- Demos ------------------------------------------------------------------

def demo_anomalies_in_wide() -> None:
    print("Demo 1: the wide table permits all three anomalies")

    # UPDATE anomaly: rename CS101; miss one of its N rows and the DB disagrees
    # with itself. We deliberately update only WHERE student_id=1 to model a
    # partial update, then observe two 'truths' for one fact.
    conn = build_wide()
    conn.execute(
        "UPDATE enrollments_wide SET course_name='Database Systems' "
        "WHERE course_id='CS101' AND student_id=1"
    )
    names = [r[0] for r in conn.execute(
        "SELECT DISTINCT course_name FROM enrollments_wide WHERE course_id='CS101'"
    ).fetchall()]
    print(f"  UPDATE anomaly: CS101 now has {len(names)} names {names} (inconsistent)")
    assert set(names) == {"Database Systems", "Databases"}   # two truths, one fact
    conn.close()

    # DELETE anomaly: Alice drops CS102 (the only enrollment). The COURSE and its
    # instructor vanish because they only ever lived on enrollment rows.
    conn = build_wide()
    conn.execute("DELETE FROM enrollments_wide WHERE student_id=1 AND course_id='CS102'")
    cs102 = conn.execute(
        "SELECT COUNT(*) FROM enrollments_wide WHERE course_id='CS102'"
    ).fetchone()[0]
    print(f"  DELETE anomaly: dropped last enrollee -> CS102 rows left = {cs102} "
          "(course & instructor Cerf lost)")
    assert cs102 == 0
    conn.close()

    # INSERT anomaly: you cannot record a brand-new course with NO students yet
    # without inventing NULLs for the student half of the row.
    conn = build_wide()
    student_cols_null = conn.execute(
        "SELECT student_id IS NULL AND student_name IS NULL "
        "FROM (SELECT NULL AS student_id, NULL AS student_name, 'CS999' AS course_id)"
    ).fetchone()[0]
    print("  INSERT anomaly: to add empty course CS999 you must NULL the student "
          f"columns (forced NULLs = {bool(student_cols_null)})")
    assert student_cols_null == 1
    conn.close()


def demo_normalized_kills_anomalies() -> None:
    print("Demo 2: the 3NF schema makes each anomaly impossible or unnecessary")

    # UPDATE: rename CS101 in ONE place -> no way to be inconsistent.
    conn = build_normalized()
    conn.execute("UPDATE courses SET name='Database Systems' WHERE id='CS101'")
    names = [r[0] for r in conn.execute(
        "SELECT name FROM courses WHERE id='CS101'").fetchall()]
    assert names == ["Database Systems"]                # exactly one row, one truth
    print("  UPDATE: one row updated, single source of truth ->", names[0])

    # DELETE: drop Alice's CS102 enrollment; the course survives on its own row.
    conn.execute("DELETE FROM enrollments WHERE student_id=1 AND course_id='CS102'")
    survives = conn.execute(
        "SELECT name FROM courses WHERE id='CS102'").fetchone()[0]
    assert survives == "Networks"
    print("  DELETE: enrollment gone, course still exists ->", survives)

    # INSERT: add an empty course (no students) with NO NULLs and no fake row.
    conn.execute("INSERT INTO courses VALUES ('CS201','Compilers','CS',10)")
    empty_ok = conn.execute(
        "SELECT name FROM courses WHERE id='CS201'").fetchone()[0]
    assert empty_ok == "Compilers"
    print("  INSERT: empty course added cleanly, zero enrollments needed ->", empty_ok)
    conn.close()


def demo_constraints_reject_bad_data() -> None:
    print("Demo 3: every declared constraint actually rejects bad data")

    # UNIQUE email
    conn = build_normalized()
    try:
        conn.execute("INSERT INTO students VALUES (3,'Eve','alice@u.edu')")  # dup email
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert raised, "UNIQUE(email) must reject a duplicate"
    print("  UNIQUE  : duplicate email rejected")

    # NOT NULL name
    try:
        conn.execute("INSERT INTO students VALUES (4, NULL, 'eve@u.edu')")
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert raised, "NOT NULL(name) must reject NULL"
    print("  NOT NULL: null name rejected")

    # CHECK grade in domain
    try:
        conn.execute("INSERT INTO enrollments VALUES (2,'CS102','Z')")  # 'Z' bad grade
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert raised, "CHECK(grade) must reject an out-of-domain grade"
    print("  CHECK   : grade 'Z' rejected")

    # FOREIGN KEY (enforced only because PRAGMA foreign_keys=ON)
    try:
        conn.execute("INSERT INTO enrollments VALUES (1,'NOPE','A')")  # no such course
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert raised, "FK must reject an orphan course_id"
    print("  FK      : orphan course_id rejected (PRAGMA foreign_keys=ON)")

    # COMPOSITE PK blocks a duplicate enrollment (same student+course twice)
    try:
        conn.execute("INSERT INTO enrollments VALUES (1,'CS101','B')")  # already exists
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    assert raised, "composite PK must reject a duplicate (student,course)"
    print("  PK      : duplicate (student,course) enrollment rejected")
    conn.close()


def demo_bcnf_lossless_decomposition() -> None:
    print("Demo 4: a 3NF-but-not-BCNF table, decomposed with a LOSSLESS join")
    conn = build_advising()
    original = conn.execute(
        "SELECT student_id, subject, advisor FROM advising "
        "ORDER BY student_id, subject, advisor"
    ).fetchall()
    rebuilt = lossless_rebuild(conn)
    # The join on `advisor` (a key of R1) reconstructs the original EXACTLY:
    # no spurious rows added, none lost -> the decomposition is lossless.
    assert rebuilt == original, f"lossy! {rebuilt} != {original}"
    print(f"  original rows = {len(original)}, rebuilt rows = {len(rebuilt)} (equal)")
    print("  advisor -> subject means `advisor` keys R1, so R1 JOIN R2 is lossless")
    conn.close()


def main() -> None:
    demo_anomalies_in_wide()
    print()
    demo_normalized_kills_anomalies()
    print()
    demo_constraints_reject_bad_data()
    print()
    demo_bcnf_lossless_decomposition()
    print("\nCapstone passed: wide->3NF->BCNF, anomalies proven, constraints "
          "enforced, lossless join verified (real sqlite3).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The three anomalies (insert/update/delete) are SYMPTOMS of one disease: a
#   fact stored in more than one place. Normalization gives every fact one home.
# - ER -> DDL is mechanical: 1:N puts the FK on the MANY side; M:N needs a
#   junction table whose COMPOSITE PK is the pair of FKs (and blocks duplicates).
# - Constraints are executable documentation: UNIQUE, NOT NULL, CHECK, and FK all
#   REJECT bad data with sqlite3.IntegrityError — but SQLite needs PRAGMA
#   foreign_keys=ON first (Postgres/MySQL enforce FKs by default).
# - 3NF is not always enough: `advisor -> subject` keeps a table in 3NF (subject
#   is prime) yet breaks BCNF because the determinant isn't a superkey.
# - A BCNF decomposition is LOSSLESS when the shared column is a KEY of one piece;
#   we join the two relations back and assert we recover the original exactly.
# =============================================================================
