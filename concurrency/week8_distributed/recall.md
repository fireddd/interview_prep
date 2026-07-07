# Recall — Week 8: Distributed Systems

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week8_distributed`.

## Day 65 — Distributed Concurrency Concepts
- Q: State the CAP theorem and why the real choice is CP vs AP, not CA.
  A: A distributed store can guarantee at most two of Consistency (every
     read returns the latest write), Availability (every request gets a
     non-error response), Partition-tolerance (survives network splits).
     Partitions are inevitable, so P is non-negotiable — during a partition
     you choose CP (reject requests, stay consistent) or AP (serve stale,
     stay available). CA means single-node, not truly distributed.
- Q: Why does idempotency make at-least-once retries safe, and how is it enforced?
  A: An idempotent op yields the same result whether applied once or N times,
     so a duplicate delivery (from a client retry after timeout) causes no
     extra effect. Enforce it by attaching a unique request ID and having the
     server dedupe — track processed IDs and return the cached result on
     replay. Prefer `set balance=100` over `add 10`.
- Q: Compare at-most-once, at-least-once, and exactly-once delivery.
  A: At-most-once: fire-and-forget, may lose, never dupes (metrics/logging).
     At-least-once: retry until ACK, never loses, may dupe (payments + idem).
     Exactly-once: at-least-once + receiver deduplication — an APPLICATION
     guarantee, not a network property.
- Q: How does quorum voting prevent split-brain after a partition?
  A: Only the side holding a majority (> N/2 nodes) may accept writes; the
     minority side rejects writes to preserve consistency. With 5 nodes a
     3-2 split lets the 3 continue and the 2 refuse, so the two sides can't
     diverge independently.

## Day 66 — CAP Theorem, Consistency Models, and Idempotency
- Q: Order the consistency models strongest to weakest and characterize the extremes.
  A: Strong (linearizability) → Sequential → Causal → Eventual. Strong: every
     read sees the most recent write in a single global real-time order.
     Eventual: with no new updates all replicas eventually converge, with no
     ordering guarantee during convergence (the "E" in BASE).
- Q: How does a vector clock decide whether two events are causal or concurrent?
  A: Each node keeps a counter per node; it increments its own before sending
     and attaches the vector; the receiver merges via element-wise max then
     ticks itself. VC1 < VC2 (component-wise ≤ and not equal) ⇒ VC1 causally
     precedes VC2. If neither dominates the other, the events are CONCURRENT
     (a conflict to resolve).
- Q: What property makes a G-Counter CRDT always converge across replicas?
  A: Each node increments only its own slot in a per-node vector; value = sum
     of slots; merge = element-wise max. Max is commutative, associative, and
     idempotent, so replicas merge in any order/any number of times and still
     reach the same state — no conflicts.
- Q: Why is exactly-once an application concern rather than something the network provides?
  A: Networks can only give you at-most-once (no retry) or at-least-once
     (retry). Eliminating duplicates requires the receiver to deduplicate
     (idempotency keys / seen-set), which lives in application logic —
     "exactly-once = at-least-once delivery + idempotent processing."

## Day 67 — Real Networking: Sockets, Timeouts, and Failure Modes
- Q: TCP guarantees delivery and ordering — what does it NOT guarantee, and the fix?
  A: It does NOT preserve message boundaries: it's a byte stream, so "hello"
     then "world" may arrive as "helloworld" or "hel"+"loworld". Fix with
     framing — the standard is length-prefix: send a 4-byte big-endian length
     then the payload; the receiver reads exactly 4, unpacks, then reads
     exactly that many bytes.
- Q: Why is a partial recv() normal, and how must robust code handle it?
  A: recv() returns whatever bytes are available, often fewer than requested
     — that's expected, not an error. You must loop on recv, accumulating
     until you have the full expected length (the _recv_exact pattern).
- Q: List the real socket failure modes and which is hardest to handle.
  A: ConnectionRefusedError (peer not listening), socket.timeout (peer alive
     but unresponsive), ConnectionResetError (peer crashed), BrokenPipeError
     (writing to a closed conn). The timeout — a peer that's alive but silent
     — is hardest, which is why you settimeout() on every socket.
- Q: Why is settimeout() essential, and what breaks without it?
  A: Without a timeout, recv() on a dead/silent connection blocks forever and
     the thread is stuck permanently. A timeout lets you detect an
     unresponsive peer and retry/fail instead of hanging.

## Day 68 — Distributed Locking
- Q: Why can't a threading.Lock coordinate processes on different machines?
  A: Each process's lock lives in its own memory and knows nothing about the
     others, so both "acquire" locally and clobber the shared resource. You
     need a CENTRAL lock in a shared store (Redis/etcd) visible to all.
- Q: How does SETNX give mutual exclusion, and why must a distributed lock have a TTL?
  A: SETNX (set-if-not-exists) atomically creates the key only if absent, so
     exactly one racing client wins. A TTL is required because if the holder
     crashes before releasing, the key would live forever → permanent
     deadlock; the TTL auto-expires it so another client can acquire.
- Q: What failure does TTL introduce, and how do fencing tokens fix it?
  A: If the TTL is too short the lock expires while the holder is still
     working, and a second client acquires it — two clients in the critical
     section. Fencing tokens fix it: the lock server issues a monotonically
     increasing token per grant; the protected resource records the last
     token and rejects any write with an older token, so a stale holder can't
     overwrite newer data.
- Q: Why store owner identity in the lock value and use compare-and-delete?
  A: Without it, a client whose lock already expired could DEL a lock now
     held by someone else. Storing the owner id and only deleting if it
     matches (atomically) ensures only the rightful owner releases the lock.

## Day 69 — Leader Election
- Q: How does the Bully algorithm elect a leader, and its main weaknesses?
  A: A node that detects the leader is down sends ELECTION to all
     higher-ID nodes; if any responds OK it backs off, else it declares
     itself coordinator. The highest-ID alive node always wins. Weaknesses:
     O(n²) messages worst case and vulnerability to network partitions.
- Q: Walk through Raft's follower → candidate → leader transitions.
  A: A follower that gets no heartbeat within a randomized timeout becomes a
     candidate: it increments its term, votes for itself, and sends
     RequestVote RPCs. A node grants its vote if it hasn't voted this term and
     the candidate's term ≥ its own. Majority votes → leader, which then
     sends heartbeats to suppress new elections.
- Q: Why are Raft's election timeouts randomized?
  A: If all followers timed out together they'd all become candidates and
     split the vote so nobody gets a majority. Randomized timeouts (150-300ms)
     make one node usually time out first and win cleanly, drastically
     cutting election rounds.
- Q: How does Raft guarantee at most one leader per term (no split-brain)?
  A: Each node votes for at most one candidate per term and a leader needs a
     majority; two candidates can't both get a majority of the same node set
     in one term. A partitioned old leader can't commit (no majority) and
     steps down on discovering a higher term.

## Day 69b — Raft Consensus Internals
- Q: Explain the AppendEntries consistency check and what a follower does on mismatch.
  A: The leader sends prevLogIndex/prevLogTerm; the follower rejects if it
     has no entry at prevLogIndex whose term matches. On rejection the leader
     decrements nextIndex and retries, walking back until the logs agree,
     then ships the divergent tail — the follower truncates its conflicting
     suffix and appends. This enforces the Log Matching property.
- Q: State Raft's commit rule and why the current-term restriction (Figure 8) exists.
  A: An entry commits only when replicated on a MAJORITY AND it is from the
     leader's CURRENT term. The current-term restriction stops a leader from
     committing an older-term entry merely because it's on a majority — such
     an entry could still be overwritten. Earlier-term entries commit
     indirectly once a current-term entry above them commits.
- Q: How does the voting restriction guarantee a new leader has all committed entries?
  A: RequestVote carries the candidate's last log index/term; a voter denies
     the vote if its own log is more up-to-date (compare last-entry term,
     then index). Since committed entries sit on a majority, any candidate
     that wins a majority must have every committed entry (Leader Completeness).
- Q: Why does membership change use joint consensus (two phases)?
  A: Naively switching from C_old to C_new can create two independent
     majorities that elect conflicting leaders during the transition. Joint
     consensus first commits C_old,new (decisions need majorities of BOTH
     configs), then C_new — so there's never a moment two disjoint majorities
     can act.

## Day 70 — Saga Pattern
- Q: What is the saga pattern and how does it differ from two-phase commit?
  A: A saga splits a distributed transaction into a sequence of local
     transactions, each committing immediately on its own service; if step N
     fails, compensating actions run in reverse (C_{N-1}, C_{N-2}, ...).
     Unlike 2PC it holds no global lock — trading isolation (intermediate
     states are visible) for availability and resilience to partial failure.
- Q: Why must compensations be idempotent, and what makes them not a simple "undo"?
  A: A compensation call can itself fail and be retried, so it must be safe
     to apply multiple times (idempotent). It's a SEMANTIC reverse, not a raw
     undo: reserve→cancel, charge→refund, ship→return-label — a real business
     action, not a rollback of bytes.
- Q: Why avoid 2PC in favor of sagas despite 2PC's stronger guarantees?
  A: 2PC gives serializability but requires all participants to hold locks
     until the coordinator decides — a coordinator crash leaves locks stuck,
     and it's slow. Sagas commit each step immediately and tolerate partial
     failure via compensation, so they're far more resilient and available.
- Q: In orchestration vs choreography, what coordinates the saga in each?
  A: Orchestration: a central coordinator tells each service what to do and
     drives compensation — easy to reason about and debug. Choreography: each
     service emits an event on completion and the next reacts, with no central
     controller — more decoupled but harder to trace.

## Day 71 — Distributed Task Queue
- Q: Name the four components of a distributed task queue and each role.
  A: (1) Broker (Redis/RabbitMQ) decouples producers from workers; (2)
     workers poll the broker, execute tasks, report results; (3) retry with
     exponential backoff plus a dead-letter queue for exhausted tasks; (4) a
     result store so callers retrieve outcomes.
- Q: What is a dead-letter queue and what disaster does it prevent?
  A: A DLQ captures messages that fail after max retries. Without it a
     "poison" message that always fails is retried forever, blocking the
     queue and stalling all downstream work. The DLQ sidelines it for
     inspection/replay (and typically alerts) while the main queue keeps
     flowing.
- Q: Why does the broker decouple producers from consumers, and what does that buy you?
  A: Producers enqueue without knowing which worker handles the task; workers
     dequeue without knowing who produced it. This lets you scale workers
     independently, absorb bursts in the queue, and survive worker crashes
     (tasks wait in the broker).
- Q: How do task chains and priority queues each shape execution?
  A: A task chain feeds each step's output into the next, enforcing ordered
     multi-stage pipelines. A priority queue lets urgent tasks (lower number
     = higher priority) jump ahead of normal ones even if they arrive later.

## Day 72 — Event-Driven Architecture and Message Queue Patterns
- Q: What does event-driven architecture decouple, and name its four benefits.
  A: Producers emit events into a broker and move on; consumers react
     independently without the producer knowing who they are. Benefits: loose
     coupling (add consumers without touching producers), independent scaling
     (slow consumers scale out), temporal decoupling (broker buffers so both
     needn't run at once), and resilience (events retained during downtime).
- Q: Distinguish pub/sub from competing consumers, with a use case for each.
  A: Pub/sub is fan-out — every subscriber gets a COPY of every message
     (notifications, cache invalidation, logging). Competing consumers is
     fan-in — workers share one queue and each message goes to exactly ONE
     worker via load-balancing (CPU-heavy task/order processing).
- Q: In Kafka-style partitioned consumption, what ordering do you get and how?
  A: A message's partition key is hashed to a partition (key hash mod N), so
     the same key always lands in the same partition, and each partition is
     consumed by one consumer in a group. You get per-key (partial) ordering
     with parallelism across partitions; ordering across partitions is NOT
     guaranteed.
- Q: Why is ordering a throughput tradeoff — total vs per-key vs none?
  A: Total order needs a single consumer (low throughput, e.g. audit log).
     Per-key order allows N consumers, one per partition (high throughput,
     most apps). No order allows unlimited parallelism (highest throughput,
     analytics). Stronger ordering ⇒ less parallelism.

## Day 73 — Concurrent Order Matching Engine
- Q: State price-time priority and the heap choice for each side of the book.
  A: Price priority: higher bids and lower asks match first. Time priority:
     at equal price, earlier orders fill first (FIFO). Bids are a max-heap
     (negate price for heapq), asks a min-heap, each price level a FIFO deque.
- Q: Why one thread per symbol, and what concurrency does that unlock?
  A: A single thread owns each symbol's book, so matching within a symbol is
     sequential in arrival order (fair, no double-fill) and needs no locks
     inside the matching logic (LMAX-style). Symbols are independent, so
     different symbols match in parallel — sharding by symbol.
- Q: Why must matching be sequential within a symbol despite the desire for speed?
  A: Orders against one book must be processed in strict arrival order to
     preserve time priority and prevent an order from being double-filled or
     skipped. Parallel matching on one book would break fairness and
     consistency; you get parallelism across symbols instead.
- Q: What makes deterministic replay possible, and why does an OME need it?
  A: Single-threaded matching per symbol (no scheduling non-determinism) plus
     a sequencer assigning monotonic sequence numbers to every input, all
     journaled to an append-only log, with no clock reads/RNG in the hot path.
     Replaying the journal reproduces any state exactly — needed for
     debugging, compliance/audit, disaster recovery, and testing.
