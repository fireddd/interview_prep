# Interview Questions — phase1_relational_foundations

_DBMS curriculum. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the content/exercise file that prepares you for each question._

- "Walk me through the difference between a candidate key, a primary key, and a superkey — with an example." — Amazon (Day 1)
- "When would you choose a surrogate key over a natural key, and what do you lose either way?" — Stripe (Day 1)
- "SQLite lets me insert a row that violates a foreign key. Why, and how is that different from Postgres?" — Uber (Day 1)
- "Explain `ON DELETE CASCADE` vs `ON DELETE SET NULL` vs `ON DELETE RESTRICT`. Give a case for each." — DE Shaw (Day 1)
- "Design the schema for a blog with authors and posts. Where do the foreign keys go and why?" — Airbnb (Day 1, 3)
- "What is a functional dependency, and how does it drive normalization?" — Google (Day 2)
- "Name the three update anomalies and show me a concrete example of each on a denormalized table." — Amazon (Day 2)
- "Take this wide `orders` table and normalize it to 3NF. Explain each split." — Stripe (Day 2)
- "What's the difference between 2NF, 3NF, and BCNF? Give a table that is in 3NF but not BCNF." — DE Shaw (Day 2)
- "When would you deliberately denormalize, and how do you keep the duplicated data consistent?" — Uber (Day 2)
- "I have a table with a composite key (order_id, product_id) and a product_price column. Which normal form does it violate?" — Meta (Day 2)
- "Model students and courses where each can relate to many of the other. How do you represent it in tables?" — Amazon (Day 3)
- "A junior engineer stored a user's roles as a comma-separated string. What's wrong with that and how do you fix it?" — Google (Day 3)
- "Where does a relationship attribute like a grade or an enrollment date belong in an M:N model?" — Airbnb (Day 3)
- "Translate this ER diagram into DDL: what does a 1:1 vs 1:N vs M:N each become?" — Databricks (Day 3)
- "Why does the junction table's composite primary key prevent duplicate enrollments for free?" — Uber (Day 3)
- "Design the tables for a movie-streaming service where users watch and rate movies. Show the join to compute a movie's average rating." — Amazon (Day 3, 4)
- "Write the DDL for an inventory table with the constraints you'd actually want in production." — Stripe (Day 4)
- "Explain UPSERT. Why is `INSERT ... ON CONFLICT DO UPDATE` safer than a SELECT-then-write?" — Uber (Day 4)
- "What is `excluded` in an ON CONFLICT clause, and what's the MySQL equivalent of the whole statement?" — Meta (Day 4)
- "Why put a `balance >= 0` rule in a CHECK constraint instead of application code?" — Stripe (Day 4)
- "What is SQLite's type affinity, and when would it bite you versus Postgres?" — DE Shaw (Day 4)
- "Design a wallet/ledger table and the deposit/withdraw operations so an overdraft can never be stored." — Stripe (Day 4)
- "Given a schema, how do you decide which columns get a UNIQUE constraint versus a full-blown separate table?" — Databricks (Day 1, 2)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point._

- "Design a double-entry ledger schema and the API that records a transaction plus its immutable transaction log." — Stripe (Day 4)
  - ↳ Twist: pick the invariants BEFORE the schema — every event's signed amounts sum to zero, entries are append-only (a correction is a new reversing entry, never an UPDATE or DELETE), and an account balance is a fold over its entries (optionally a maintained snapshot you can always recompute from the log). Let those drive the tables, not the other way around.
