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

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / GeeksforGeeks. Stripe drills transactional correctness, Databricks the Spark/Delta internals; the follow-up "twist" is the point. `↳ Src:` links the Medium article each item traces to._

- "How would you handle concurrent updates to a user's balance?" — Stripe (Day 16b)
  - ↳ Twist: `SELECT ... FOR UPDATE` (pessimistic) vs an optimistic version column — then push on WRITE-SKEW across a multi-account transfer, the minimum isolation level that prevents it (SI misses it; you need SERIALIZABLE or an explicit lock), and a consistent lock ORDER (e.g. by ascending account id) so two opposing transfers can't deadlock head-to-head.
- "Design the core of our payments API. A merchant wants to charge a card. Walk me through it. Now the network flakes and they retry the exact same request — how do you guarantee this executes EXACTLY once? Not at-least-once, not at-most-once." — Stripe (Day 14, 18)
  - ↳ Src: [The Stripe SD Question That Separates Senior From Staff](https://medium.com/h7w/the-stripe-system-design-question-that-separates-senior-from-staff-engineers-ecb9a98af1fd)
  - ↳ Twist: the idempotency key lives in a table with a UNIQUE constraint, written by a transactional upsert that CLAIMS the request BEFORE any card-network call — a retry hitting a second instance loses the race and returns the stored result. Staff answer centers a `PaymentIntent` state machine (Pending → Processing → Authorized → Captured/Failed/Refunded), double-entry debit/credit ledger in the SAME transaction, an OUTBOX for the async merchant webhook, the DB (not Redis) as source of truth, and a timeout to reap zombie "Processing" rows.
  - ↳ Lesson: the naive "check idempotency key in Redis, return cached result" fails on a race — the retry arrives before the first request writes the record. Seniors optimize the happy path; staff obsess over financial invariants ("no double charge," "no lost money") BEFORE architecture.
- "What if the network is jittery? What if the user clicks the refund button multiple times?" — Stripe (Day 18b)
  - ↳ Src: [Stripe VO — Coding + System Design + Behavioral](https://medium.com/@neat_lava_bear_388/stripe-vo-interview-experience-interview-experience-coding-system-design-behavioral-a7bf34b1abcb)
  - ↳ Twist: message queue + retry with idempotency keys + a dead-letter queue for permanent failures; exactly-once delivery is impossible over a network, so you settle for at-least-once and make the RECEIVER idempotent on a unique event ID.
- "Design a high-concurrency, in-memory key-value store that mirrors the operational integrity of Redis or RocksDB — ACID transactions with snapshot isolation, `BEGIN`/`COMMIT`/`ROLLBACK`, nested transactions, and time-travel reads." — Databricks (Day 17)
  - ↳ Src: [Transactional-Style KV Stores: Time-Travel and Concurrency](https://dilipkumar.medium.com/design-and-implement-transactional-style-key-value-stores-a-deep-dive-into-time-travel-and-2c12a1d18eb3)
  - ↳ Twist: the canonical "now harden it" progression — MVCC via version chains (hash map + version vectors, binary search / `upper_bound` for a temporal read), snapshot isolation with first-committer-wins validation; then (1) survive a crash → add a WRITE-AHEAD LOG for recovery; (2) make it thread-safe → `shared_mutex` reader-writer locking (readers don't block writers); (3) distribute it → consistent hashing, sharding, CAP. Nested transactions = a stack of deltas.
  - ↳ Lesson: this is the Databricks machine-coding signature — build the component, then make it crash-safe, thread-safe, and distributed in turn. It is the LLD sibling of the MVCC/WAL/snapshot theory in this phase.
- "Does Postgres use lock-based or multi-version concurrency control — and where does MVCC still take locks? Explain ACID and transactions." — DE Shaw (Day 16, 17)
  - ↳ Src: [DE Shaw QTE placement — ACID, joins, transactions](https://sid200026.medium.com/on-campus-placement-experience-and-preparation-strategy-part-iii-a06696283247)
  - ↳ Twist: readers use snapshots (no read locks, so readers never block writers), but writers still take ROW locks and SERIALIZABLE layers SSI predicate tracking on top. Migrating a workload off a lock-heavy engine, the surprises are dead-tuple BLOAT, VACUUM cadence, and one long-running transaction pinning the freeze horizon.
  - ↳ Lesson: DE Shaw pairs textbook ACID + deadlock-detection/prevention with SQL (INNER JOIN, GROUP BY) in the same technical round — they probe the fundamentals, not war stories.
