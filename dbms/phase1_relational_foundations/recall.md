# Recall — Phase 1: Relational Foundations

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase1_relational_foundations`.

## Day 01 — The Relational Model & Keys
- Q: What does it mean that a relation is a SET of tuples, and why does "set"
     matter?
  A: A table is a set of rows over named, typed attributes. "Set" implies no
     inherent row order and, in the pure model, no duplicate rows — you address
     rows by VALUE (keys), never by position.
- Q: Walk the key hierarchy from superkey down to primary key.
  A: SUPERKEY = any column set that uniquely identifies a row. CANDIDATE KEY =
     a minimal superkey (drop any column and uniqueness breaks); a table can have
     several. PRIMARY KEY = the one candidate key you elect as identity — UNIQUE
     and NOT NULL.
- Q: What guarantee does a FOREIGN KEY give, and what does ON DELETE CASCADE add?
  A: Referential integrity — a FK value must exist as a key in the referenced
     table, so you can't point at a row that isn't there. CASCADE means deleting
     the referenced row automatically deletes the dependent rows (vs SET NULL /
     RESTRICT).
- Q: Surrogate vs natural key — what's the tradeoff, and the common compromise?
  A: Surrogate (synthetic id) is stable and compact but meaningless; natural (a
     real value like email) avoids a join but can change. Common design: a
     surrogate PK plus a UNIQUE constraint on the natural candidate key.
- Q: What SQLite-specific gotcha about foreign keys should you say out loud?
  A: SQLite ships with FK enforcement OFF; you must run
     `PRAGMA foreign_keys = ON` per connection. Postgres/MySQL enforce FKs by
     default. Naming this signals you've actually used the engine.

## Day 02 — Normalization & Anomalies
- Q: Define a functional dependency and connect it to normalization's goal.
  A: X -> Y ("X determines Y") means any two rows agreeing on X must agree on Y.
     Normalization is enforcing "one fact, one place" by splitting tables along
     their FDs so no fact is stored redundantly.
- Q: Name the three anomalies and the mechanism behind each.
  A: UPDATE anomaly: a duplicated fact edited on some rows but not others leaves
     the table disagreeing with itself. INSERT anomaly: can't record a fact
     without an unrelated row to hang it on. DELETE anomaly: removing the last
     row destroys an unrelated fact.
- Q: Distinguish 2NF, 3NF, and BCNF by the exact redundancy each removes.
  A: 2NF: no PARTIAL dependency (non-key column depending on only part of a
     composite key). 3NF: no TRANSITIVE dependency (non-key -> non-key, e.g.
     zip -> city). BCNF: for EVERY dependency X -> Y, X must be a superkey —
     catches the rare 3NF-satisfying case where a determinant isn't a key.
- Q: When is denormalization the right call, and what obligation does it create?
  A: Normalize for write correctness; denormalize for read latency, only when
     you have the metric AND own the write path that keeps the duplicated copy
     consistent (triggers / CDC / nightly rebuild). It's a deliberate trade of
     write-complexity for read-speed, never a default.

## Day 03 — ER Modeling & Translating to DDL
- Q: How does each cardinality (1:1, 1:N, M:N) translate mechanically into DDL?
  A: 1:1 = a FK plus a UNIQUE constraint (or merge into one table). 1:N = put the
     FK on the MANY side, no junction table. M:N = a JUNCTION table whose primary
     key is the pair of foreign keys.
- Q: Why can a relational table not express M:N directly, and where do
     relationship attributes live?
  A: A single FK column is one-directional/single-valued, so many-to-many needs a
     separate junction table modeling two 1:N relationships. Relationship
     attributes (grade, enrolled_on, role) belong ON the junction row — they
     describe the pairing, not either entity.
- Q: What does a composite PK (stud_id, course_id) on the junction give you for
     free?
  A: It both models the M:N and forbids duplicate pairings (a student can't
     enroll in the same course twice) with zero extra constraints.
- Q: What's the M:N anti-pattern interviewers probe, and why is it wrong?
  A: A comma-separated "course_ids" column or an array. It breaks 1NF, can't be
     indexed, and turns "who is in CS101?" into a full-table substring scan.

## Day 04 — SQL DDL & DML
- Q: Distinguish DDL from DML with examples.
  A: DDL (Data Definition Language) shapes the schema: CREATE / ALTER / DROP.
     DML (Data Manipulation Language) changes rows: INSERT / UPDATE / DELETE
     (SELECT is DML too but earns its own phase).
- Q: What problem does UPSERT solve, and how is it spelled across engines?
  A: It replaces a racy SELECT-then-INSERT-or-UPDATE with one atomic statement.
     SQLite/Postgres: `INSERT ... ON CONFLICT (col) DO UPDATE SET ...`; MySQL:
     `INSERT ... ON DUPLICATE KEY UPDATE`. The `excluded` pseudo-row is the row
     you tried to insert.
- Q: Why push invariants into the database as constraints rather than app code?
  A: Constraints (NOT NULL, UNIQUE, CHECK, DEFAULT, FOREIGN KEY) enforce
     correctness regardless of which app or path writes the data, so bad data
     simply cannot exist — you don't rely on every writer remembering the rule.
- Q: What is SQLite's "type affinity" and why name it in an interview?
  A: A column has only a PREFERRED type but will store whatever you give it
     (flexible typing), unlike Postgres/MySQL which are strictly typed. Naming it
     shows you know SQLite is not a drop-in for a real production engine.
