# Pop Quiz — Python Concurrency, Week 8: Distributed

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech distributed_locking`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Distributed Concepts (CAP, Idempotency, Delivery) — `day_65_distributed_concepts.py`
1. State the CAP theorem, and why is the real-world choice CP vs AP (not CA)?
2. Distinguish consistency from availability in CAP terms; give a trading example of each choice.
3. What is a network partition, and how does it differ from a node crash?
4. What is idempotency? Give an idempotent vs non-idempotent example and why it matters for retries.
5. How do idempotency keys plus deduplication give safe at-least-once delivery?
6. The three delivery semantics: behaviour, duplicates, loss — and a use case for each.
7. What is quorum voting, and how does it prevent split-brain? (Use a 5-node example.)
8. Why is exactly-once an application-level guarantee, not a network property?

## CAP, Consistency Models & CRDTs — `day_66_cap_and_consistency.py`
1. Name the consistency models from strongest to weakest, with a one-line guarantee each.
2. Strong (linearizability) vs sequential consistency — the difference?
3. What is causal consistency, and what mechanism enforces it?
4. What is a vector clock — how do you merge and compare two, and when are events concurrent?
5. When do you actually need vector clocks?
6. What is a CRDT, and what are its two families?
7. Walk a G-Counter: increment rule, value, merge — why does it always converge?
8. Give real CP and AP system examples, and one line on what "CA" really means.

## Real Networking (Sockets, Framing, Failures) — `day_67_real_networking.py`
1. What does TCP guarantee and NOT guarantee, and why do you need message framing?
2. Name three framing approaches; which does the lesson use, and how does the receiver decode it?
3. Why can `recv()` return fewer bytes than requested, and how do you handle it?
4. Name the real failure modes; which one is "normal, not an error"?
5. Why is `settimeout()` essential on every socket?
6. Which failure is the hardest to handle in distributed systems, and why?
7. What is RPC in essence, and what do frameworks like gRPC add on top?
8. Why doesn't one-thread-per-client scale, and what's the alternative?

## Distributed Locking (SETNX, TTL, Fencing) — `day_68_distributed_locking.py`
1. Why aren't local (threading) locks enough across machines?
2. How does the SETNX pattern provide mutual exclusion?
3. Why does a distributed lock need a TTL, and what's the danger if the TTL is too short?
4. What is a fencing token, and how does it protect the resource from a stale lock holder?
5. Why must lock release check owner identity, and why must compare-and-delete be atomic?
6. Which retry strategy is preferred, and why?
7. Walk the "two clients in the critical section" scenario and how fencing rescues it.
8. What store primitives does the whole scheme rely on?

## Leader Election (Bully & Raft) — `day_69_leader_election.py`
1. Why do you need leader election, and what two failure modes does it prevent?
2. How does the Bully algorithm work, and who wins?
3. What are the three Raft node states and the transitions between them?
4. What are Raft terms, and what are the vote-granting rules?
5. How does Raft handle split votes?
6. How do heartbeats provide failure detection?
7. Why is a majority quorum required to win, and how does that stop two leaders?
8. Bully vs Raft: compare on determinism, fault tolerance, partitions, and message overhead.

## Raft Consensus Internals — `day_69b_raft_internals.py`
1. What two subproblems does Raft decompose consensus into?
2. What does the AppendEntries consistency check (prevLogIndex/prevLogTerm) guarantee, and what does a follower do on a mismatch?
3. When does the leader advance commitIndex, and why the current-term restriction (Figure 8)?
4. Leader crashes mid-replication — how is a committed entry guaranteed to survive?
5. How does Raft prevent split-brain (two mechanisms)?
6. Why is the election timeout randomized?
7. How does Raft stop a candidate with a stale log from winning?
8. What happens when a follower falls so far behind the leader compacted the entries?
9. Raft vs Paxos — why do most systems choose Raft?

## Saga Pattern (Distributed Transactions) — `day_70_saga_pattern.py`
1. What problem does the saga pattern solve, and what is a saga?
2. What is a compensating action, and why is it a "semantic reverse" not an undo?
3. Orchestration vs choreography?
4. Saga vs two-phase commit (2PC) — the trade-off?
5. Why must compensations be idempotent, and what do you do if a compensation itself fails?
6. In what order are completed steps compensated on failure?
7. What is the saga state machine, and what triggers its transitions?
8. What concurrency concerns arise when many sagas run at once, and the mitigations?

## Distributed Task Queue — `day_71_distributed_task_queue.py`
1. What are the four core components of a distributed task queue?
2. What does the broker decouple, and what plays that role in production?
3. How does retry-with-backoff work, and why cap the retries?
4. What is a dead letter queue, and why do you need one?
5. What are task chains (pipelines) for?
6. How does a priority queue change processing order?
7. Walk the worker loop (pull → execute → report/retry/DLQ).
8. What is a result store for?

## Event-Driven Architecture & Message Queues — `day_72_event_driven_architecture.py`
1. How does EDA differ from request-response, and what are its four benefits?
2. Pub/sub vs competing consumers — the delivery difference and a use case for each?
3. What is partitioned (Kafka-style) consumption, and what ordering does it guarantee?
4. How does a partition key route messages, and why does same-key→same-partition matter?
5. The ordering spectrum: total vs per-key vs none — the throughput/parallelism trade-off?
6. What is a dead letter queue in the EDA context?
7. How does Kafka combine pub/sub AND competing consumers via consumer groups?
8. Compare Kafka, RabbitMQ, Redis Streams, and SQS on one distinguishing property each.

## Order Matching Engine — `day_73_order_matching_engine.py`
1. What is an order matching engine, and when does a trade occur?
2. Explain price-time priority.
3. What data structures back the order book?
4. What are the concurrency requirements of a matching engine?
5. Why one-thread-per-symbol (LMAX style), and why is matching sequential within a symbol but parallel across symbols?
6. Walk an aggressive order that crosses the spread.
7. What is deterministic replay, how is it achieved, and why does it matter?
8. What HFT optimizations close the gap from Python's ~10-100x overhead to C++ ~1-5 µs/order?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Distributed Concepts (CAP, Idempotency, Delivery)
1. A distributed data store can provide at most TWO of Consistency (every read
   returns the most recent write), Availability (every request gets a
   non-error response), and Partition-tolerance (survives network splits).
   Partitions WILL happen (cut cables, failed switches), so P is
   non-negotiable — the real choice during a partition is CP (reject requests
   to stay consistent) vs AP (serve possibly-stale data to stay available).
   CA effectively means a single non-distributed node.
2. Consistency = all nodes agree on the same latest value at the same time.
   Availability = every request gets a (possibly stale) non-error response.
   During a partition you must pick. In trading, order-book state is CP (you
   can never have two nodes disagreeing on whether a fill happened); market
   data can be AP (a microsecond-stale quote beats no quote).
3. A partition is when communication between groups of nodes is broken while
   the nodes themselves stay ALIVE and keep serving local clients — they just
   can't coordinate. A crash is a node going down entirely. The partition is
   nastier: both sides are live and can diverge, and must reconcile on heal.
4. Idempotent = doing it N times equals doing it once. `set(balance, 100)` is
   idempotent (1x or 5x → 100); `increment(balance, 10)` is not (5x → +50). It
   matters because networks lose/duplicate messages: if a client times out and
   retries, the server may receive the request twice — idempotent operations
   make that safe.
5. The client attaches a unique request ID to each logical operation; the
   server records processed IDs and their results. On a retry with the same
   ID, the server skips re-executing and returns the cached result. So even
   with at-least-once (retry-until-ack) delivery, side effects happen exactly
   once.
6. At-most-once: fire-and-forget, no retry — no duplicates but may LOSE
   messages (metrics, logging). At-least-once: retry until acked — never loses
   but may DUPLICATE (payments, paired with idempotency). Exactly-once:
   at-least-once + dedup at the receiver — no loss, no duplicates (bank
   transfers, inventory).
7. Each write requires a majority (> N/2) of nodes to agree. On a partition,
   only the side holding a quorum may accept writes; the minority side rejects
   them, so the two sides can't both advance and diverge. Example: 5 nodes,
   quorum = 3. A 3-2 split lets the 3-side write and blocks the 2-side; a
   2-2-1 split lets NO side write.
8. The network can't give it — packets are lost and duplicated. Exactly-once
   is achieved at the APPLICATION level by combining at-least-once delivery
   (retries so nothing is lost) with idempotent processing / dedup (so
   duplicates have no effect). It's a property of your handler, not the wire.

## CAP, Consistency Models & CRDTs
1. Strong/linearizable (every read returns the latest write, single global
   real-time order) > Sequential (some total order consistent with each
   thread's program order, but not necessarily real-time) > Causal (causally
   related ops seen in the same order everywhere; concurrent ops may differ) >
   Eventual (replicas converge if updates stop; no ordering during
   convergence).
2. Linearizable: operations respect REAL-TIME order — if write W finishes
   before read R starts, R must see W, and all nodes agree on one global
   order. Sequential: there's some consistent total order matching each
   thread's own program order, but two clients may disagree about which of two
   writes happened "first" in wall-clock time.
3. Operations that are causally related (one could have influenced the other)
   are seen in the same order by all nodes; concurrent/unrelated operations
   may be seen in different orders on different nodes. It's enforced with
   vector clocks (or similar) that track happens-before across nodes.
4. An array of counters, one per node. On a local event a node increments its
   own entry; on send it attaches the whole vector; on receive it merges by
   taking the element-wise MAX, then increments its own entry. Compare: VC1 <
   VC2 iff every entry of VC1 ≤ VC2 and they differ (VC1 causally before VC2).
   If NEITHER dominates the other, the events are CONCURRENT.
5. When you run eventual/AP consistency but must DETECT conflicts — e.g. two
   users editing the same document on different replicas. A single Lamport
   counter can't tell "concurrent" from "ordered"; the vector clock can,
   letting you flag conflicts for resolution.
6. A Conflict-free Replicated Data Type: a structure designed so replicas
   update independently and always merge without conflict. Two families:
   state-based (CvRDT — replicas ship full state, merged by a join), and
   operation-based (CmRDT — replicas ship operations that must be
   commutative).
7. Each node has its own slot in a vector and increments only its OWN slot;
   the value is the SUM of all slots; merge is element-wise MAX. Because merge
   is commutative, associative, and idempotent, any order/number of merges
   yields the same result — replicas always converge (e.g. {X:5},{Y:7},{Z:5}
   → total 17 after full merge, and re-merging changes nothing).
8. CP (reject during partitions, never stale): ZooKeeper, etcd, HBase, Spanner.
   AP (always available, may be stale): Cassandra, DynamoDB (eventual mode),
   CouchDB, Riak. "CA" is really just a single-node database — not meaningfully
   distributed, since it can't tolerate a partition at all.

## Real Networking (Sockets, Framing, Failures)
1. TCP gives a reliable, ordered BYTE STREAM (via a 3-way handshake) but NOT
   message boundaries. Send "hello" then "world" and the receiver may get
   "helloworld" in one recv or "hel"/"loworld" in two. So you must define your
   own framing to know where each message ends.
2. (a) Length-prefixed — send a 4-byte big-endian length, then the payload
   (what the lesson uses: read exactly 4 bytes, unpack the length, read
   exactly that many payload bytes). (b) Delimiter-based — mark ends with `\n`
   or `\0` (payload can't contain the delimiter). (c) Fixed-size — every
   message is exactly N bytes.
3. TCP is a byte stream, so one `recv()` returns whatever bytes have arrived so
   far — often fewer than you asked for (or more, coalesced). This is normal.
   Handle it by looping (`_recv_exact`): keep calling recv until you've
   accumulated the exact byte count you need.
4. ConnectionRefusedError (nobody listening), socket.timeout (peer alive but
   too slow), ConnectionResetError (peer crashed mid-connection), partial recv
   (fewer bytes than expected), BrokenPipeError (writing to a closed
   connection). PARTIAL RECV is normal — not an error — and must be looped
   over.
5. Without a timeout, a `recv()` on a dead-but-unclosed connection blocks
   FOREVER, wedging that thread. `settimeout()` bounds every socket wait so
   you can detect an unresponsive peer, retry, or fail cleanly.
6. socket.timeout — the peer is ALIVE but UNRESPONSIVE. A refused/reset
   connection is unambiguous, but a silent peer could be slow, overloaded, or
   dead, and you can't tell which; you must guess a timeout and decide whether
   to retry (risking duplication) or give up.
7. RPC is just request-response messages over a socket: send a method name +
   arguments, get back a result or error — turning a network round-trip into
   what looks like a local function call. Frameworks like gRPC/Thrift add
   schema validation, code generation, and an efficient transport (HTTP/2),
   but the core is the same.
8. One-thread-per-client uses a full OS thread (stack + scheduler overhead)
   per connection and stops scaling past ~1000 clients (the C10K problem). The
   alternative is event-driven / async I/O (asyncio, epoll/kqueue) that
   multiplexes many connections on a few threads.

## Distributed Locking (SETNX, TTL, Fencing)
1. Each process has its OWN in-memory lock object; they know nothing about each
   other. Both "acquire" their local lock and both proceed to clobber the
   shared resource. You need a CENTRAL lock (Redis/etcd/ZooKeeper) visible to
   all participants.
2. SETNX ("set if not exists") atomically creates the lock key only if it
   doesn't already exist. Even if thousands race, exactly ONE succeeds
   (creates the key); everyone else sees it exists and must wait/retry. The
   winner does the work and deletes the key to release.
3. If the holder crashes before releasing, the key lives forever and everyone
   deadlocks — so every lock carries a TTL so it auto-expires. Danger: if the
   TTL is too short, it expires while the holder is still working, a second
   client grabs the lock, and BOTH run in the critical section.
4. A monotonically increasing integer handed out on each successful
   acquisition. The protected resource records the highest token it has
   accepted and REJECTS any write carrying a smaller token. So a slow client
   whose lock expired (older token) can't overwrite a newer client's data even
   if both briefly "hold" the lock.
5. Because a stale holder could otherwise delete a lock now owned by someone
   else: store the owner ID in the lock value and only delete if it matches
   (compare-and-delete). That compare-and-delete must itself be atomic, or a
   race between the GET and the DEL lets you delete the wrong owner's lock.
6. Exponential backoff with jitter. Spinning wastes CPU and creates a
   thundering herd; fixed backoff wakes all waiters in lockstep. Exponential
   backoff (e.g. wait ~2^attempt + random jitter) spreads retries across time,
   cutting contention on the lock store.
7. Client A gets the lock (token 34) with a short TTL and does slow work; the
   TTL expires; Client B acquires it (token 35) and writes (resource records
   last_token=35). Now A wakes, still thinks it holds the lock, and writes with
   token 34 — but 34 < 35, so the resource REJECTS it. B's newer data is
   preserved.
8. Atomic set-if-not-exists (SETNX) to win the race, TTL/expiry to auto-release
   on crash, and atomic compare-and-delete (owner-checked) for safe release —
   plus a monotonic counter to issue fencing tokens. The store must provide
   these atomically for the lock to be safe.

## Leader Election (Bully & Raft)
1. Many tasks need exactly one coordinator: serializing writes, assigning
   work/partitions, making authoritative decisions during splits. Without
   reliable election you get either NO leader (system stalls, no progress) or
   TWO leaders (split-brain, conflicting decisions). In HFT the primary
   matching engine must be unambiguous or the book gets corrupted.
2. Garcia-Molina's Bully: the highest-ID alive node always wins. A node that
   detects the leader is down sends ELECTION to all higher-ID nodes; if any
   higher node replies OK it backs off and that node takes over the election;
   when no higher node responds, the node declares itself COORDINATOR and
   broadcasts it.
3. FOLLOWER (passively waits for heartbeats), CANDIDATE (seeks votes), LEADER
   (sends heartbeats, coordinates). Transitions: follower → candidate on
   election timeout; candidate → leader on winning a majority; candidate →
   follower on split/loss or discovering a higher term; leader → follower on
   discovering a higher term.
4. Time is divided into monotonically increasing TERMS (a logical clock); each
   term has at most one leader. A candidate increments its term and votes for
   itself, then sends RequestVote RPCs. A node grants its vote iff (a) it
   hasn't already voted this term, and (b) the candidate's term ≥ its own
   (and, in full Raft, the candidate's log is at least as up-to-date).
5. If two candidates split the vote so neither gets a majority, the election
   fails and both wait a RANDOMIZED election timeout (e.g. 150-300ms) before
   retrying. Randomization makes it unlikely they start again simultaneously,
   so one times out first and wins cleanly in the next term.
6. Once elected, the leader sends periodic heartbeats (empty AppendEntries) to
   all followers, resetting their timers. If a follower receives no heartbeat
   within its (randomized) election timeout, it assumes the leader crashed and
   starts a new election.
7. A candidate needs votes from > N/2 nodes, and each node votes at most once
   per term. Two different candidates therefore can't both collect a majority
   in the same term (the majorities would have to overlap on some node, which
   only voted once) — so at most one leader per term.
8. Deterministic: Bully = yes (highest ID always wins); Raft = no (random
   timers). Fault tolerance: Bully basic, Raft strong (quorum). Partitions:
   Bully vulnerable, Raft handles them via terms + majority. Split-brain: Bully
   no guarantee, Raft safe (majority). Message overhead: Bully O(n²) worst
   case, Raft ~O(n) per round.

## Raft Consensus Internals
1. Leader election (choose a single leader per term) and log replication (the
   leader appends client commands to its log and replicates them to
   followers) — plus the safety properties that tie them together.
2. AppendEntries carries the index/term of the entry PRECEDING the new ones;
   the follower rejects if it has no entry matching that prevLogIndex/
   prevLogTerm. This enforces the Log Matching property: identical index+term
   ⇒ identical prefixes. On a mismatch the leader DECREMENTS nextIndex for that
   follower and retries, walking back until the logs agree, then ships the
   divergent tail (truncating the follower's conflicting suffix).
3. commitIndex advances to the highest N that is (a) replicated on a MAJORITY
   and (b) from the CURRENT term. The current-term restriction (Figure 8)
   stops a leader from committing an earlier-term entry just because it's on a
   majority — such an entry could still be overwritten by a future leader.
   Earlier-term entries commit indirectly once a current-term entry above them
   commits.
4. If the entry was committed before the crash, it was on a majority; any new
   leader must win votes from a majority, and the voting restriction (a
   candidate with a less up-to-date log can't win) guarantees the winner
   already has that committed entry (Leader Completeness). It then
   re-replicates it to the remaining followers.
5. (1) At most one leader per term: each node votes once per term and a
   majority is required. (2) A leader partitioned from the majority can't
   commit new entries (no majority acks); when the partition heals it
   discovers a higher term and steps down. So a stale leader can never cause
   inconsistency.
6. Without randomization all followers would time out together, all become
   candidates, and split the vote so nobody gets a majority — repeatedly. A
   randomized timeout (150-300ms) makes one node usually time out first and
   win before others start, drastically cutting the number of election rounds.
7. RequestVote includes the candidate's last log entry (term, then index). A
   voter denies its vote if its OWN log is more up-to-date (higher last term,
   or same term but longer). Since committed entries live on a majority, any
   candidate that can gather a majority must already hold all committed
   entries.
8. The leader tracks nextIndex per follower; if the follower is so far behind
   that those entries were already compacted/snapshotted, the leader sends an
   InstallSnapshot RPC with the full state-machine snapshot. The follower
   replaces its log with the snapshot and resumes normal replication from
   there.
9. Raft is decomposed (leader election + log replication), has a strong leader,
   no log holes, and well-specified membership changes — so it's far easier to
   implement CORRECTLY. Paxos allows higher throughput via concurrent
   proposals but is notoriously hard and under-specified for real systems.
   Most systems (etcd, CockroachDB, TiKV) pick Raft; Spanner uses Paxos.

## Saga Pattern (Distributed Transactions)
1. A cross-service transaction can't be a single ACID transaction because each
   service owns its own data store. A saga breaks it into a SEQUENCE of local
   transactions (one per service); if a step fails, earlier steps are undone by
   running compensating actions in reverse order.
2. A compensating action semantically REVERSES a completed step — not a literal
   rollback of committed state. "Reserve hotel" → "cancel reservation",
   "charge card" → "issue refund", "ship item" → "create return label". The
   forward action already committed; compensation is a new operation that
   negates its effect.
3. Orchestration: a central saga coordinator drives each step and reacts to
   results (easy to reason about, debug, add retry/timeout). Choreography: each
   service publishes an event when done and the next service reacts, with no
   central controller (looser coupling, harder to trace). The lesson favors
   orchestration.
4. 2PC holds locks on all participants until the coordinator decides —
   strong isolation (serializability) but fragile (coordinator crash = stuck
   locks) and slow. A saga commits each step immediately (no global lock), so
   intermediate states are visible; it trades isolation for availability and
   tolerates partial failure via compensation instead of global rollback.
5. Because a compensation may itself fail or time out and be retried, so it
   must be safe to run multiple times (e.g. "refund once, then no-op"). If a
   compensation keeps failing, retry with exponential backoff; if it still
   fails, the saga enters a "stuck" state needing manual intervention (alert
   ops, error log). A unique saga ID lets every step and compensation be
   deduplicated.
6. In REVERSE order of completion: if step N fails, compensate the completed
   steps N-1, N-2, … back to 1. This unwinds the work in the opposite order it
   was done.
7. The orchestrator tracks each saga instance's state: STARTED →
   STEP_1_DONE → STEP_2_DONE → … → COMPLETED, with branches into
   COMPENSATING_k → FAILED. Each transition is triggered by a success or
   failure RESPONSE from the service that executed the step.
8. Since each step is a local transaction with NO global lock, concurrent
   sagas can interleave and read each other's intermediate state. Mitigations:
   semantic locks (a "pending" flag on the resource), commutative updates
   (order-independent), and pessimistic views / read-your-own-writes.

## Distributed Task Queue
1. (1) A broker (message queue like Redis/RabbitMQ) decoupling producers from
   workers; (2) workers that poll the broker, execute tasks, and report
   results; (3) retry logic with exponential backoff plus a dead letter queue
   for tasks that exhaust retries; (4) a result store so callers can retrieve
   outcomes.
2. It decouples "who requests work" from "who does work" — producers enqueue
   without knowing which worker handles the task, and multiple producers and
   workers operate concurrently. In the lesson it's a thread-safe
   `queue.Queue`; in production it's Redis or RabbitMQ.
3. On a transient failure the worker re-enqueues the task and waits a backoff
   that grows exponentially per attempt (e.g. 0.05·2^(n-1)s). You cap retries
   (max_retries) so a permanently-failing task doesn't loop forever — after
   the cap it goes to the DLQ.
4. A DLQ captures tasks that failed after the configured number of retries.
   Without it, a "poison" task (one that always fails) is retried forever and
   blocks the queue, stalling all downstream work. With a DLQ the poison task
   is sidelined for inspection/alerting/manual replay while the main queue
   keeps flowing.
5. Chaining tasks so each step's OUTPUT feeds the next step's input — a
   pipeline (fetch → parse → store). Use them when task B depends on the
   result of task A, giving ordered multi-stage processing.
6. A priority queue orders tasks by priority (lower number = higher priority)
   so urgent tasks jump ahead of normal ones even if they were submitted
   later; low-priority tasks run only when nothing higher is pending.
7. `while running: task = broker.get(timeout=…)`; execute it via a function
   registry; on success put a result on the result queue; on exception,
   re-enqueue with backoff if attempts remain, else push to the DLQ; call
   `task_done()`. It loops forever pulling the next task.
8. A place to store each task's outcome (success value or error) keyed by task
   ID, so the caller that submitted the task can later retrieve its result —
   the queue decouples submission from execution, and the result store bridges
   the async gap back to the caller.

## Event-Driven Architecture & Message Queues
1. Request-response is synchronous and tightly coupled — the caller blocks and
   must know who to call. In EDA a producer emits an event into a broker and
   moves on; consumers react independently. Benefits: loose coupling (add
   consumers without touching producers), independent scaling (slow consumers
   scale out alone), temporal decoupling (producer and consumer needn't run at
   once — the broker buffers), and resilience (events retained during consumer
   downtime).
2. Pub/sub = fan-out: every subscriber to a topic gets a COPY of every message
   (notifications, cache invalidation, event logging). Competing consumers =
   multiple workers share one queue and each message goes to exactly ONE worker
   (the broker load-balances) — for CPU-heavy task processing / order
   execution.
3. A topic is split into N partitions; each message's key is hashed to a
   partition, and within a consumer group each partition is owned by exactly
   one consumer. Guarantee: ordering is PRESERVED within a partition but NOT
   across partitions — same key → same partition → ordered per entity.
4. `partition = hash(key) % N`, so all messages with the same key (e.g. same
   user_id) land in the same partition. That matters because per-partition
   ordering then gives you per-ENTITY ordering (a user's events stay in order)
   while different keys spread across partitions for parallelism.
5. Total order (every consumer sees every message in one global order): low
   throughput, one consumer — audit logs. Per-key order (ordered within a key,
   interleaved across keys): high throughput, N consumers — most apps (the
   Kafka model). No order: highest throughput, unlimited parallelism —
   analytics. More ordering ⇒ less parallelism.
6. A queue that captures messages that failed processing after N retries, so a
   poison message doesn't block the main queue forever. DLQ'd messages are
   held for inspection, alerting, and manual replay while the main flow
   continues.
7. Partitioned consumer groups. WITHIN a group, each partition is assigned to
   exactly one consumer, so members compete (each message processed once by
   the group). ACROSS groups, every group independently receives every message
   (fan-out). So one group = competing consumers, many groups = pub/sub.
8. Kafka: partitioned append-only log, disk persistence, per-partition
   ordering, consumer-controlled REPLAY — high-throughput streaming/CDC.
   RabbitMQ: AMQP broker with flexible routing (direct/fanout/topic), messages
   deleted after ack (no replay) — task queues/complex routing. Redis Streams:
   lightweight in-memory stream with consumer groups — real-time/low-latency.
   SQS: fully managed queue, at-least-once with visibility timeout — zero-ops
   cloud decoupling.

## Order Matching Engine
1. It matches buy orders (bids) with sell orders (asks) for an instrument. A
   trade occurs when the best bid ≥ best ask (the incoming order "crosses the
   spread"); otherwise the order rests on the book at its price level.
2. Two-level ordering: (1) PRICE priority — higher bids and lower asks match
   first (best price wins); (2) TIME priority — at the same price, the earlier
   order fills first (FIFO). A crossing buy fills the cheapest asks first, then
   the next level, etc.
3. Per symbol: a bids side and an asks side. Bids as a max-heap (highest price
   on top — negate price for heapq), asks as a min-heap (lowest on top); each
   price level is a FIFO deque for time priority. In C++ it's
   `std::map<Price, deque<Order>>`; active price levels are usually few
   (<100), so even O(n) inserts are fine.
4. Handle multiple symbols and concurrent order submission with LOW LATENCY
   (microseconds), CONSISTENCY (no order double-filled), and FAIRNESS (time
   priority preserved). Matching within a symbol must be serialized in arrival
   order.
5. One thread owns each symbol's book (LMAX style): orders arrive via an
   MPSC/lock-free queue and are processed sequentially, so no locks are needed
   inside the matching logic and time priority is exact. Within a symbol
   matching MUST be sequential (arrival order determines fills), but DIFFERENT
   symbols are independent so their threads match in parallel — perfect
   sharding.
6. An aggressive buy at $102 crosses (≥ best ask). It fills the cheapest ask
   first (e.g. 200 @ $101), then walks up to the next level ($101.50) for the
   remainder, respecting FIFO at each price. Any unfilled quantity then rests
   on the bid side at $102.
7. Journal every input (order/cancel/amend) with a monotonic sequence number
   to an append-only log; because matching is single-threaded per symbol with
   no external nondeterminism (no clock reads, no RNG in the hot path),
   replaying the journal reproduces the exact same trades every time. It
   matters for debugging (reproduce a 3 AM bug on a dev box), compliance/audit
   (the journal IS the audit trail), disaster recovery (rebuild state from the
   log), and testing (replay a prod day against new code).
8. Replace `queue.Queue` with a lock-free MPSC ring buffer, pin each symbol
   thread to a dedicated core, use pre-allocated memory pools for orders and
   huge pages for the book, warm caches, and (at the extreme) kernel bypass
   (DPDK/Solarflare) or FPGAs. The GIL/interpreter overhead is what makes
   Python ~10-100x slower than a C++ engine at ~1-5 µs/order.
