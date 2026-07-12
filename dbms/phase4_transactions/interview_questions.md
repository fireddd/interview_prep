# Interview Questions — phase4_transactions

_DBMS curriculum — Transactions & Concurrency. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that prepares you for each question._

- "Define ACID. For each letter, tell me what breaks if you drop it." — Amazon (Day 14)
- "Walk me through a bank transfer that must never lose money. Where exactly do BEGIN/COMMIT/ROLLBACK go, and what happens on a crash mid-transaction?" — Stripe (Day 14)
- "What is a SAVEPOINT and when would you use ROLLBACK TO SAVEPOINT instead of a full ROLLBACK?" — DE Shaw (Day 14)
- "Explain the write-ahead log. Why does COMMIT have to wait on an fsync, and how does recovery use REDO vs UNDO?" — Google (Day 14)
- "What is write-ahead logging and how does it give you atomicity and durability across a crash?" — DE Shaw (Day 14)
- "Draw the isolation-level / anomaly grid: the four SQL levels down the side, dirty / non-repeatable / phantom across the top. Fill in every cell." — DE Shaw (Day 15, 18)
- "Precisely distinguish a non-repeatable read from a phantom read. Give an example query for each." — DE Shaw (Day 15)
- "Which single anomaly separates READ UNCOMMITTED from READ COMMITTED, and why can most engines never actually give you a dirty read today?" — Uber (Day 15)
- "Postgres defaults to READ COMMITTED. What does Postgres's REPEATABLE READ actually implement, and does it prevent phantoms?" — Databricks (Day 15, 17)
- "SQLite claims to be serializable. Explain how it achieves that and why it doesn't expose the four isolation levels the way MySQL does." — Amazon (Day 15)
- "Explain the shared/exclusive lock compatibility matrix. Which combinations block?" — Amazon (Day 16)
- "What is two-phase locking? What does STRICT 2PL add, and what problem does holding locks until commit solve?" — DE Shaw (Day 16)
- "Two transactions deadlock. Walk me through how the database detects it and how it decides which one to kill." — Uber (Day 16)
- "Give me three strategies to prevent or handle deadlocks and rank them. Which is prevention and which is recovery?" — Google (Day 16)
- "When does an engine use row-level vs table-level locking, and what is lock escalation?" — Meta (Day 16)
- "Two requests do a read-modify-write on the same row. Would you use `SELECT ... FOR UPDATE` or an optimistic version column, and why?" — Stripe (Day 16b)
- "Implement optimistic locking with a version column. What SQL do you write, and what happens when the `UPDATE` affects 0 rows?" — Uber (Day 16b)
- "Optimistic vs pessimistic concurrency control — give me the decision by contention level, and where does optimistic fall apart?" — DE Shaw (Day 16b)
- "How does MVCC let readers not block writers? Walk me through the version chain and the visibility rule." — Google (Day 17)
- "Explain the isolation levels and how MVCC implements snapshot isolation under the hood." — DE Shaw (Day 15, 17)
- "In Postgres, what is a dead tuple and what does VACUUM do? How can one long-running transaction bloat a table?" — Databricks (Day 17)
- "Explain snapshot isolation. It prevents dirty, non-repeatable, and phantom reads — so why isn't it serializable?" — DE Shaw (Day 17, 18)
- "Define write skew with the on-call-doctors example. Which isolation level is the minimum that prevents it, and why does snapshot isolation miss it?" — DE Shaw (Day 18)
- "What is a lost update? Show me a read-modify-write race on a counter and three ways to fix it." — Uber (Day 18)
- "A booking system must never double-book a seat. What isolation level do you choose, and what's the cheaper alternative at READ COMMITTED?" — Airbnb (Day 18)
- "You're incrementing a view counter under high concurrency. Walk me from the naive UPDATE to the correct approach and name the anomaly you're avoiding." — Meta (Day 18)
- "Given a specific invariant, how do you pick the weakest isolation level that is still safe? Why not just always use SERIALIZABLE?" — Stripe (Day 18)
- "Compare pessimistic locking (2PL) with optimistic MVCC/SSI. When would you reach for each?" — DE Shaw (Day 16, 17)
- "Design the transaction boundaries for a payment that debits one account and credits another across two services. How do you keep it atomic and idempotent?" — Stripe (Day 14, 18)
- "InnoDB defaults to REPEATABLE READ yet rarely shows phantoms. Explain next-key locking and how it goes beyond the SQL standard." — Amazon (Day 15, 16)
- "Walk me through two-phase commit and tell me EXACTLY where it blocks. Then convince me why adding a third phase (3PC) doesn't fix it." — Google (Day 18b)
- "You need an atomic commit across shards that survives a coordinator crash without stalling. How do you build it, and what does the crash cost you?" — DE Shaw (Day 18b)
- "Design order fulfilment across order, inventory, and payment services with no distributed locks. What pattern, and how do you handle a step that fails after payment succeeded?" — Uber (Day 18b)
- "A saga's compensation itself fails. What do you do, and how did you order the steps to make that rare? Also — why might you not need a saga or 2PC at all?" — Stripe (Day 18b)

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point._

- "How would you handle concurrent updates to a user's balance?" — Stripe (Day 16b)
  - ↳ Twist: `SELECT ... FOR UPDATE` (pessimistic) vs an optimistic version column — then push on WRITE-SKEW across a multi-account transfer, the minimum isolation level that prevents it (SI misses it; you need SERIALIZABLE or an explicit lock), and a consistent lock ORDER (e.g. by ascending account id) so two opposing transfers can't deadlock head-to-head.
- "Make a payment write exactly-once. Where does the idempotency key live, and why must it be written in the SAME transaction as the ledger entry?" — Stripe (Day 14, 18)
  - ↳ Twist: a UNIQUE constraint on the key, inserted atomically alongside the entry — on a retry the duplicate insert fails and you return the stored result. Contrast the downstream event, which needs an OUTBOX because you can't enlist Kafka in the DB transaction; the DB is the coordination layer, not a consensus protocol.
- "Does Postgres use lock-based or multi-version concurrency control — and where does MVCC still take locks?" — DE Shaw (Day 16, 17)
  - ↳ Twist: readers use snapshots (no read locks, so readers never block writers), but writers still take ROW locks and SERIALIZABLE layers SSI predicate tracking on top. Migrating a workload off a lock-heavy engine, the surprises are dead-tuple BLOAT, VACUUM cadence, and one long-running transaction pinning the freeze horizon.
