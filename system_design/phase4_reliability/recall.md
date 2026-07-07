# Recall — Phase 4: Reliability

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track system_design/phase4_reliability`.

## Day 14 — CAP, PACELC & Consistency Models
- Q: Why is "pick two of C, A, P" wrong, and what is CAP actually forcing?
  A: Partitions aren't optional — the network WILL drop packets, so you don't
     "choose" P. CAP says that DURING a partition you must choose C (refuse/err,
     never lie) OR A (serve possibly-stale). Saying "pick two" fails the question.
- Q: What does PACELC add that CAP forgets?
  A: The Else (no-partition) case: even on a healthy network you trade Latency vs
     Consistency, because strong reads need coordination (quorum/leader/consensus)
     before answering. The consistency knob is ALWAYS costing you something.
- Q: Place DynamoDB and Spanner on the PACELC axes.
  A: DynamoDB/Cassandra = PA/EL (available under partition, low latency else).
     Spanner = PC/EC (consistent always, pays latency — TrueTime + Paxos).
- Q: What's the cheap, available consistency answer for a social/feed system, and why?
  A: Read-your-writes + monotonic reads (session guarantees). Users always see
     their own writes and never see an older value on a later read — no time
     travel — without paying for full linearizability. Money/inventory need
     strong; likes/views/presence tolerate eventual.

## Day 15 — Consensus, Replication & Quorums
- Q: State the quorum inequality and derive WHY it guarantees a fresh read.
  A: R + W > N. A write touched W replicas, a read touched R; if R+W>N they must
     share ≥1 replica (pigeonhole), and that replica holds the newest version, so
     the read (picking highest version) sees the latest write.
- Q: What does R+W ≤ N allow, and give a fast-but-stale config?
  A: The read and write sets can be DISJOINT → the read misses the newest write
     (stale). Example: N=3, W=1, R=1 (R+W=2 ≤ 3) — fast writes and reads, may be
     stale. Balanced default is W=R=majority = floor(N/2)+1.
- Q: How is read-your-writes just the quorum inequality restated?
  A: It's R+W>N for the SAME coordinator: your write hit W replicas, your later
     R-read is guaranteed to include one of them, so you see your own write. That's
     the concrete mechanism behind the Day 14 session guarantee.
- Q: What's the unifying idea behind leaderless reads AND Raft's split-brain safety?
  A: "Majorities always overlap": 2×(floor(N/2)+1) > N. It powers R+W>N reads and
     means a new Raft leader (majority vote) always overlaps the previous commit
     (majority replication) — no committed entry lost, two leaders impossible.
- Q: What does R+W>N NOT give you, by itself?
  A: Linearizability. It only bounds STALENESS — concurrent writes, last-write-wins
     clock skew, and read-repair still bite. Saying so is the senior signal.

## Day 16 — Fault Tolerance: Timeouts, Retries, Circuit Breakers, Bulkheads
- Q: What is the cascade you're defending against, and the #1 cause?
  A: A slow dependency makes callers block, exhausting their threads/connections,
     so the CALLER goes down too — the failure cascades. Missing timeouts are the
     #1 cause; every remote call needs a deadline (set from the dependency's p99).
- Q: Why is pure exponential backoff dangerous, and what fixes it?
  A: It SYNCHRONIZES clients — 1000 callers that failed at t=0 all retry at t=b,
     then 2b (a retry storm). Full jitter = uniform(0, backoff) spreads them into
     a smooth trickle. In the demo: spread 0 (all at t=8) vs ~8s with jitter.
- Q: Name the three circuit-breaker states and every transition.
  A: CLOSED (pass, count consecutive failures) → OPEN at threshold (fail fast for
     a cooldown, don't even call) → HALF_OPEN after cooldown (probe): enough
     successes → CLOSED, any failure → OPEN again (reset cooldown).
- Q: What does a bulkhead isolate, and what does graceful degradation trade?
  A: Bulkhead = a per-dependency resource pool, so a hung dependency exhausts only
     ITS quota, not all the caller's threads (watertight compartments). Graceful
     degradation returns a degraded-but-useful response (stale cache, generic
     module) instead of a 500 when a dependency is down.
- Q: When is a retry safe vs dangerous?
  A: Safe only on IDEMPOTENT/retryable failures (timeout, 503, connection reset) —
     never a 400/409. And retries WITHOUT a breaker + backoff + jitter AMPLIFY an
     outage. Layer them, don't just "add retries".

## Day 17 — Data Integrity Across Services: 2PC, Saga, Outbox, Idempotency
- Q: Why is 2PC avoided across microservices?
  A: It BLOCKS: participants hold locks between prepare and commit, and a
     coordinator crash leaves them in-doubt (can't unilaterally commit/abort).
     It's synchronous (latency = slowest participant). Fine inside one DB, not
     across service boundaries.
- Q: What is a saga, and how does it differ from a rollback?
  A: A chain of LOCAL transactions, each committing its own DB immediately; a later
     failure runs COMPENSATING transactions in REVERSE order. Compensations aren't
     rollbacks — the data was really committed, so a "refund" is a NEW offsetting
     transaction (you can't un-send an email, only apologize).
- Q: What problem does the outbox pattern solve, and how?
  A: The dual-write problem: no transaction spans DB + broker, so a crash between
     them loses an event or emits a phantom. Fix: write the business row AND an
     outbox row in ONE local txn; a relay publishes committed outbox rows
     at-least-once. Both-or-neither.
- Q: State the exactly-once recipe in one line.
  A: Exactly-once EFFECT = at-least-once DELIVERY + idempotent handler
     (idempotency key → stored result on retry). "Exactly-once delivery" on the
     wire is a myth; don't claim it.
- Q: Orchestration vs choreography for saga coordination — the tradeoff.
  A: Orchestration = a central brain drives steps + compensation; flow is explicit
     and monitorable, but you build/scale the orchestrator. Choreography =
     event-driven, decoupled, but the flow is implicit and hard to follow as steps
     grow.

## Day 17b — Change Data Capture (CDC)
- Q: What is the dual-write problem, and why can't retries fix it?
  A: db.update() then broker.publish() with no transaction across them: a crash
     between diverges the stores permanently (changed DB, no event — or a phantom
     event). Retries can't save you — the process can die at the worst moment
     every time.
- Q: How does log-based CDC remove the second write?
  A: The DB already writes an ordered commit log with monotonic LSNs (Postgres
     WAL, MySQL binlog, Mongo oplog). A connector (Debezium) tails it as a
     replication client and emits one ordered event per row change. The capture IS
     the DB's own log, so nothing can diverge.
- Q: Why does CDC beat polling (SELECT ... WHERE updated_at > x)?
  A: Polling misses intermediate states (two updates between polls collapse to
     one), can't see DELETEs (row is gone), and loads the primary. CDC captures
     EVERY change, in commit order, including deletes, off the log the DB writes
     anyway.
- Q: CDC delivery is at-least-once — what must consumers do, and why is state still correct?
  A: On crash the reader resumes from its last committed offset, so recent events
     may be REDELIVERED. Consumers apply IDEMPOTENTLY — track last-applied LSN per
     key (or upsert) and drop lsn ≤ applied. At-least-once + idempotent apply =
     effectively-once EFFECT; no change is ever lost.
