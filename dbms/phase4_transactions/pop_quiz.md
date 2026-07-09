# Pop Quiz — Databases, Phase 4: Transactions

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech transactions`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## ACID & Transactions — `day_14_acid_transactions.py`
1. What is a transaction, in one sentence?
2. Define the four ACID properties — one precise line each.
3. Consistency: does the DB or the application enforce the "balances never go negative" invariant? Explain the split.
4. What is a SAVEPOINT, and what does `ROLLBACK TO SAVEPOINT` do that a full ROLLBACK doesn't?
5. What is the Write-Ahead Log (WAL), and what's the "write-ahead" rule?
6. How does the WAL deliver durability AND atomicity? (What does recovery REDO vs UNDO?)
7. Beyond durability, what concurrency does SQLite's WAL mode enable?
8. In the bank-transfer example, what exactly would break WITHOUT atomicity?

## Isolation Levels & Read Anomalies — `day_15_isolation_levels_anomalies.py`
1. Name the four SQL-standard isolation levels, weakest to strongest.
2. Define a DIRTY READ.
3. Define a NON-REPEATABLE READ.
4. Define a PHANTOM READ — and what's the key distinction from a non-repeatable read?
5. Fill in the grid: which of dirty / non-repeatable / phantom does each of the four levels permit?
6. What are the real defaults for Postgres and MySQL/InnoDB?
7. Postgres "REPEATABLE READ" is actually what under the hood, and does it block phantoms?
8. What's the fundamental trade-off as you move from weaker to stronger levels?

## Locking, Two-Phase Locking & Deadlocks — `day_16_locking_deadlocks.py`
1. Shared (S) vs Exclusive (X) locks — what's each taken for, and give the compatibility matrix.
2. State the one-liner rule for lock compatibility.
3. Row vs table lock granularity — the trade-off? And what is lock ESCALATION?
4. What is Two-Phase Locking (2PL) — describe its two phases and the one rule.
5. What does STRICT 2PL add, and what extra problem does it prevent?
6. What is a deadlock? Draw the circular-wait scenario with two txns and two items.
7. How does a DBMS DETECT a deadlock and then resolve it?
8. Name the ways to PREVENT deadlocks, and which is the most reliable.

## Optimistic vs Pessimistic Concurrency Control — `day_16b_optimistic_vs_pessimistic.py`
1. What is the LOST UPDATE anomaly? Walk the two-client race.
2. PESSIMISTIC control — how does it stop the lost update, and what's the SQL?
3. OPTIMISTIC control — how does it DETECT the conflict instead of preventing it?
4. What's the exact SQL + check that implements the optimistic pattern?
5. When do you pick pessimistic vs optimistic? Give the deciding factors.
6. Why is optimistic the natural fit for stateless HTTP request/response services?
7. What happens to optimistic concurrency under HIGH contention, and how do you cope?
8. How does this application-level choice map onto engine-level mechanisms (2PL vs MVCC/SSI)?

## MVCC & Snapshot Isolation — `day_17_mvcc.py`
1. What is MVCC, and which "fight" does it eliminate versus locking?
2. What is a version chain? What do `xmin` and `xmax` mean?
3. State the MVCC visibility rule — when is a version visible to a snapshot?
4. What is SNAPSHOT ISOLATION, and which anomalies does it prevent without read locks?
5. Which anomaly does snapshot isolation STILL permit?
6. What is the cost of keeping multiple versions?
7. What reclaims dead versions, and what's it called in Postgres / InnoDB?
8. Why does a long-running transaction cause table bloat?

## The Anomaly Grid & Write Skew — `day_18_anomaly_grid.py`
1. The full grid adds which two anomalies to the basic three (dirty / non-repeatable / phantom)?
2. Define LOST UPDATE and name the ways to fix it.
3. Define WRITE SKEW — describe the structure of the anomaly precisely.
4. Walk the canonical "two doctors on call" example and its outcome under SI.
5. WHY does snapshot isolation miss write skew?
6. What actually prevents write skew?
7. In the grid, where does SNAPSHOT sit relative to REPEATABLE READ — what's the one difference?
8. What's the right way to PICK an isolation level (rather than "always serializable")?

## Distributed Transactions — `day_18b_distributed_transactions.py`
1. Describe 2PC's two phases. What does a YES vote commit a participant to, and which single action IS the commit decision?
2. Exactly where does 2PC block? Walk the failure and say why a stuck participant can neither commit nor abort.
3. What is cooperative termination, and when does it fail to rescue a blocked participant?
4. 3PC adds a PRE-COMMIT phase to make termination non-blocking. Under what assumptions is that guarantee actually valid?
5. Why is 3PC a trap in practice? Describe precisely what goes wrong under a network partition and why that's worse than blocking.
6. What does production actually do to get a non-blocking atomic commit, and what does a coordinator crash cost then?
7. What does the FLP result say, and how does consensus-based commit live with it?
8. What is a Saga? Why is it described as ACD rather than ACID, and what do you add to buy back the missing property?
9. Two rules govern saga compensations — one about repeated delivery, one about ordering. State both and the reason for each.
10. Orchestration vs choreography — when do you pick each? And what boring pattern usually beats 2PC entirely?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## ACID & Transactions
1. A unit of work that either happens COMPLETELY or NOT AT ALL — all its statements commit together or none do.
2. ATOMICITY: all statements commit together or none do; a crash/ROLLBACK leaves the DB as if the txn never started ("all or nothing"). CONSISTENCY: a committed txn moves the DB from one valid state to another — every constraint/invariant still holds. ISOLATION: concurrent txns don't corrupt each other; the result is as if they ran in some serial order (the STRENGTH of that guarantee = the isolation level). DURABILITY: once COMMIT returns, the change survives a crash/power loss.
3. Split: the DB enforces the DECLARED constraints (PK/FK/CHECK/UNIQUE); the APP is responsible for business invariants unless you encode them. "Balances never negative" only holds if you write it as a `CHECK (balance >= 0)` or enforce it in code — otherwise consistency won't catch it.
4. A SAVEPOINT is a named marker INSIDE a txn. `ROLLBACK TO SAVEPOINT s` undoes work back to `s` WITHOUT aborting the whole txn (a partial rollback) — so you can retry one step of a multi-step txn while keeping the earlier steps. A full ROLLBACK discards the entire transaction.
5. Write the intended change to a sequential LOG and fsync it BEFORE touching the real data pages ("write-ahead"). The COMMIT is acknowledged only after the log fsync, which is why it survives a crash.
6. Recovery replays the log: REDO committed txns whose data pages hadn't been flushed yet (durability), and UNDO uncommitted txns whose pages leaked to disk (atomicity). The log is append-only sequential I/O, so it's fast.
7. WAL mode allows ONE writer plus N concurrent READERS (readers proceed on a consistent snapshot instead of being blocked by the writer). Postgres calls it the WAL; InnoDB has redo + undo logs — same principle.
8. The transfer is a debit then a credit. If the process died between the two UPDATEs with NO transaction, the $100 debit would land but the credit wouldn't — $100 vanishes. Atomicity guarantees both land or neither does, so that can never be observed.

## Isolation Levels & Read Anomalies
1. READ UNCOMMITTED → READ COMMITTED → REPEATABLE READ → SERIALIZABLE. Weaker = more concurrency + more anomalies; stronger = fewer anomalies + more blocking.
2. T1 reads a row that T2 has WRITTEN but NOT yet committed. If T2 rolls back, T1 read a value that never officially existed.
3. T1 reads a row; T2 UPDATEs that same row and commits; T1 reads it AGAIN and gets a DIFFERENT value. A specific row's VALUE changed mid-txn.
4. T1 runs a range/predicate query; T2 INSERTs a NEW row matching that predicate and commits; T1 re-runs the query and sees an extra ("phantom") row. The distinction: non-repeatable read = a single row's VALUE changes; phantom = the SET of rows matching a predicate changes (membership/count, not one row). That value-vs-set distinction is the most-asked follow-up.
5. READ UNCOMMITTED permits all three. READ COMMITTED prevents dirty (still permits non-repeatable + phantom). REPEATABLE READ also prevents non-repeatable (still permits phantom). SERIALIZABLE prevents all three.
6. Postgres default = READ COMMITTED. MySQL/InnoDB default = REPEATABLE READ.
7. Postgres "REPEATABLE READ" is actually SNAPSHOT ISOLATION (MVCC), and it ALSO prevents phantoms — stronger than the bare standard requires. True SERIALIZABLE adds SSI on top. (InnoDB's RR also blocks most phantoms via next-key locking.) Standards are a floor; engines exceed them.
8. Weaker = more concurrency but more anomalies you can observe; stronger = fewer anomalies but less concurrency and more blocking (and, in MVCC engines, more serialization-failure retries).

## Locking, Two-Phase Locking & Deadlocks
1. SHARED (S) is taken to READ — many txns can hold S on the same item. EXCLUSIVE (X) is taken to WRITE — only one holder, excludes all others. Matrix: S/S = compatible (ok); S/X, X/S, X/X = conflict (WAIT). S/S is the only compatible pair.
2. "Readers don't block readers; a writer blocks everyone; anyone blocks a writer."
3. ROW locks = maximal concurrency (two txns writing DIFFERENT rows don't conflict) but more locks to track — InnoDB/Postgres default. TABLE locks = cheap to manage but serialize the whole table (used for DDL, or when a query touches so many rows per-row locking is wasteful). Lock ESCALATION = promoting many row locks into one table lock. (SQLite locks the whole DATABASE for a write — the coarsest end.)
4. Each txn has two phases and NEVER re-acquires after releasing: (1) GROWING — only ACQUIRES locks; (2) SHRINKING — only RELEASES. This grow-then-shrink discipline yields a serializable schedule.
5. STRICT 2PL holds ALL locks until COMMIT/ABORT (no shrinking phase until the end). It also prevents CASCADING ABORTS — nobody reads your uncommitted, soon-to-be-rolled-back writes. Real engines use strict 2PL.
6. A deadlock is a CYCLE in the waits-for graph. Example: T1 holds X(A) and wants X(B); T2 holds X(B) and wants X(A). T1 waits-for T2 and T2 waits-for T1 → a cycle → neither can proceed.
7. Build a WAITS-FOR graph and look for a cycle (a periodic DFS). Break it by ABORTING a victim (the "deadlock victim," usually the txn with the least work done) and releasing its locks so the others proceed.
8. LOCK ORDERING — every txn acquires resources in one global order (A before B everywhere) so a cycle can't form — the single most reliable fix. Also TIMEOUTS (give up after T ms; can abort non-deadlocked txns), and timestamp schemes wait-die / wound-wait that forbid the cyclic wait.

## Optimistic vs Pessimistic Concurrency Control
1. Two clients read-modify-write the same row: T1 reads balance=100, T2 reads 100, both add 50, both write 150 — T2 clobbers T1 and one +50 is silently lost (correct answer is 200). That's a lost update.
2. "Assume conflict": lock the row up front. `BEGIN; SELECT ... FOR UPDATE` takes an X-lock so others WAIT; T2 blocks until T1 commits, then reads the fresh 150 and writes 200. The conflict is PREVENTED by serializing the writers. Cost: held locks, reduced concurrency, deadlock risk, and you must hold a txn open across the critical section.
3. "Assume no conflict": no locks. Remember the VERSION you read; at write time succeed ONLY if nobody changed it since. On 0 rows affected, someone else won → re-read and RETRY. The conflict is DETECTED at write time, not prevented.
4. Add a `version` column and compare-and-swap: `UPDATE accounts SET balance=?, version=version+1 WHERE id=? AND version=?`, then check `rowcount` — 1 row = success, 0 rows = version moved = conflict → re-read and retry.
5. PESSIMISTIC when: HIGH contention (conflicts common), retry is expensive/side-effecting, a long critical section you must guard, and you can hold a txn open. OPTIMISTIC when: LOW contention (conflicts rare), retry is cheap/idempotent, a short read-modify-write, and stateless services that can't hold a DB txn. In short: "prevent the conflict" vs "detect it and retry."
6. A stateless HTTP handler can't hold a DB transaction open across the request/response (or user think-time), so it can't take a lock and wait. The version-column CAS needs no held lock — you read, compute, and conditionally write in separate round trips, retrying on conflict.
7. Retries pile up — livelock/starvation as losers keep re-reading and re-failing. Cope with capped retries + backoff, or switch to pessimistic locking, or sidestep both with one atomic statement (`UPDATE ... SET stock = stock - 1 WHERE stock > 0`).
8. Strict 2PL (Day 16) is the pessimistic ENGINE-level implementation — lock and serialize. MVCC / SERIALIZABLE SNAPSHOT ISOLATION (SSI) is optimistic-flavored — let both run, detect the conflict at commit, and abort the loser (a serialization_failure the app retries). This day is the same decision expressed by the APPLICATION with an explicit version column.

## MVCC & Snapshot Isolation
1. Multi-Version Concurrency Control: instead of overwriting a row, a write creates a NEW VERSION; a reader sees the version committed as of its snapshot. It removes the reader-vs-writer fight — readers never block writers and writers never block readers.
2. Each logical row is a chain of versions. `xmin` = the txn id that CREATED the version; `xmax` = the txn id that DELETED/SUPERSEDED it (0 = still live). A write appends a new version and stamps the old one's xmax.
3. A version is visible to a snapshot `snap` iff its creator (`xmin`) is COMMITTED and `xmin <= snap` (created by/before my snapshot) AND it wasn't superseded — `xmax` is 0/uncommitted, OR `xmax > snap`. The reader picks the NEWEST version satisfying this.
4. Every txn runs against a consistent snapshot taken at its start. Using MVCC, SI prevents dirty reads, non-repeatable reads, and (in MVCC engines) phantoms — all WITHOUT read locks. It's Postgres "REPEATABLE READ" and InnoDB's default.
5. WRITE SKEW (Day 18) — SI is NOT fully serializable. Postgres "SERIALIZABLE" adds SSI on top to catch it.
6. Old versions no longer visible to ANY live snapshot become dead tuples — they waste space and slow scans ("bloat").
7. A background garbage collector reclaims versions no live snapshot can see: Postgres calls it VACUUM (autovacuum); InnoDB has a purge thread cleaning up old undo-log versions.
8. A long-running txn holds an OLD snapshot alive, so versions that old snapshot can still see cannot be reclaimed — GC is blocked and the table bloats. The classic "an idle-in-transaction connection bloated the table" incident.

## The Anomaly Grid & Write Skew
1. LOST UPDATE and WRITE SKEW. Full order knocked out as you strengthen: dirty < lost update < non-repeatable < phantom < write skew.
2. Two txns read the same row, each computes a new value from what it read, both write back — one silently overwrites the other (a read-modify-write race on a counter/balance). Fix at REPEATABLE READ (first-committer-wins), or `SELECT ... FOR UPDATE`, or an atomic `SET x = x + 1` — don't do the read-modify-write in app code.
3. Two txns read an OVERLAPPING set, each writes a DIFFERENT row, each write is legal given what THAT txn read, but TOGETHER they break an invariant. It's a read-write dependency cycle across different rows — no write-write conflict occurs.
4. Invariant: at least one doctor on call. Start: Alice + Bob both on call. T1 reads "2 on call" → safe to leave → sets Alice = off. T2 reads "2 on call" (same snapshot) → safe → sets Bob = off. Under SI both read the same snapshot, both writes touch DIFFERENT rows (no conflict), both commit → ZERO on call. Invariant violated, though neither txn was wrong in isolation.
5. SI only detects write-WRITE conflicts (two txns writing the SAME row). Write skew has each txn writing a DIFFERENT row, so there's no write-write conflict to catch — it's a read-write dependency cycle SI can't see.
6. SERIALIZABLE — Postgres SSI detects the read-write dependency cycle and aborts a txn; or take an explicit lock (`SELECT ... FOR UPDATE` on the read set) / materialize the conflict onto a shared row.
7. SNAPSHOT prevents phantoms too (one step stronger than the bare-standard REPEATABLE READ, which permits phantoms via open gaps), but SNAPSHOT STILL permits write skew — the one anomaly only SERIALIZABLE kills. (MVCC engines' "RR" is really SNAPSHOT; both grid rows are shown so you can speak to either.)
8. Default to your engine's default level and go UP only where an invariant demands it — stronger costs concurrency and adds serialization-failure retries. Read-modify-write on one row → prevent lost update (atomic increment / FOR UPDATE / RR). Invariant spanning MULTIPLE rows (on-call count, double-booking, cross-account overdraft) → SERIALIZABLE or an explicit lock; SI is not enough. Stable point-in-time reporting → SNAPSHOT/REPEATABLE READ.

## Distributed Transactions
1. PREPARE (voting): the coordinator asks each participant "can you commit?"; a participant answering YES must first make its changes DURABLE and keep its locks, surrendering the right to abort unilaterally. COMMIT (decision): if all voted YES, the coordinator writes a COMMIT record to its OWN log — that log write IS the decision, the instant the transaction is committed — then tells everyone to apply.
2. It blocks when the coordinator crashes AFTER collecting all YES votes but BEFORE the decision reaches anyone. A PREPARED participant can't abort (the coordinator may have decided commit) and can't commit (some peer may have voted NO), so it must WAIT holding its locks until the coordinator returns. Blocking your lock table is the cost.
3. Stuck participants gossip: if any LIVE peer already heard the phase-2 decision (or unilaterally aborted), it can relay it and unblock the rest. It fails when the coordinator and every participant that heard the decision are all down — then no live node knows the outcome and everyone genuinely stays blocked.
4. Only under a SYNCHRONOUS network with FAIL-STOP crashes and a perfect failure detector. A timed-out participant then infers safely: PRECOMMITTED means everyone voted yes → commit; only PREPARED means nobody pre-committed → abort.
5. Drop synchrony and a partition splits pre-committed participants from merely-prepared ones. Each side times out: the pre-committed side COMMITS, the prepared side ABORTS — the transaction both committed and aborted. That's an ATOMICITY (safety) violation, whereas blocking is only a liveness bug. A protocol that makes you WAIT beats one that makes you WRONG, and partitions are the one failure you're guaranteed to get.
6. Keep 2PC but stop running one coordinator: replicate its decision log through a consensus group (Paxos/Raft) so any replica can recover the outcome — Gray & Lamport's "Consensus on Transaction Commit," which is what Spanner does (2PC across shards, each shard AND the coordinator a Paxos group). A coordinator crash then costs a leader election (ms); losing quorum costs AVAILABILITY, never atomicity.
7. FLP (Fischer-Lynch-Paterson): on an asynchronous network, with even one crash-faulty process, no consensus protocol can guarantee it always terminates. Atomic commit IS consensus, so it can't dodge this — consensus-based commit keeps SAFETY always and gives up only LIVENESS, and only while a quorum is unreachable, while making the common case fast.
8. Break the long transaction into a sequence of LOCAL transactions T1..Tn, each with a semantic COMPENSATION C1..Cn; run forward, and on failure at Ti run C(i-1)..C1 backwards. It's ACD not ACID because there is NO ISOLATION — intermediate state (stock reserved for an unpaid order) is visible to others. You buy back isolation with COUNTERMEASURES: a semantic lock (an explicit PENDING status readers respect), commutative updates (`balance += x`), or reread-and-verify.
9. (1) Compensations must be IDEMPOTENT because retries are guaranteed — running one twice must equal running it once (use an idempotency key). (2) Order the steps so irreversible work (charge the card, send the email) goes LAST and retriable/reversible work first, because a compensation is semantic (you send an apology, you can't un-send the email) and one that permanently fails is an operator page, not a rollback.
10. Choreography (each service reacts to the previous one's event, no central component) for ~2-3 steps; ORCHESTRATION (a central coordinator drives each step) beyond that, so the flow lives in one readable/queryable place instead of everyone's event handlers. The boring pattern that usually beats 2PC: an OUTBOX — write your DB row and an outbox row in ONE local transaction and relay the event asynchronously; reach for it before any distributed atomic commit.
