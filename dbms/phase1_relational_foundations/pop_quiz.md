# Pop Quiz — Databases, Phase 1: Relational Foundations

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech relational-model`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## The Relational Model & Keys — `day_01_relational_model_and_keys.py`
1. What is a relation, precisely, and why does "set of tuples" matter (order, duplicates)?
2. What does it mean that SQL is "declarative"?
3. Define the key hierarchy: superkey, candidate key, primary key. How do they relate?
4. What two properties does a PRIMARY KEY guarantee?
5. Surrogate vs natural key — the trade-off, and what do most schemas actually do?
6. What is a foreign key, and what does "referential integrity" mean?
7. What do `ON DELETE CASCADE` / `SET NULL` / `RESTRICT` each do?
8. What is a composite key, and where do you typically see it?
9. The SQLite gotcha worth saying out loud about foreign keys?

## Normalization & Normal Forms — `day_02_normalization.py`
1. In one line, what is normalization trying to achieve?
2. What is a functional dependency `X -> Y`?
3. Name the three anomalies and what each one is.
4. State the rule for 1NF, 2NF, 3NF, and BCNF — one line each.
5. What redundancy does 2NF remove, and when is 2NF even relevant?
6. What is a transitive dependency (the thing 3NF kills)? Give an example.
7. How does BCNF differ from 3NF — what rare case does it catch?
8. Recite the mnemonic for 2NF/3NF.
9. When do you deliberately denormalize, and what's the cost you take on?

## ER Modeling & Translating to DDL — `day_03_er_modeling.py`
1. What three things does an ER model name, and what does each become in DDL?
2. How do you translate a 1:1 relationship to DDL?
3. How do you translate a 1:N relationship — which side gets the FK?
4. Why can't a plain relational table express M:N directly, and what's the fix?
5. What is a junction (associative) table, and what is its primary key?
6. Where do relationship attributes (e.g. a grade, an enrolled_on date) live?
7. The M:N anti-pattern interviewers probe — what is it and why is it wrong?
8. What does the composite PK on the junction table give you "for free"?

## SQL DDL & DML — `day_04_sql_ddl_dml.py`
1. DDL vs DML — what's in each, and which one is SELECT?
2. Name the main constraints and what pushing them INTO the database buys you.
3. What is UPSERT, and what racy pattern does it replace?
4. Spell the UPSERT syntax in Postgres/SQLite vs MySQL.
5. In an UPSERT, what does the `excluded` pseudo-table refer to?
6. What is SQLite's "type affinity", and how does it differ from Postgres/MySQL?
7. What does a CHECK constraint do?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## The Relational Model & Keys
1. A relation is a table: a SET of tuples (rows) over named, typed attributes (columns), each column drawn from a domain. "Set" means there is no inherent row order and, in the pure model, no duplicate rows.
2. You describe WHAT you want (the result), and the engine's query planner decides HOW to compute it (which indexes, join order, etc.) — you don't write the access procedure.
3. Superkey = any set of columns that uniquely identifies a row. Candidate key = a MINIMAL superkey (drop any column and it stops being unique) — a table can have several. Primary key = the one candidate key you elect as the row's identity. So superkey ⊇ candidate key → you pick one as PK.
4. UNIQUE and NOT NULL — it's the row's stable, always-present identity.
5. Surrogate = synthetic id (e.g. autoincrement int): stable, compact, never changes. Natural = real-world value (e.g. email): avoids a join but can change and may be bulky. Most schemas use a surrogate PK PLUS a UNIQUE natural candidate key.
6. A column whose values must exist as a key in another table. Referential integrity = the database refuses to point at a row that doesn't exist (no orphans).
7. On deleting the referenced (parent) row: CASCADE deletes the children too; SET NULL nulls the child's FK column; RESTRICT (default-ish) blocks the delete while children still reference it.
8. A key made of more than one column. Common on junction/association tables (e.g. `(stud_id, course_id)`).
9. SQLite ships with FK enforcement OFF by default — you must run `PRAGMA foreign_keys = ON` per connection. Postgres/MySQL enforce by default. Naming this signals you've actually used databases.

## Normalization & Normal Forms
1. Shape tables so that ONE FACT lives in exactly ONE PLACE — eliminate the redundancy that causes anomalies.
2. `X -> Y` ("X determines Y") means any two rows that agree on X must agree on Y — Y is a function of X.
3. UPDATE anomaly: a fact stored on N rows is edited on some but not all, so the table disagrees with itself. INSERT anomaly: you can't record a fact without an unrelated row to hang it on (need fake NULLs). DELETE anomaly: removing the last row destroys an unrelated fact that was only stored there.
4. 1NF: atomic cells, no repeating groups/arrays — one value per cell. 2NF: 1NF + no partial dependency (no non-key column depends on only PART of a composite key). 3NF: 2NF + no transitive dependency (no non-key column depends on another non-key column). BCNF: for EVERY non-trivial dependency `X -> Y`, X must be a superkey.
5. 2NF removes partial dependencies — a non-key column depending on only part of a composite key. It's only relevant when the primary key is COMPOSITE (with a single-column key there's no "part" to depend on).
6. A non-key column that depends on another non-key column rather than directly on the key. Example: with key `order_id`, `zip -> city` is transitive (city depends on zip, which depends on order_id) — split city/zip into their own table.
7. BCNF is stricter: EVERY determinant (left side of a non-trivial FD) must be a superkey. It catches the rare case where a table is in 3NF but still has an FD whose left side isn't a candidate key (e.g. overlapping candidate keys).
8. Every non-key column must depend on THE KEY, THE WHOLE KEY, and NOTHING BUT THE KEY (the whole key → 2NF; nothing but the key → 3NF).
9. When a read-heavy path repeatedly joins many tables and you have the metric to prove it hurts — you materialize/duplicate a column for read speed. Cost: you now own the write path that keeps the copy consistent (triggers, CDC, or a nightly rebuild) plus the consistency risk. Normalize for writes/correctness; denormalize deliberately for reads/latency, never by default.

## ER Modeling & Translating to DDL
1. Entities (nouns → tables), attributes (properties → columns), and relationships (verbs, each with a cardinality → foreign keys / junction tables). Translation is mechanical.
2. A FK on either side with a UNIQUE constraint (so it maps to at most one) — or just merge both entities into one table.
3. Put the FK on the MANY side (each "many" row points back to its one parent). No junction table needed.
4. A single FK column can only point at one row, so it can't record "many on both sides". Fix: introduce a JUNCTION (associative) table that holds one row per pairing — two 1:N relationships through it equal one M:N.
5. A table that represents the relationship itself, one row per (A, B) pairing. Its primary key is the COMPOSITE of the two foreign keys, e.g. `(stud_id, course_id)`.
6. ON the junction row — they describe the pairing, not either entity. A grade or enrolled_on date belongs to the enrollment, not to the student or the course alone.
7. Storing the many-side as a comma-separated `course_ids` column (or an array). It breaks 1NF, can't be indexed, and turns "who is in CS101?" into a substring scan. The correct, boring answer is a junction table.
8. It forbids duplicate pairings (a student can't enroll in the same course twice) — the uniqueness falls out of the composite PK automatically.

## SQL DDL & DML
1. DDL (Data Definition Language) shapes the schema: CREATE / ALTER / DROP. DML (Data Manipulation Language) moves data: INSERT / UPDATE / DELETE. SELECT is technically DML (it reads data) but earns its own phase.
2. NOT NULL, UNIQUE, CHECK, DEFAULT, FOREIGN KEY. Pushing them INTO the database makes bad data impossible regardless of WHICH app writes — the invariant is enforced once, centrally, not re-implemented in every service.
3. "Insert this row, but if it already exists (key conflict), update it instead," done atomically in one statement — replacing a racy SELECT-then-INSERT-or-UPDATE that two concurrent writers could both mis-sequence.
4. Postgres/SQLite: `INSERT ... ON CONFLICT (col) DO UPDATE SET ...`. MySQL: `INSERT ... ON DUPLICATE KEY UPDATE ...`. Same idea, know both names.
5. The row you TRIED to insert (the incoming values). So `qty = qty + excluded.qty` adds the incoming quantity to the existing stored quantity.
6. SQLite columns have a PREFERRED type but will store whatever you give them ("flexible typing") — a quirk unique among mainstream engines. Postgres/MySQL are strictly typed: an INTEGER column stores only integers. Naming this shows you know SQLite ≠ Postgres/MySQL.
7. Enforces a domain rule on a column/row (e.g. `CHECK (qty >= 0)`); a write that violates it is rejected with an integrity error, so the invalid state can never be committed.
