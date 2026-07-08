# Pop Quiz — System Design, Phase 4 (Reliability)

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech cap`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## CAP & PACELC — `day_14_cap_pacelc.py`
1. State CAP correctly. Why is "pick two of three" a wrong answer?
2. During a partition, what exactly are the two choices, and what does each node do?
3. What does PACELC add that CAP leaves out, and why does the "else" branch exist even on a healthy network?
4. Give the PACELC labels for DynamoDB/Cassandra and for Spanner, and say what each is trading.
5. Define linearizable (strong) consistency and eventual consistency — the two ends of the ladder.
6. What are read-your-writes and monotonic reads, and why are they the "senior answer" for feeds/social?
7. What does it mean that DynamoDB/Cassandra/Mongo are "tunable," and why does the table show only a default?
8. What's the design-answer pattern for splitting a system across CP and AP?

## Consensus & Quorums — `day_15_consensus_quorums.py`
1. State the quorum inequality and DERIVE why it prevents a stale read.
2. What happens when R + W <= N? Give a concrete (N,R,W) example of each side.
3. Name the three common quorum tunings (W=N/R=1, W=1/R=N, W=R=majority) and what each optimizes.
4. How does read-your-writes fall out of quorums for the same coordinator?
5. Leader-based vs leaderless replication — the difference and an example of each.
6. Sketch Raft: what are terms, leader election, and log replication (when is an entry committed)?
7. Why is split-brain impossible in Raft — the one-line principle that also powers quorum reads?
8. The interview caveat: does R + W > N give you linearizability? What still bites?

## Fault Tolerance — `day_16_fault_tolerance.py`
1. What is a cascading failure, and how does a slow dependency take down its caller?
2. Why is a timeout on every remote call the #1 defense, and how do you set it?
3. Retries: which failures may you retry, and why is a bare retry dangerous?
4. What is a retry storm / thundering herd, and how does jitter fix it (what is "full jitter")?
5. Name the three circuit-breaker states and every transition between them.
6. What does a circuit breaker buy you that retries + backoff don't?
7. What is a bulkhead and what failure does it contain?
8. What is graceful degradation — give a concrete example.
9. What's the "add retries and stop" gotcha, and what's the full layered answer?

## Data Integrity & Saga — `day_17_data_integrity_saga.py`
1. Why is there no cross-service ACID transaction, and what problem does that create?
2. Explain 2PC and why it BLOCKS. When is it acceptable?
3. What is a saga, and how is a compensation different from a rollback?
4. Orchestration vs choreography — the trade-off?
5. If step 3 of reserve->charge->ship fails, what runs, and in what order?
6. What is the outbox pattern and exactly which problem does it solve?
7. Why is "exactly-once delivery" a myth, and what's the real recipe?
8. What is an idempotency key and how does Stripe use it?

## Change Data Capture (CDC) — `day_17b_change_data_capture.py`
1. What is the dual-write problem, and why can't retries fix it?
2. What is log-based CDC, and why does it make the dual-write problem disappear "by construction"?
3. Which log does each of Postgres/MySQL/Mongo expose, and what tails it?
4. CDC vs polling (`SELECT ... WHERE updated_at > x`) — what does polling miss?
5. What delivery guarantee does CDC give, and what must consumers therefore do?
6. How does a consumer apply events idempotently, and what makes a redelivered event a no-op?
7. How does a CDC reader resume after a crash without losing a change?
8. Name the main CDC use cases, and how does CDC relate to the outbox pattern?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## CAP & PACELC
1. CAP is about what happens DURING a network PARTITION: when nodes can't talk, you must choose between C (linearizability — every read sees the latest write or errors) and A (every live node answers, possibly stale). "Pick two of three" is wrong because P isn't a choice — partitions are a fact of networks; you only choose C vs A *when* a partition occurs.
2. A node cut off from the latest write either REFUSES to answer — choose C, sacrifice A (never lies, may error) — or ANSWERS WITH STALE DATA — choose A, sacrifice C (always answers, may lie). You can't have both while partitioned.
3. PACELC adds the common (non-partitioned) case: IF Partition -> A vs C (the CAP part); ELSE -> Latency vs Consistency. Even on a healthy network, strong consistency requires coordination (quorum / leader round-trip / consensus) before answering, which costs latency; relax it and you answer from the nearest replica immediately.
4. DynamoDB/Cassandra = PA/EL (available under partition, low latency otherwise — serve from nearest replica). Spanner = PC/EC (consistent always) — it pays latency for global linearizability via TrueTime + Paxos. The trade is availability/latency vs a single up-to-date view.
5. Strong/linearizable: reads see the latest write as if one copy existed — the gold standard, expensive (needs coordination). Eventual: if writes stop, replicas eventually converge, but it says NOTHING about what you read in the meantime — the weakest useful model, cheapest and most available.
6. Read-your-writes (a session guarantee): a client always sees its OWN prior writes even if others lag ("I posted it — where is it?"). Monotonic reads: once you've seen a value you never see an OLDER one later (no time travel within a session). Together they're cheap and available yet give good UX for feeds/social — users never see their own write vanish or go backwards — without paying for full linearizability.
7. Tunable = you can pick the consistency per operation (e.g. DynamoDB strongly-consistent reads, Mongo `w:majority`). The table shows the COMMON DEFAULT because the same store can sit on either side depending on how you configure a given read/write.
8. Split the system: money/inventory need CP/linearizable (double-spend is fatal); likes, view counts, feeds, presence tolerate AP/eventual. Naming which parts are which — and WHY — is the senior signal.

## Consensus & Quorums
1. R + W > N. With N replicas, a write is acked by W and a read gathers R; if R + W > N then by pigeonhole the read set and write set share at least one replica, and that replica holds the newest version (the read picks the highest version it sees) — so the read can't miss the write.
2. If R + W <= N the read and write sets can be DISJOINT, so a read may miss the newest write -> stale read. Overlap: N=3, W=2, R=2 (R+W=4>3, fresh). No overlap: N=3, W=1, R=1 (R+W=2<=3, fast but may be stale).
3. W=N, R=1: fast reads, slow/fragile writes (every replica must ack). W=1, R=N: fast writes, slow reads. W=R=majority (floor(N/2)+1): balanced default — and W>N/2 also makes writes totally ordered by version so there's a single "latest" to return.
4. It's R + W > N applied to the SAME coordinator: your write hit W replicas, and your later R-read is guaranteed to include at least one of them — so you always see your own latest write. That's the concrete mechanism behind the session guarantee.
5. Leader-based (single-leader): all writes go through one leader that orders them and ships a replication log to followers; reads go to followers (may be stale) or the leader (fresh, bottleneck). E.g. Postgres/MySQL replication, Kafka, Raft. Leaderless (Dynamo-style): the client/coordinator writes to several replicas and reads from several, quorums reconcile. E.g. Cassandra, DynamoDB, Riak.
6. TERMS = logical time; each term has at most one leader and the number only grows (a stale leader is spotted by its old term). LEADER ELECTION: a follower that hears no heartbeat times out (randomized, to avoid split votes), becomes a candidate, bumps the term, requests votes (one vote per node per term); a MAJORITY makes it leader. LOG REPLICATION: clients talk to the leader, which appends and replicates; an entry is COMMITTED once a MAJORITY have it, then it's applied to the state machine.
7. "Majorities always overlap": 2*(floor(N/2)+1) > N, so two majorities of the same cluster must share a node. Two leaders would each need a majority -> impossible; and a new leader's majority overlaps the previous commit's majority, so no committed entry is lost. Same idea powers R+W>N.
8. No — R + W > N only bounds STALENESS; it is NOT linearizability by itself. Concurrent writes, last-write-wins clock skew, and read-repair still bite. Saying that (and picking per-operation quorums for the consistency each op needs) is the senior signal.

## Fault Tolerance
1. A downstream slows down; callers block on it, threads/connections pile up, the caller runs out of workers, and now the CALLER is down too — the failure CASCADED. Then everyone retries at once and hammers the recovering dependency back down (retry storm).
2. Without a deadline a hung dependency holds your resources hostage indefinitely — no timeout is the #1 cause of cascading failure. Set it from the dependency's p99, not a guess.
3. Retry only IDEMPOTENT / retryable failures (timeouts, 503, connection reset) — never a 400/409 (a duplicate charge or a permanent error). A bare retry is dangerous because retries WITHOUT backoff/jitter/a breaker amplify an outage — you add load to an already-struggling dependency.
4. If 1000 callers fail at t=0 and back off purely exponentially, they ALL retry at t=b, again at t=2b — a synchronized spike (thundering herd). Jitter randomizes each delay; "full jitter" picks uniform(0, backoff), spreading retries across the window so the dependency sees a smooth trickle, not a spike.
5. CLOSED (normal; pass calls, count consecutive failures) --at fail_threshold--> OPEN (fail fast, don't even call, for a cooldown) --cooldown elapsed--> HALF_OPEN (allow limited trial calls) --enough successes--> CLOSED, or --any probe fails--> OPEN again (reset cooldown).
6. Retries + backoff help TRANSIENT blips but HURT a hard-down dependency (you just add load). A breaker detects "clearly down" and FAILS FAST for a cooldown, giving the dependency room to recover instead of being hammered.
7. A bulkhead gives each dependency its OWN resource pool (threads/connections/concurrency limit), like a ship's watertight compartments. If dependency X hangs it can exhaust only X's pool — calls to Y still have capacity. It contains the blast radius so one slow dependency can't consume ALL the caller's workers.
8. Return a DEGRADED-but-useful response instead of an error when a dependency is down: serve stale cache, show a generic module instead of the personalized one, drop the recommendation carousel but still render the page. E.g. personalization breaker OPEN -> serve `home[generic]` instead of a 500.
9. The gotcha: candidates say "add retries" and stop — retries alone amplify an outage. The full layered answer: TIMEOUT (bound the wait) -> bounded RETRIES with exponential backoff + JITTER -> CIRCUIT BREAKER (fail fast when hard-down) -> BULKHEAD (contain blast radius) -> graceful DEGRADATION (downgrade the UX). Name the layers.

## Data Integrity & Saga
1. A single ACID transaction needs ONE database; across services you have N databases and no shared transaction manager you'd want in the hot path. So you need a protocol to keep N stores consistent without a distributed lock — the order-must-reserve-inventory-charge-card-schedule-shipping problem.
2. A coordinator asks every participant to PREPARE (do the work, lock rows, vote yes/no); if all vote yes it says COMMIT, any no -> ABORT everywhere. It gives atomicity BUT blocks: between prepare and commit participants hold LOCKS, and if the coordinator crashes after everyone voted yes they're stuck in-doubt (can't unilaterally commit or abort). Also latency = the slowest participant. Acceptable INSIDE one database / a tightly-coupled cluster, not across service boundaries.
3. A saga is a sequence of LOCAL transactions, one per service, each committing its own DB immediately (no held locks); if a later step fails, COMPENSATING transactions semantically undo the earlier ones in reverse order. A compensation is NOT a rollback — the data was really committed and maybe seen; a "refund" is a NEW offsetting transaction (you can't un-send an email, so you send an apology). Trades atomicity for eventual consistency.
4. Choreography: no central brain — each service listens for events and emits the next; decentralized and loosely coupled, but the flow is implicit and hard to follow as steps grow. Orchestration: a central orchestrator tells each service what to do and drives compensation; the flow is explicit and monitorable but you must build and scale the orchestrator. Orchestration scales better to many steps / complex compensation.
5. The saga runs compensations for the steps that DID commit, in REVERSE order: RefundCard (compensate charge) then ReleaseInventory (compensate reserve); shipping never happened so there's nothing to cancel. It ends in a consistent state without fully committing.
6. A step must both change its DB AND publish an event, but there's no transaction across DB + broker (crash between them = lost event or phantom event). The outbox: in the SAME local DB transaction, write the business row AND an "outbox" row; a separate relay reads committed outbox rows and publishes them at-least-once. DB write and event are now atomic (both or neither).
7. Networks force at-most-once (may lose) or at-least-once (may DUPLICATE); you almost always pick at-least-once (retry until acked), so duplicates WILL happen. The real recipe: at-least-once delivery + idempotent handlers = exactly-once EFFECT. There's no magic exactly-once delivery.
8. A client-supplied unique id per logical operation; the server records "processed key K -> result R" and a retry with the same K returns the stored result instead of re-doing the work. Stripe's `Idempotency-Key` header makes "charge $10" safe to retry — the at-least-once retry can't double-charge.

## Change Data Capture (CDC)
1. `db.update()` then `broker.publish()` with no transaction across them: a crash BETWEEN the two diverges the stores permanently — crash after the DB write means the change happened but nobody was told; publish-then-DB-fail means a phantom event for a change that never committed. Retries can't fix it because the process can die at the worst moment every time.
2. The database ALREADY writes an ordered, append-only commit log (with monotonic LSNs) for its own recovery/replication. A CDC connector tails that log as a replication client and emits one ordered event per row change. Because the capture IS the DB's own committed log, there is no SECOND write to diverge — the dual-write problem is gone by construction, with zero application change.
3. Postgres: the WAL (via logical replication slots). MySQL: the binlog (row-based). MongoDB: the oplog. Debezium is the de-facto open-source connector that tails them and emits ordered change events (typically into Kafka).
4. Polling MISSES intermediate states (two updates between polls collapse to one), can't see DELETEs (the row is gone), adds query load to the primary, and trades latency for query cost. CDC captures EVERY change, in commit order, including deletes, off the log the DB writes anyway.
5. Delivery is AT-LEAST-ONCE: after a crash the reader resumes from its last COMMITTED offset, so the last few events may be REDELIVERED (never lost, but possibly seen twice). Therefore consumers must APPLY IDEMPOTENTLY.
6. Track the highest LSN applied PER KEY (or make the write naturally idempotent — an upsert) and DROP any event whose lsn <= the one already applied. A redelivered event is then a no-op. That turns at-least-once into an effectively-once EFFECT (at-least-once delivery + idempotent handler).
7. It commits its offset only AFTER a batch is delivered. If it crashes before committing, on resume it re-reads from the last committed offset -> at-least-once redelivery of the uncommitted tail. No change is lost; idempotent apply drops the duplicates.
8. Cache invalidation, search-index sync (DB -> Elasticsearch), data-lake/warehouse ingestion (DB -> S3/Snowflake), cross-region replication, and event-driven microservices (a service reacts to another's row changes without a shared DB). CDC is the industrial generalization of the outbox pattern — same at-least-once + idempotent guarantee, but zero application change (it tails the log the DB writes anyway).
