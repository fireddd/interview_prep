# Recall — Phase 5: Scaling

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track dbms/phase5_scaling`.

## Day 19 — Replication
- Q: What is replication lag, and why is it the root of almost every replication bug?
  A: The gap between what the leader has committed and what a follower has
     applied (leader.lsn - follower.applied_lsn). Async followers trail by a lag
     window, so a read routed to one can miss recently-committed writes — that
     staleness IS the bug an interviewer probes.
- Q: Contrast synchronous, asynchronous, and semi-sync replication on the
     freshness-vs-availability axis.
  A: SYNC waits for the follower to ack before committing — fresh reads, but the
     write is only as fast as the slowest follower and BLOCKS if it stalls. ASYNC
     commits immediately — fast/available, but stale reads and possible data loss
     if the leader dies before shipping its log tail. SEMI-SYNC (ack ONE follower,
     stream the rest async) bounds data loss without the slowest-follower tax.
- Q: Describe the read-your-writes bug and two fixes ordered by cost.
  A: A user writes to the leader, then their immediate reload hits a lagging
     follower that hasn't applied the change — their own edit vanishes. Fixes:
     (1) route reads to the leader for N seconds after a write; (2) track the
     write's LSN client-side and only read a follower whose applied_lsn >= it,
     else fall back to the leader.
- Q: Why does one leader own all writes, and what two jobs do followers serve?
  A: A single leader gives a total order — it streams an LSN-ordered log every
     follower replays in the same order, so they converge. Followers (1) scale
     reads by fanning them out and (2) stand by for failover promotion.

## Day 20 — Partitioning & Sharding
- Q: How does sharding differ from replication, and what single choice decides
     whether it succeeds?
  A: Replication copies the SAME data to many machines; sharding splits DIFFERENT
     rows across machines so dataset and write load both split. Each row's
     PARTITION KEY picks its shard — choose it well and load spreads; choose badly
     and one shard melts (a hot shard) while others idle.
- Q: Compare range, hash, and directory sharding — what each buys and costs.
  A: RANGE keeps scans cheap (adjacent keys co-located) but makes monotonic keys
     a write hot spot (all new writes hit the last shard). HASH spreads writes
     evenly but kills range scans. DIRECTORY (a key->shard lookup table) is
     maximally flexible (pin/relocate one key) at the cost of an extra hop and a
     metadata service you must keep available.
- Q: Why can a hot KEY defeat even a perfect hash, and how do you fix it?
  A: The skew is in the WORKLOAD, not the keyspace — if 90% of reads target one
     celebrity key, that key's single shard is hammered regardless of hash
     quality. Fix by fanning the key out with a suffix (celeb#0..N), caching it,
     or giving it a dedicated shard.
- Q: Why is naive `hash(key) % N` resharding painful, and what fixes it?
  A: Changing N changes the modulus for almost every key, so ~all keys must move
     (~80% for 4->5 shards). Consistent hashing or a large fixed set of virtual
     partitions mapped to physical shards bounds movement to ~1/N when you add
     capacity.

## Day 21 — CAP, Consistency Models, SQL vs NoSQL
- Q: State CAP precisely — when does the tradeoff actually bite?
  A: Of Consistency, Availability, Partition-tolerance you get only two, but ONLY
     DURING a partition. Since networks partition, P is mandatory, so the real
     choice is C vs A only while partitioned: CP rejects/blocks to stay
     consistent (sacrifices availability); AP keeps serving and diverges
     (sacrifices consistency). With no partition you get both — and PACELC adds
     that even healthy you trade Latency vs Consistency.
- Q: Walk the consistency ladder from strongest to weakest.
  A: Linearizable (every read sees the latest write, one-copy behavior) > causal/
     sequential (causally-related ops seen in order) > read-your-writes/monotonic
     (per-client guarantees on eventual consistency) > eventual (replicas converge
     if writes stop). Pick the weakest the app tolerates — stronger costs latency
     and availability.
- Q: What does denormalization trade, and which direction do you normalize?
  A: NoSQL can't JOIN at scale, so you pre-join by duplicating data (embed the
     author's name in every post). Buys join-free single-shot reads; costs write
     amplification and update anomalies (rename fans out to every copy). Normalize
     for write integrity, denormalize for read speed — and say which you bought.
- Q: What is the interviewer actually testing with "which database?"
  A: Whether you say "it depends on the workload" AND can name the specific
     attribute that decides it — access pattern, consistency need, relationships,
     scale — matching engine to access pattern (relational for joins+ACID,
     key-value for known-key lookups, wide-column for write-heavy time-series,
     columnar for analytics), not whether you memorized CAP.

## Day 22 — App-Tier Data Patterns
- Q: Why is a connection pool a semaphore, and what outage does oversizing cause?
  A: Opening a DB connection is expensive (TCP+TLS+auth+session) and the DB caps
     total connections, so the pool bounds a scarce resource — a semaphore. Too
     many app instances × too-large pools exhausts the server's connection limit:
     the classic "Postgres out of connections" outage.
- Q: What is the N+1 query problem and its fix, and why does it hurt p99?
  A: Fetch N parents, then fire one query per parent for its children = 1+N round
     trips; each round trip is latency, so N+1 of them wrecks p99. Fix with a
     single JOIN or `WHERE id IN (...)` and stitch in memory — collapsing e.g. 6
     queries to 2 for the same result.
- Q: In cache-aside, what is the hard part and the failure it causes?
  A: Invalidation. Read checks cache then loads from DB on miss and populates; the
     WRITE must invalidate (or update) the entry — forget to, and you serve stale
     reads indefinitely. The app owns the cache, so this coordination is on you.
- Q: What is the dual-write problem, and how do the outbox + idempotency keys
     solve it?
  A: "Update the DB AND publish an event" spans two systems with no shared
     transaction — crash between them and the event is lost. The OUTBOX writes the
     business row and an outbox row in ONE local transaction; a relay publishes
     unsent rows. Delivery is at-least-once, so consumers dedupe on an idempotency
     key, making replays no-ops.
