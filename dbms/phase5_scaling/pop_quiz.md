# Pop Quiz — Databases, Phase 5: Scaling

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech replication`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Replication — `day_19_replication.py`
1. What is replication, and what three reasons do you do it?
2. Leader/follower: where do writes go, where do reads go, and what streams between them?
3. What is replication lag, and how do you measure it here?
4. Sync vs async vs semi-sync replication — the trade-off of each?
5. Why does "nobody runs fully-sync to many replicas"?
6. What is the read-your-writes gotcha, and how does it happen?
7. Name the three fixes for a broken read-your-writes guarantee, cheapest first.
8. Async replication + a leader that dies before shipping its log tail — what's the consequence?
9. What is an LSN and what is it for?

## Partitioning & Sharding — `day_20_partitioning_sharding.py`
1. How is partitioning/sharding different from replication?
2. What is a partition key, and why is choosing it "the whole game"?
3. Range vs hash vs directory sharding — the one-line trade of each?
4. Why do monotonic keys (timestamps, auto-increment ids) melt a range-sharded cluster?
5. What does hash sharding cost you that range sharding gives for free?
6. What is a hot key/hot shard, and why can't even a perfect hash save you from it?
7. Name the fixes for a hot key.
8. Why is resharding under `hash(key) % N` so painful, and what's the number for 4→5 shards?
9. What do real systems use instead of naive modulo, and what does it buy?
10. When would you use a COMPOSITE shard key, and what does it cost on the read path?
11. What is a SALTED shard key, and what exactly does salting trade?
12. You need time-ordered writes but range-sharding on the timestamp makes a hot shard. What key design keeps writes SPREAD yet per-user scans LOCAL?
13. What does "pre-split generously" mean, and why is it cheaper than splitting later?

## CAP & Choosing SQL vs NoSQL — `day_21_cap_sql_vs_nosql.py`
1. State CAP precisely — what's the catch most people miss?
2. Why is P not really optional for a distributed system, so what's the real choice?
3. CP vs AP under a partition — what does each do?
4. What do you get when there is NO partition, and what does PACELC add?
5. Walk the consistency ladder from strongest to weakest.
6. Match each NoSQL family to its access pattern: key-value, document, wide-column, graph.
7. What is denormalization, what does it buy, and what does it cost?
8. What's the interviewer actually testing with "which database?"

## App-Tier Data Patterns — `day_22_app_tier_data_patterns.py`
1. Why is a connection pool necessary, and what is it "a semaphore on"?
2. What's the classic "Postgres out of connections" outage caused by?
3. What is the N+1 query problem, and how many round trips does it cost?
4. How do you fix N+1, and what does the query count drop to?
5. Describe the cache-aside read path and write path — where's the gotcha?
6. What is the dual-write problem?
7. How does the outbox pattern solve it?
8. Outbox delivery is at-least-once — what must consumers therefore be, and how?

## Postgres: Single Node to Cluster — `day_22b_postgres_single_to_cluster.py`
1. What's the correct ORDER to scale a single Postgres box?
2. In Postgres, what IS the replication log, and how is it addressed?
3. What is a replication slot for, and what's its sharp edge (the classic outage)?
4. What does `synchronous_standby_names = 'ANY 1 (...)'` (quorum commit) buy you?
5. What does `remote_apply` guarantee?
6. In automatic failover, what's the HARD problem — and why can't Postgres solve it alone?
7. How does Patroni prevent split-brain, and what's a timeline?
8. Does core Postgres shard writes? What do declarative partitioning and Citus each actually do?
9. Walk the WAL write path. Where does a committed transaction's durability actually come from?
10. What do `full_page_writes` protect against, and what's the tell-tale cost in monitoring?
11. Postgres MVCC: what do `xmin`/`xmax` track, what mess does it leave, and what is a HOT update?
12. Explain transaction-ID WRAPAROUND — what pins the freeze horizon, and what does Postgres do as `age(datfrozenxid)` climbs?
13. Physical vs logical replication — what does each ship, and when do you reach for logical?
14. Name the five `synchronous_commit` levels weakest→strongest, and which ones actually wait on a standby.

## MariaDB & Galera Cluster — `day_22c_mariadb_galera_cluster.py`
1. What are MariaDB's two clustering models, and how do they fundamentally differ?
2. In async MariaDB replication, what's the replication log and how are positions tracked?
3. What makes Galera "virtually synchronous," and what does it guarantee?
4. How does certification-based replication decide commit vs abort?
5. Why does every Galera node reach the identical verdict with no extra coordination?
6. What happens to a losing transaction, and what does that make Galera (concurrency-model-wise)?
7. Why must you run an odd number of nodes (or add garbd)?
8. Name Galera's main costs, and when do you pick Galera over Postgres+Patroni?
9. What is the crisp difference between Galera certification and two-phase commit?
10. What three things does a Galera writeset carry, and how is its GTID different from MySQL async replication's GTID?
11. "Virtually synchronous" — delivered vs applied: what's the consequence for a peer read right after commit, and what fixes it?
12. How does a rejoining node catch up — GCache, IST vs SST — and how do you size the GCache?
13. You must run a big `ALTER TABLE` on a live cluster: TOI vs RSU — what does each do and its constraint?
14. What single `wsrep_*` metric is Galera's SLI, and why do most shops run multi-primary Galera as single-writer?

## Connection Pools & Failover — `day_22d_connection_pools_and_failover.py`
1. Why do connection pools exist, and what's the one rule that makes them work?
2. The database failed over in 5 seconds but the service was down for 4 minutes. Why?
3. What does `socketTimeout` do, and why is it the single highest-leverage knob here?
4. What is `maxConnectionAge` — a failover fix or general hygiene?
5. Why NOT just validate every connection on every borrow, and what do you do instead?
6. What is `connectionTimeout` (borrow timeout) for?
7. What does the pool SWEEPER do?
8. Server-side VIP failover vs client-side service discovery — how do they find the new primary, and what's the trade?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Replication
1. Replication keeps COPIES of the data on more than one machine. Three reasons: (1) READ SCALING — fan reads out across replicas; (2) HIGH AVAILABILITY — promote a follower if the leader dies; (3) LOCALITY — put a replica near the users.
2. All writes go to ONE leader (the source of truth). It streams an ordered replication log (keyed by LSN) to followers, which replay it in the same order. Reads fan out across the followers (and freshest reads can go to the leader).
3. Replication lag is the gap between what the leader has committed and what a follower has applied. Here it's `leader.lsn - follower.applied_lsn`; 0 means caught up. It's the root of stale reads and the metric you page on.
4. SYNC = follower acks before the leader tells the client "committed" (fresh reads, but the write is only as fast as the slowest follower and BLOCKS if it stalls). ASYNC = commit and reply immediately, follower catches up soon (fast + available, but stale reads and possible data loss on leader failure). SEMI-SYNC = wait for ONE follower to ack, stream the rest async (bounds data loss without the slowest-follower tax).
5. Because the write is only as fast as the slowest follower, and if that follower stalls, writes block cluster-wide. Fully-sync to many replicas makes every write hostage to the worst one.
6. A user updates their profile (write → leader), then immediately reloads (read → an async follower that hasn't applied the change yet) and sees the OLD data — their own write vanished from their view. It's eventual consistency biting the one user who expected to see their own edit.
7. (1) Route reads that touch just-written data to the LEADER for a short window after the write; (2) track the write's LSN and only read from a follower whose applied LSN ≥ that LSN (else wait or fall back to leader); (3) sticky routing / monotonic reads so a user never goes backwards in time.
8. Those acked writes at the tail of the leader's log are LOST — data loss on failover, because the follower being promoted never received them (RPO > 0).
9. LSN = log sequence number, a monotonically increasing id giving the replication log a strict total order. Followers apply in LSN order, and you compare applied LSN vs leader LSN to gate reads and measure lag.

## Partitioning & Sharding
1. Replication puts the SAME data on many machines (copies); partitioning/sharding puts DIFFERENT data on different machines. Each row lives in exactly one partition, so both the dataset and the WRITE load split.
2. The partition key is the attribute that decides which shard a row lives on. It's the whole game because pick it well and load spreads evenly; pick it badly and one shard melts while the rest idle — and it's expensive to change later.
3. RANGE: contiguous key ranges per shard — great for range scans, but monotonic keys create a write hot spot. HASH: `hash(key) % N` — even spread, kills the monotonic hot spot, but loses range scans. DIRECTORY: an explicit lookup table key→shard — maximally flexible (relocate one key) but adds a hop and a metadata service to keep available/consistent.
4. Every new write targets the SAME newest shard (they all sort into the last range), so all write traffic concentrates on one node — a write hot spot — while the rest idle.
5. Range scans. Adjacent keys hash to random shards under hashing, so "all orders in March" now fans out to every shard instead of touching a few.
6. A hot key/hot shard is one key (or shard) taking a disproportionate share of traffic. A perfect hash spreads the KEYSPACE evenly but can't help when the SKEW is in the WORKLOAD — if 90% of reads are for "celeb", that one key's shard is hammered no matter how good the hash.
7. Split the hot key (append a random suffix and fan it out across shards), cache it, or give it its own dedicated shard.
8. Changing N changes the modulus for almost EVERY key, so nearly all keys move → a near-total data reshuffle / cache-miss storm. For 4→5 shards it's ~80% of keys moved.
9. Consistent hashing (or a large fixed set of virtual partitions mapped to physical shards). Adding a shard then moves only ~1/N of the keys instead of ~all of them, so adding capacity is cheap.
10. When one attribute is too COARSE (low cardinality), shard on a composite like `(user_id, session_id)` or `(tenant_id, bucket)` to raise cardinality and spread load. The cost: any query that knows only the first attribute must now FAN OUT across shards — so only do this when the extra attribute is also on the read path.
11. Prefix a small random salt to a known-hot key: write to `f"{salt}#{product_id}"` with `salt` in `[0, S)`; on read, query all S salts and MERGE. You've traded ONE hot shard for S PARALLEL READS. S is the dial — bigger S spreads writes further but makes every read S× more expensive, so salt only the keys that are actually hot (a global salt taxes every read).
12. Shard on `hash(user_id) : timestamp` — scatter by the hash prefix so writes spread across shards, then order locally by timestamp so a per-user time-range scan is still ONE shard and one sequential read. (This is exactly why Cassandra splits a primary key into a PARTITION key and a CLUSTERING key.)
13. Start with far MORE partitions than nodes (e.g. 1024 virtual partitions on 4 nodes) and map many to each node; growing then means REASSIGNING partitions, not rehashing keys. Kafka fixes partitions-per-topic, Aerospike 4096, Redis Cluster 16384 — same idea. Splitting later is painful; over-provisioning partitions up front is cheap.

## CAP & Choosing SQL vs NoSQL
1. Of Consistency, Availability, and Partition-tolerance you can guarantee only TWO — but ONLY WHEN A PARTITION IS HAPPENING. The catch most people miss: CAP forces the trade-off only DURING a partition, not in normal operation.
2. Networks WILL partition, so a distributed system can't give up P. That leaves the real, only-under-partition choice as C vs A.
3. CP: during a partition, refuse requests that can't be made consistent (return errors / block) — stays consistent, sacrifices availability. AP: keep serving on both sides — stays available, but the two sides diverge and you reconcile later (eventual consistency).
4. When there's no partition a good system delivers BOTH C and A. PACELC adds the Else: even in normal operation you trade Latency vs Consistency.
5. LINEARIZABLE (reads always see the latest write, behaves like one copy — strongest/most expensive) → SEQUENTIAL/CAUSAL (respects causal order; concurrent ops may be seen in different orders) → READ-YOUR-WRITES/MONOTONIC (per-client guarantees on top of eventual) → EVENTUAL (replicas converge if writes stop — cheapest, most available).
6. KEY-VALUE (DynamoDB/Redis): O(1) get/put by known key, high throughput — sessions, carts. DOCUMENT (MongoDB): self-contained JSON aggregates read/written as a unit — profiles, catalogs. WIDE-COLUMN (Cassandra): partition-keyed rows, huge write throughput and time-series, query = your partition key. GRAPH (Neo4j): nodes+edges, cheap multi-hop traversal — social graphs, fraud rings.
7. Denormalization pre-joins by duplicating data (embed the author's name in every post). It buys fast, single-shot join-free reads. It costs WRITE AMPLIFICATION and UPDATE ANOMALIES — change the author's name and you fan out an update to every copy, or accept staleness. Normalize for write integrity, denormalize for read speed.
8. Whether you say "it depends on the workload" AND can then name the SPECIFIC attribute (consistency need, access pattern, relationships, scale) that decides it — not whether you memorized the CAP acronym.

## App-Tier Data Patterns
1. Opening a DB connection is expensive (TCP + TLS + auth + session setup) and databases cap total connections, so you can't open one per request under load. A pool keeps a small set of live connections and hands them out/back — it's a semaphore on a scarce resource (DB connections).
2. Too many app instances × too-large pools: the aggregate connection demand exceeds what Postgres allows, so it runs out of connections.
3. Fetch N parents, then loop and fire one query PER parent to get its children: 1 + N round trips. Each round trip is latency, so N+1 of them is a p99 disaster. It's the #1 ORM performance bug.
4. Fetch the children in ONE query with a JOIN or `WHERE id IN (...)` (or a `GROUP BY`), then stitch in memory — a constant number of round trips. The demo drops 6 queries to 2 for the same result.
5. READ: check cache; on HIT return it; on MISS load from DB, populate the cache, return. WRITE: update the DB and INVALIDATE (or update) the cache entry. The gotcha is invalidation — forget to invalidate on write and you serve stale reads.
6. You must "update the DB AND publish an event" atomically, but the DB and the message broker are two separate systems with no shared transaction. Write the DB then crash before publishing and the event is lost.
7. In the SAME local transaction, write the business row AND an `outbox` row (both commit or neither does). A separate relay reads unpublished outbox rows, delivers them, and marks them sent — no window where the row exists but the event was lost.
8. IDEMPOTENT. A crash after publish but before marking re-sends the event, so consumers must dedupe on an IDEMPOTENCY KEY — applying the same event twice has the same effect as once.

## Postgres: Single Node to Cluster
1. Tune/enlarge the box (vertical first — more RAM/NVMe/cores, tuning) → add streaming replicas for reads & HA → quorum sync for RPO=0 → automate failover → only THEN shard. Saying it in this order sounds operational.
2. The WAL (write-ahead log). Every change is written to the WAL as records addressed by an LSN (a monotonically increasing byte offset); replication is literally shipping the WAL (walsender → walreceiver).
3. A slot makes the primary REMEMBER the last LSN a standby confirmed and REFUSE to recycle WAL the standby hasn't consumed — so a briefly-disconnected standby doesn't fall off the end and need a rebuild. Sharp edge: if that standby stays DOWN, the primary retains every WAL segment forever and the DISK FILLS UP. Bound it with `max_slot_wal_keep_size`.
4. Quorum commit: the transaction is durable once ANY ONE of the listed standbys confirms, so one slow standby can't block commits — bounds data loss without paying the slowest-standby tax every write.
5. That the standby has APPLIED (not just received) the WAL before commit returns, so a read on that standby is read-your-writes safe.
6. FENCING, not promotion (promotion is one command, `pg_promote()`). The danger is SPLIT-BRAIN — an old primary that was only network-partitioned, not dead, keeps accepting writes and diverges. You can't solve this inside Postgres; you need an external source of truth.
7. Patroni stores a LEADER LEASE in a DCS (etcd/Consul/ZooKeeper, Raft-backed); only the lease holder is primary, and a node that loses the lease demotes itself (a watchdog kills it if it can't). On failover the new primary starts a new TIMELINE so the old primary's divergent WAL can never be replayed by mistake.
8. No — core Postgres does NOT shard writes. Declarative partitioning splits ONE table by range/hash/list but all partitions live on ONE node (buys pruning, cheaper VACUUM, fast partition drop). Citus (an extension) distributes shards across WORKER nodes via a coordinator for real write scale-out — at the cost of cross-shard joins/txns and a distribution-key choice with the same hot-key/resharding pain.
9. The change is applied to a heap page in shared_buffers (now "dirty"); a WAL record is appended to `wal_buffers`; at COMMIT the WAL up to the commit record is fsync'd to disk; walsender streams those bytes to standbys; dirty heap pages are written back LAZILY by the checkpointer/bgwriter, NOT at commit. Durability comes from the WAL fsync, not the data-page write — "write-ahead" is literal: the log record is durable before the page it describes.
10. TORN PAGES: if the OS crashes mid-write and only part of an 8KB page reached disk, a delta can't be safely applied to a half-written page. So the FIRST change to a page after a checkpoint is logged as a FULL PAGE IMAGE (the whole 8KB), which redo can restore from. Cost signature: WAL volume SPIKES right after every checkpoint, since every touched page pays a full-image toll once per checkpoint cycle.
11. Postgres never overwrites in place. Each tuple carries `xmin` (the xid that created it) and `xmax` (the xid that deleted/superseded it, 0 if live); a snapshot decides visibility, so readers never block writers. The mess: an UPDATE writes a NEW tuple and marks the old one dead → DEAD TUPLES (bloat) that VACUUM must reclaim. Postgres has NO clustered index — indexes point at a `ctid` (physical page/offset), so a non-HOT UPDATE must fix every index. A HOT (Heap-Only Tuple) update is the escape: if no INDEXED column changed AND the new version fits on the SAME page, the new version chains off the old and NO index is touched.
12. XIDs are 32-bit, compared MODULO 2^31, so "older/newer" is a rolling window. VACUUM must FREEZE old tuples before their xid gets ~2^31 old. If autovacuum can't keep up — because a long transaction, an idle-in-transaction session, an abandoned replication slot, or an idle prepared transaction pins the oldest xmin so nothing newer can be frozen — `age(datfrozenxid)` climbs; Postgres first WARNS, then REFUSES writes, then requires a single-user-mode VACUUM. Prevention: alert on `age(datfrozenxid)` well before 200M and never leave those pins around.
13. PHYSICAL (streaming) ships WAL BYTES: byte-identical replica, SAME major version, whole cluster — the basis of HA/read replicas and Patroni. LOGICAL DECODES the WAL into ROW CHANGES on selected tables: works ACROSS major versions, can replicate a SUBSET into a differently-shaped target — the basis of CDC/Debezium and zero-downtime major-version upgrades. Same WAL, two consumers: one wants the bytes, one wants the meaning.
14. `off` (returns before even the local WAL fsync) → `local` (local fsync only) → `remote_write` (a sync standby has RECEIVED it into its OS) → `on`/default (a sync standby has FLUSHED it to disk) → `remote_apply` (a sync standby has APPLIED it, so a read there sees it). `off`/`local` never wait on a standby; `remote_write`/`on`/`remote_apply` all do — progressively more of the pipeline.

## MariaDB & Galera Cluster
1. (1) ASYNC primary/replica (classic MySQL topology): single primary streams the binlog to replicas. (2) GALERA: SYNCHRONOUS, MULTI-PRIMARY — every node accepts writes and there is no failover step. Fundamentally: single-writer-with-failover vs any-node-writes-with-certification.
2. The BINLOG (binary log) records committed changes; replicas pull binlog events and apply them. Positions are tracked by GTID (global transaction id) so a replica can be repointed at a new primary without hand-counting log offsets.
3. A transaction isn't truly applied everywhere before commit, but its effects are REPLICATED and a cluster-wide COMMIT/ABORT decision is made before the client is told "committed." Guarantees: no committed transaction is ever lost, and every node makes the SAME decision.
4. On commit a node bundles the transaction's changes into a WRITE-SET (modified rows + their primary keys) with a global SEQNO and broadcasts it. Every node certifies it: does it conflict (same key) with a transaction that committed AFTER this txn's snapshot? Lower seqno wins; the loser is ABORTED.
5. Because the input — the totally-ordered stream of write-sets — is identical on every node, every node runs the same deterministic certification check and reaches the identical verdict with no further coordination. That's why it scales better than a chatty lock-based protocol.
6. It returns a DEADLOCK error to the client, who RETRIES. That makes Galera optimistic concurrency control cluster-wide — conflict handling is pushed to the app.
7. On a network partition only a component holding a QUORUM (> half the votes) stays Primary and keeps serving; a minority goes non-primary and refuses writes rather than diverge. A 2-node cluster split 1|1 has NO majority, so both halves stop — useless for HA. Run 3 nodes (or 2 + garbd, an arbitrator that votes but stores no data).
8. Costs: HOT ROWS written on multiple nodes maximize certification conflicts → rollbacks/retries (route a hot entity to one node); FLOW CONTROL makes the whole cluster run at the SLOWEST node's pace; big/long transactions replicate as one large write-set and hurt. Pick Galera for spread-out, low-contention writes with zero-failover HA; Postgres+Patroni for a clean single-primary write path where you accept an orchestrated failover.
9. 2PC (Day 18b) broadcasts a PREPARE, collects a ROUND OF VOTES, then broadcasts the decision — a network round trip plus a coordinator that blocks if it dies mid-protocol. Galera has NO voting round: the group communication layer delivers writesets in TOTAL ORDER, and each node runs the IDENTICAL deterministic certification FUNCTION locally, reaching the same verdict with zero extra messages. It's a computation over an agreed sequence, not a vote.
10. (1) the GTID `<cluster_uuid>:<seqno>` — a CLUSTER-WIDE, totally-ordered position (NOT MySQL async replication's per-origin-server `<server_uuid>:<n>`; the Galera seqno is one global sequence for the whole cluster); (2) a KEY IMAGE — hashes of the touched rows, just enough to detect key overlap for certification; (3) the ROW CHANGES themselves, to actually apply on the other nodes.
11. Writesets are DELIVERED to every node (and certified) before commit returns, but APPLIED asynchronously by the peers' applier threads afterward. So commit on node A, immediately read the same row on node B, and B may not have applied it yet — a STALE read of your own write. `wsrep_sync_wait` (a bitmask; `=1` covers reads) makes B drain its apply queue up to the cluster's current position before serving the read — read-your-writes, paid in latency. Same delivered-vs-applied gap as Postgres `remote_apply`.
12. Each node keeps recent writesets in a fixed-size ring buffer, the GCACHE (`gcache.size`, default 128M). IST (Incremental State Transfer): the joiner's last seqno is still in a donor's GCache, so just stream the missing writesets — seconds. SST (State Snapshot Transfer): the joiner is new or its seqno aged out of every GCache, so copy the ENTIRE database from a donor (mariabackup/rsync) — minutes-to-hours, and the donor is degraded while serving it. Size `gcache.size` ≥ write throughput × worst expected node downtime, or a short restart becomes an hour-long SST.
13. TOI (Total Order Isolation, default): the DDL is injected into the SAME total order as writesets and runs on ALL nodes at that position — consistent and simple, but holds a cluster-wide lock for the WHOLE ALTER (a 40-min ALTER freezes writes cluster-wide for 40 min). RSU (Rolling Schema Upgrade): desync one node, run the DDL locally, resync, repeat node-by-node — the cluster stays writable, but the schema is temporarily DIFFERENT across nodes so the change MUST be backward compatible (add a nullable column; never drop/rename mid-roll). For a big live ALTER: RSU or an external tool (gh-ost/pt-online-schema-change).
14. `wsrep_flow_control_paused` — the fraction of time replication was paused by flow control; must be ~0, and non-zero means the cluster is running at the slowest node's pace. Multi-primary is run SINGLE-WRITER behind a VIP because writing the same HOT ROWS on multiple nodes maximizes certification conflicts (the later txn loses with a deadlock error); pinning a contended entity's writes to one node makes conflicts impossible while the others stay synchronous hot standbys. Multi-primary is for spreading UNRELATED writes, not contending on the same rows.

## Connection Pools & Failover
1. Opening a connection costs a TCP handshake + (usually) TLS + DB auth + session setup — paid on every request if you open-per-request — and the DB has a hard `max_connections` ceiling with real memory per backend. A pool pre-establishes a small set and lends them out. The one rule: `borrow() → use → RETURN it (never close it)` — the next borrower reuses the already-open, already-authenticated socket. Reuse is the entire point.
2. The pool's existing connections are live TCP sockets that still physically terminate on the OLD node; a VIP failover only moves NEW connections. Nothing told the old sockets the node was gone, and with no `socketTimeout`, each thread that borrowed one blocked inside `recv()` for the OS default (which can be MINUTES). Those connections never returned, the pool exhausted, new borrows failed, and the whole service went down — one fresh TCP connect from a healthy node. Observed RTO was set by the CLIENT's blindness, not the DB's actual promotion time.
3. It bounds the max quiet time allowed on an ESTABLISHED connection between packets, converting an infinite hang on a dead peer into a fast, bounded failure instead of waiting for the OS default. It's highest-leverage because it's the difference between "unbounded hang" and "bounded, known window"; everything else just narrows the blast radius further. Size it: slowest LEGITIMATE query's p99.9 plus headroom (too low kills slow-but-fine queries; too high stalls the failover).
4. Both — that's the point. It proactively retires a connection once it hits this age even if it looks fine, forcing periodic DNS/VIP re-resolution and catching slow leaks (hygiene). It DOUBLES as the ceiling on how long the pool can cling to a node that's no longer correct — even when `socketTimeout` never fires because the old node went SILENT instead of actively resetting the connection.
5. Validate-on-every-borrow adds a network round trip to EVERY single query forever, to protect against a RARE event (failover). The better trade: a bounded `maxConnectionAge` (no connection survives too long unchecked) plus a periodic `validationInterval` (only re-validate a connection that's gone quiet longer than the interval) — bounded staleness paid in the common case, not a permanent tax on every call.
6. It's how long a thread will WAIT for a free connection before giving up. Without it, a burst of demand queues threads forever instead of failing fast and shedding load — so a request that can't get a connection fails quickly rather than piling up.
7. A background sweep (every `evictionInterval`) that: evicts idle connections past `minIdleTime`; retires + replaces connections past `maxConnectionAge`; tops the pool back up to `minSize`/caps at `maxSize`; and reclaims BORROWED-and-never-returned connections (leaks) past a leak-detection threshold. It's what makes the pool self-healing instead of monotonically decaying — the app doesn't have to do anything right.
8. SERVER-SIDE (LVS/IPVS at Layer 4 + `keepalived`): the app connects to one stable VIP forever; a keepalived pair health-checks backends and speaks VRRP, FLOATING (re-ARPing) the VIP to the standby on failure. Transparent — no special driver — but adds a hop and a component to run, and it's exactly why STALE SOCKETS are a risk (the client is never told anything changed). CLIENT-SIDE (Redis Sentinel, Kafka bootstrap+metadata, ZK/etcd watches): the client asks a discovery service "who's primary now?" and reconnects when the answer changes — needs a topology-aware driver but skips the hop and can also route reads to replicas. Pick server-side for protocol-agnostic transparency; client-side when a discovery-aware library already exists for your store.
