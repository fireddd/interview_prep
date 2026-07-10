# Recall — Phase 4: Transactions

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase4_transactions`.

## Day 14 — ACID & Transactions
- Q: Give the one-line definition of each ACID property.
  A: ATOMICITY: all statements commit together or none do (all-or-nothing).
     CONSISTENCY: a committed txn moves the DB from one valid state to another
     (constraints + invariants hold). ISOLATION: concurrent txns don't corrupt
     each other. DURABILITY: once COMMIT returns, the change survives a crash.
- Q: Who enforces consistency — the database or the application?
  A: The database enforces the DECLARED constraints (PK/FK/CHECK/UNIQUE). The
     business invariant (e.g. "balances never negative") only holds if you encode
     it as a CHECK or in code — the DB won't invent it for you.
- Q: How does a write-ahead log deliver durability AND atomicity?
  A: Write the intended change to a sequential log and fsync it BEFORE touching
     the real data pages, then acknowledge COMMIT. On recovery, REDO committed
     txns whose pages weren't flushed (durability) and UNDO uncommitted txns whose
     pages leaked to disk (atomicity).
- Q: What does a SAVEPOINT let you do that a plain transaction cannot?
  A: A SAVEPOINT is a named marker inside a txn; `ROLLBACK TO SAVEPOINT s` undoes
     work back to s WITHOUT aborting the whole txn — a partial rollback, so you can
     retry one step of a multi-step transaction while keeping earlier steps.

## Day 15 — Isolation Levels & Read Anomalies
- Q: List the four SQL isolation levels weakest to strongest.
  A: READ UNCOMMITTED (may read uncommitted writes), READ COMMITTED (only
     committed data, but values can change mid-txn), REPEATABLE READ (a row reads
     the same all txn), SERIALIZABLE (result as if txns ran one at a time).
- Q: Precisely distinguish a non-repeatable read from a phantom read.
  A: NON-REPEATABLE READ: a single existing row's VALUE changes between two reads
     (another txn updated+committed it). PHANTOM READ: the SET of rows matching a
     predicate changes — a new row appears (another txn inserted+committed). Value
     vs membership is the distinction interviewers probe.
- Q: Give the anomaly grid for the four standard levels.
  A: READ UNCOMMITTED permits dirty, non-repeatable, phantom. READ COMMITTED
     prevents dirty only. REPEATABLE READ also prevents non-repeatable. SERIALIZABLE
     prevents all three.
- Q: Where do the real engines actually sit versus the standard?
  A: Postgres default = READ COMMITTED; its "REPEATABLE READ" is snapshot
     isolation and also blocks phantoms; true SERIALIZABLE adds SSI. InnoDB default
     = REPEATABLE READ with next-key locking that blocks most phantoms too. The
     standard is a floor engines exceed.

## Day 16 — Locking, Two-Phase Locking & Deadlocks
- Q: Give the shared/exclusive lock compatibility rule in one sentence.
  A: Readers don't block readers; a writer blocks everyone; anyone blocks a writer.
     S/S is the only compatible pair — any exclusive lock conflicts with all other
     locks.
- Q: What are the two phases of 2PL, and what does STRICT 2PL add?
  A: A GROWING phase that only acquires locks and a SHRINKING phase that only
     releases (never re-acquire after releasing) — this yields a serializable
     schedule. STRICT 2PL holds ALL locks until commit/abort, which also prevents
     cascading aborts. The price of 2PL is deadlock risk.
- Q: What exactly is a deadlock, how is it detected, and how is it broken?
  A: A cycle in the WAITS-FOR graph (T1 holds A wants B; T2 holds B wants A). The
     engine detects it by finding the cycle (DFS) and breaks it by ABORTING a
     victim (usually the txn with least work done) to release its locks.
- Q: Name the most reliable deadlock PREVENTION technique and one alternative.
  A: Global LOCK ORDERING — every txn acquires resources in the same order (A
     before B everywhere), so no cycle can form. Alternatives: lock timeouts, or
     timestamp schemes (wait-die / wound-wait).

## Day 16b — Optimistic vs Pessimistic Concurrency Control
- Q: What single anomaly do both optimistic and pessimistic control exist to stop?
  A: The LOST UPDATE: two clients read-modify-write the same row, both computing
     from the same stale read, and the second write clobbers the first (100 -> two
     +50 deposits -> 150 instead of 200).
- Q: Describe the pessimistic strategy and its costs.
  A: Assume conflict: lock the row up front (`SELECT ... FOR UPDATE`) so others
     WAIT, serializing writers and PREVENTING the conflict. Costs: held locks,
     reduced concurrency, deadlock risk, and you must hold a txn open across the
     whole critical section — bad for stateless HTTP.
- Q: Describe the optimistic strategy in real SQL and its costs.
  A: Assume no conflict: no lock; read a VERSION, then `UPDATE ... SET
     version=version+1 WHERE id=? AND version=?`. If 0 rows are affected someone
     else won -> re-read and RETRY. Costs: wasted work + retry logic; degrades
     under high contention. This is the JPA @Version / conditional-write pattern.
- Q: Which do you pick, and how does it map to engine-level mechanisms?
  A: Rare conflicts / stateless HTTP / short read-modify-write -> optimistic
     version column. Hot rows / heavy contention / long critical section /
     expensive retry -> pessimistic FOR UPDATE (or a single atomic
     `UPDATE ... WHERE stock>0`). Strict 2PL is the pessimistic engine impl;
     MVCC/SSI is optimistic-flavored (detect at commit, abort the loser).

## Day 17 — MVCC & Snapshot Isolation
- Q: How does MVCC let readers and writers stop blocking each other?
  A: Instead of overwriting a row, a write appends a NEW VERSION; a reader sees the
     version committed as of its SNAPSHOT. So a reader never waits for a writer and
     a writer never waits for readers.
- Q: State the MVCC visibility rule using xmin/xmax.
  A: A version is visible to snapshot `snap` iff its creator (xmin) committed and
     xmin <= snap, AND it wasn't superseded/deleted as of the snapshot (xmax is 0/
     uncommitted, or xmax > snap). Readers pick the newest version satisfying this.
- Q: What does snapshot isolation prevent, and what does it still allow?
  A: SI prevents dirty, non-repeatable, and (in MVCC engines) phantom reads without
     read locks — but it still permits WRITE SKEW, so SI is NOT fully serializable.
     Postgres "REPEATABLE READ" is SI; "SERIALIZABLE" adds SSI on top.
- Q: What is the cost of MVCC, and how does a long-running txn cause an incident?
  A: Old versions no longer visible to any live snapshot are dead tuples (bloat).
     A garbage collector reclaims them (Postgres VACUUM / InnoDB purge thread). A
     long-running txn holds an old snapshot alive, blocking reclamation — the
     classic "idle-in-transaction connection bloated the table".

## Day 18 — The Anomaly Grid, Write Skew & Picking a Level
- Q: In what order are anomalies knocked out as isolation strengthens?
  A: dirty read < lost update < non-repeatable read < phantom read < write skew,
     eliminated in that order going READ UNCOMMITTED -> READ COMMITTED ->
     REPEATABLE READ -> SNAPSHOT -> SERIALIZABLE.
- Q: Define write skew and give the canonical example.
  A: Two txns read an OVERLAPPING set, each writes a DIFFERENT row, each write is
     legal given what that txn read, but together they break an invariant.
     Canonical: two on-call doctors both read "2 on call", both go off-call on
     different rows -> zero on call.
- Q: Why does snapshot isolation miss write skew while SERIALIZABLE catches it?
  A: SI only detects write-WRITE conflicts (same row). Write skew is a read-write
     dependency cycle across DIFFERENT rows, so SI's conflict check never fires.
     SERIALIZABLE (SSI, or an explicit lock / materialized conflict) detects it.
- Q: What's the rule for choosing an isolation level?
  A: Default to the engine's default and go UP only where an invariant demands it
     (stronger = less concurrency + more serialization-failure retries). One-row
     RMW -> fix lost update (atomic increment / FOR UPDATE / RR). Multi-row
     invariant -> SERIALIZABLE or explicit locking; SI is not enough.

## Day 18b — Distributed Transactions: 2PC, 3PC, Paxos Commit & Sagas
- Q: In 2PC, what is a YES vote and which action is the actual commit?
  A: A YES vote is a durable promise: the participant flushes its changes and
     KEEPS its locks, surrendering the right to abort alone. The commit itself is
     the coordinator writing a COMMIT record to its own log — that write is the
     decision point.
- Q: Where exactly does 2PC block, and why can't the stuck node decide?
  A: When the coordinator dies AFTER collecting all YES votes but before anyone
     hears the outcome. A PREPARED participant can't abort (the decision may have
     been commit) and can't commit (a peer may have voted NO), so it waits holding
     locks. Cooperative termination saves it only if some live peer already heard
     phase 2; if the coordinator and everyone who knew are down, it stays blocked.
- Q: Why is 3PC a trap rather than the fix for blocking?
  A: Its PRE-COMMIT phase makes termination non-blocking only under a synchronous
     network with fail-stop crashes. Under a PARTITION, pre-committed nodes commit
     while merely-prepared nodes abort — atomicity is violated. Blocking is a
     liveness bug; that is a safety bug, and partitions are guaranteed to happen.
- Q: What's the production answer for a non-blocking atomic commit?
  A: Keep 2PC but replicate the coordinator's decision log through Paxos/Raft so
     any replica can recover the outcome (Gray & Lamport; Spanner). A coordinator
     crash then costs a leader election; losing quorum costs AVAILABILITY, never
     atomicity. No atomic-commit protocol escapes FLP — consensus keeps safety
     always and gives up liveness only while a quorum is unreachable.
- Q: What is a saga and why is it ACD, not ACID?
  A: A sequence of local transactions T1..Tn, each with a semantic compensation
     C1..Cn run backwards on failure. There is NO ISOLATION — intermediate state
     (stock reserved for an unpaid order) is visible — so it's ACD. You add
     countermeasures: a semantic lock (status=PENDING), commutative updates
     (`balance += x`), or reread-and-verify.
- Q: State the two rules for saga compensations.
  A: (1) Compensations must be IDEMPOTENT because retries are guaranteed — twice
     must equal once. (2) Order steps so irreversible work (charge, ship, email)
     runs LAST and reversible work first; a compensation that permanently fails is
     an operator page, not a rollback. Prefer orchestration past ~3 steps, and
     remember an outbox usually beats 2PC entirely.
