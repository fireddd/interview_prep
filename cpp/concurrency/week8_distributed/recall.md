# Recall — Week 8: Distributed Systems in C++

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week8_distributed`.

## Day 46 — CAP, Quorums, and Consistency Models
- Q: State the quorum rule and prove why R + W > N guarantees a fresh read.
  A: With N replicas, a write needs W acks and a read needs R responses. If
     R + W > N, then by pigeonhole any R-replica read set must overlap any
     W-replica write set in at least one replica. That replica carries the newest
     write; reconciling by highest version (last-write-wins) turns the overlap
     into "the read returns the fresh value" even when it also queried stale replicas.

- Q: Under CAP, why can't you keep both C and A during a partition, and how does a majority quorum decide?
  A: A partition splits the cluster; a request either waits for the unreachable
     side (loses Availability) or answers from its own side possibly stale (loses
     Consistency). A majority quorum (W = R = floor(N/2)+1) means at most one side
     can assemble a majority, so only that side commits — preventing split-brain.
     The minority can't reach quorum and refuses (CP). Trading systems pick CP.

- Q: Why is the minimum node count to tolerate one failure THREE, not two?
  A: A majority of 3 is 2, so losing one node still leaves a quorum of 2 that can
     commit. With 2 nodes a majority is also 2, so losing one leaves 1 < majority
     — no quorum, no progress. You need 3 to survive a single failure.

- Q: Rank the three consistency models and give one anomaly each permits.
  A: Linearizable (every read sees the latest completed write in real time;
     forbids stale reads) > sequential (all clients agree on ONE operation order
     but not real time; anomaly: your read can miss a write that already finished
     on the wall clock) > eventual (replicas only converge once writes stop;
     anomaly: two replicas return different values).

- Q: Why is true exactly-once delivery impossible, and how do you get exactly-once EFFECT?
  A: End-to-end you can't distinguish a lost message from a lost ack, so you must
     either risk loss (at-most-once) or risk duplicates (at-least-once retry).
     Exactly-once EFFECT comes from making the operation idempotent — dedup on a
     stable request id so applying twice equals applying once. Idempotency is
     what makes at-least-once retries safe.

## Day 47 — Lease-Based Distributed Locking with Fencing Tokens
- Q: Why can't a bigger TTL save you from a paused lock holder?
  A: A TTL bounds how long the lock SERVER honors a lease — it cannot bound how
     long a CLIENT is frozen (a GC pause or network delay has no upper bound).
     The holder can un-pause after its lease expired and the lock was regranted,
     so for a moment two clients believe they hold the same lock. No TTL closes that gap.

- Q: What is a fencing token and where is the check enforced?
  A: A fencing token is a strictly-increasing number issued by the lock service
     on every grant (1, 2, 3, ...). The client presents it on every write, and —
     crucially — the RESOURCE remembers the highest token it ever accepted and
     rejects any write with token <= that high-water mark. Ordering is enforced
     at the write, not merely at the lock server.

- Q: Walk the zombie-writer scenario WITH fencing: why is B's value safe?
  A: A holds token 1 and GC-pauses past its lease. B acquires, gets token 2,
     writes 100 — resource high-water becomes 2. A wakes and writes 999 with its
     stale token 1; the resource sees 1 <= 2 and rejects it. A's staleness is
     harmless even though two clients briefly "held" the lock.

- Q: How does this connect to Kleppmann's Redlock critique and real systems?
  A: Kleppmann's point: a lock service ALONE cannot make a late writer safe — the
     ordering must be enforced at the write via a monotonic token. ZooKeeper's
     zxid and etcd's revision are real-world fencing tokens; ephemeral sessions
     release the lock when the heartbeat lapses.

## Day 48 — Leader Election (Bully Algorithm)
- Q: State the Bully rule and how an election bubbles up to a leader.
  A: The highest-id ALIVE node always wins. When a node suspects the leader is
     gone it sends ELECTION to every higher-id node; if any answer OK it stands
     down and waits. If NO higher node answers (all dead) it declares itself
     COORDINATOR and broadcasts. The election deterministically bubbles up to the
     highest survivor.

- Q: What is Bully's message complexity and is leadership sticky?
  A: O(n^2) worst case: the lowest-id node starts and every node messages every
     higher node. Leadership is NOT sticky — when a higher-id node recovers it
     starts its own election, out-bullies the current leader, and reclaims it.

- Q: How do heartbeats separate a slow node from a dead one, and what does the threshold trade off?
  A: A follower pings the leader each tick; any reply resets a consecutive-miss
     counter. The leader is declared dead only after N consecutive misses — that
     threshold IS the election timeout. Too small and a merely slow/jittery node
     triggers spurious elections; too large and real failures are detected slowly.

- Q: Bully guarantees one leader — so why can split-brain still happen, and what actually cures it?
  A: Bully guarantees one leader per CONNECTED COMPONENT, but a partition creates
     two components and Bully happily elects a leader in each. The cure is not the
     election algorithm but a QUORUM (majority) rule: a leader may commit only if
     it reaches a strict majority of the whole cluster, and two disjoint halves
     can't both be majorities. This is the idea Raft/Paxos build on.

## Day 49 — The Saga Pattern
- Q: What does a saga replace an ACID transaction with, and where does atomicity now live?
  A: A saga replaces one cross-service ACID transaction with a sequence of small
     LOCAL transactions, each committing immediately in its own service, each
     paired with a compensating action that undoes it. Atomicity is no longer
     guaranteed by the database — you reconstruct it in application code.

- Q: On a step failure, which steps compensate and in what order?
  A: Only the ALREADY-COMMITTED steps (0..k-1), in strict REVERSE order. The
     failed step's own local transaction did not commit, so it needs no undo.
     Example: if "confirm order" fails, you release inventory THEN release funds.

- Q: Saga vs 2PC — what does each trade, and why prefer a saga in always-on systems?
  A: 2PC has a coordinator ask all participants to PREPARE (lock and vote) then
     COMMIT — it holds locks across the network for the whole protocol and blocks
     indefinitely if the coordinator dies after PREPARE. A saga never holds global
     locks; it trades strict atomicity for availability and eventual consistency,
     which payments/order flow need.

- Q: Why must compensating actions be idempotent and retryable?
  A: A coordinator can crash mid-rollback, or a compensation call can time out
     with an unknown outcome, forcing a retry. If the compensation converges on a
     known state rather than blindly repeating a raw mutation, applying it once or
     five times lands on the same final state — so a retry is always safe.

## Day 50 — Distributed Task Queue (At-Least-Once + Idempotency)
- Q: How does a visibility timeout give mutual exclusion across machines?
  A: When a worker leases a message the broker doesn't delete it — it HIDES it
     (pushes its deadline to now + timeout) so no other worker can lease it until
     the deadline passes. While invisible, at most one worker holds the task, so
     two workers never run it concurrently — mutual exclusion without a shared lock.

- Q: Why does at-least-once delivery necessarily imply duplicates?
  A: An ack deletes the message; if the worker crashes before acking, the
     visibility deadline lapses, the message becomes visible again, and the broker
     redelivers it to a different worker. So a task runs one or more times, never
     zero — "more than once" is a real possibility you must design around.

- Q: What distinguishes an idempotency key from a per-delivery id, and why does it matter?
  A: The idempotency key (request_id) is producer-stamped and STABLE across all
     redeliveries of the same task; a per-delivery id would differ each time. Only
     a stable key lets the consumer's processed-set recognize a redelivery as a
     duplicate and turn it into a no-op — yielding exactly-once EFFECT from
     at-least-once delivery.

- Q: What do heartbeats and a dead-letter queue each protect against?
  A: Heartbeats let a live worker on a long task extend its lease (push the
     visibility deadline forward) so a healthy worker isn't redelivered out from
     under. A DLQ catches a "poison" task that fails every attempt: after N
     deliveries the broker sets it aside for humans instead of retrying it forever.
