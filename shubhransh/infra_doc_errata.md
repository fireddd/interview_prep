# Errata — "Infrastructure Learning" doc

Review of my personal Google Doc *Infrastructure Learning* (165 pp), done while porting
its content into the repo curriculum (`dbms/`, `infra/`).

The doc is genuinely strong — the Redis, Flink-watermark, and MariaDB/Galera-operations
sections are better than most published material, and the "what to monitor" tables are the
kind of detail that separates someone who has *run* a system from someone who has read
about it.

What follows is everything I found that is **wrong**, not merely incomplete. These matter
because each one is a place an interviewer will push, and a confident wrong answer is worse
than "I'm not sure." Every correction below is now taught correctly in the repo, with a
pointer to where.

**How to read this:** *Doc says* → what my notes claim. *Actually* → the correct version.
*Why it matters* → the follow-up question that exposes it.

---

## A. Aerospike

**1. The hash comes before the bit-slice, not after.**
- *Doc says:* "you take the first 12 bits of the key and then take a hash to determine which partition."
- *Actually:* the client hashes `(namespace, set, key)` with RIPEMD-160 into a 20-byte **digest**, and 12 bits **of the digest** select one of 4096 partitions. (The doc gets this right in the Indexes section and contradicts itself in Data Distribution.)
- *Why it matters:* the whole point is that partition assignment is uniform regardless of key structure. Slicing raw key bits would put all keys with a common prefix in one partition.

**2. Partition masters are NOT elected. This is the big one.**
- *Doc says:* "one of the nodes will run the paxos and elect a new leader for the partition."
- *Actually:* the **succession list** for each partition is computed **deterministically** by hashing `(partition_id, node_id)` and sorting. Every node and every client derives the identical list from the same membership. When the master dies, the next node in the list simply *is* the master — no vote, no consensus round, no leader election. Paxos is used **only for cluster membership** (agreeing on which nodes are in the cluster, which bumps the cluster key / partition version).
- *Why it matters:* "how long does partition failover take?" The honest answer is "as long as it takes to agree on membership; mastership itself is free." If you say Paxos elects partition leaders you'll be asked how 4096 concurrent elections don't melt the cluster — and you'll have no answer, because they don't happen.

**3. The primary index is not a hash table, and not a B-tree.**
- *Doc says:* the Index Comparison table lists Primary Index → "Hash Table"; Request Routing says "it will now query the B tree for the given key."
- *Actually:* digest → partition is a hash; **within** the partition the index is a set of **sprigs** — shallow red-black trees. The doc's own Sprigs section says this. Secondary indexes are B-trees.
- *Why it matters:* sprigs are the interesting answer (shallower trees, finer-grained locking, parallel scan). Saying "hash table" throws away the good story.

**4. Secondary indexes live in RAM, not on disk.**
- *Doc says:* Secondary Index → "Stored In: Disk (cached in RAM)."
- *Actually:* in-memory by default. (Newer versions offer `sindex-type flash` as an opt-in.)

**5. Aerospike's geospatial index is not an R-tree.**
- *Doc says:* Geospatial Index → "R-Tree (or similar spatial structure)."
- *Actually:* geohash/cell-based, built on top of the ordinary secondary index. (PostGIS and SQLite use R-trees; Aerospike does not. See `dbms/phase3_indexing/content/day_13b_spatial_indexes_rtree.py` for what an R-tree actually is.)

**6. "Stores every version" overstates it — there is no MVCC.**
- *Doc says:* "you store every version of the data and keep on increasing the version but from the application perspective you get only access to the latest version."
- *Actually:* writes are **log-structured / copy-on-write** into new blocks. Only ONE version is readable, ever. Old copies are dead bytes in old write blocks that the defragmenter reclaims. That is not multi-versioning; nothing can read an old version.

→ Now taught in `dbms/phase6_nosql/content/day_25b_aerospike_internals.py`.

---

## B. Transactions & databases

**7. The "lost update" example doesn't show a lost update.**
- *Doc says:* Txn1 `UPDATE sales SET quantity = quantity + 5`, Txn2 `UPDATE sales SET quantity = quantity + 10`, therefore "Txn1's update is overwritten."
- *Actually:* `SET quantity = quantity + 5` is an atomic read-modify-write **inside the engine**, and under row-level locking Txn2 would simply block until Txn1 commits. Both increments survive. That statement is the *fix* for lost update, not an instance of it.
- *The real lost update* needs the read and the write to be separate, with the new value computed by the **client**:
  ```
  T1: SELECT quantity -> 15          T2: SELECT quantity -> 15
  T1: UPDATE ... SET quantity = 20   T2: UPDATE ... SET quantity = 25   -- T1's +5 is gone
  ```
- *Why it matters:* this is the entire motivation for `SELECT ... FOR UPDATE` (pessimistic) and version-column CAS (optimistic). Getting the example backwards means you can't explain why either exists.

**8. The binlog is not written after the InnoDB commit.**
- *Doc says:* "Binary log ... Written after the transaction is committed in InnoDB."
- *Actually:* an internal **two-phase (XA) commit**: InnoDB **prepare** (redo written, marked prepared) → **binlog write + fsync** → InnoDB **commit**. The binlog write is the commit point. On crash recovery, a transaction that is prepared in InnoDB *and* present in the binlog is committed; prepared but absent from the binlog is rolled back.
- *Why it matters:* it's the reason a replica can never see a transaction the primary later rolls back, and it's what `sync_binlog` + `innodb_flush_log_at_trx_commit = 1` are actually buying. It's also why binlog group commit exists.

**9. "You need a non-blocking atomic commit → use 3PC" is bad advice.**
- *Doc says:* the decision table maps "You need non-blocking atomic commit" → 3PC.
- *Actually:* 3PC's non-blocking property holds only under a **synchronous network with fail-stop crashes**. Under a **network partition** it violates **atomicity**: pre-committed nodes commit, merely-prepared nodes abort. Blocking is a liveness bug; that is a safety bug, and it is strictly worse. Nobody ships 3PC.
- *The real answer:* keep 2PC and make the **coordinator fault-tolerant** by replicating its decision log through Paxos/Raft (Gray & Lamport, *Consensus on Transaction Commit*). That is what Spanner does. A coordinator crash then costs a leader election, not an unbounded stall.

**10. "Snapshot" is not an ANSI isolation level.**
- *Doc says:* lists Read Uncommitted / Read Committed / Repeatable Read / **Snapshot** / Serializable as "the isolation levels in DB."
- *Actually:* ANSI defines four (RU, RC, RR, Serializable). Snapshot isolation is a real and important level, but it comes from Berenson et al.'s critique of the standard — the same paper that points out the ANSI anomaly list is incomplete (it omits **lost update** and **write skew**, both of which SI still permits). Worth knowing that Postgres's `REPEATABLE READ` *is* snapshot isolation, and its `SERIALIZABLE` is SSI on top.
- The doc also never draws the anomaly × level grid, which is the thing that actually gets asked.

→ 2PC/3PC/Saga now taught in `dbms/phase4_transactions/content/day_18b_distributed_transactions.py`, including a runnable demo where 3PC diverges under partition.

---

## C. MariaDB / Galera

**11. Galera's GTID is cluster-wide, not per-node.**
- *Doc says:* "Each node maintains its own local sequence counter... Allocates a GTID = `<node_id>:<local_seqno>`."
- *Actually:* that's **MySQL's async replication GTID** (`<server_uuid>:<txn_seq>`). Galera's wsrep GTID is `<cluster_uuid>:<seqno>`, where the seqno is a **single cluster-wide counter** assigned by the group communication layer when the writeset is delivered in total order.
- *Why it matters:* the cluster-wide seqno *is* the total order. It's what makes certification deterministic. A per-node counter couldn't order anything.

**12. Certification is not a vote.**
- *Doc says:* "If the certification passes on all nodes, the original node commits. If any node detects a conflict, the transaction is aborted..." — which implies a round of cross-node communication.
- *Actually:* every node receives writesets in the **same total order** and runs the **same deterministic** check against its own certification index. They therefore all reach the identical verdict **independently, with no second round trip**. Only the originating node needs to tell the client.
- *Why it matters:* this is exactly why Galera is fast, and it's the crisp answer to "how is this different from 2PC?" (2PC needs a voting round; certification doesn't.)

**13. "Synchronous" → **virtually** synchronous.**
- *Doc says:* the comparison table says "Data Consistency: Synchronous (all nodes consistent)."
- *Actually:* the writeset is **delivered** synchronously (before commit returns) but **applied asynchronously** on the other nodes. Commit on node A, immediately read from node B, and you can miss your own write. `wsrep_sync_wait` forces B to drain its apply queue first.
- *Why it matters:* "so a read on any node after commit always sees the write?" — no, and knowing why is the whole point of the word *virtually*.

**14. TOI vs RSU is about DDL, not about ordering.**
- *Doc says:* "Total Order Isolation means that all the changes are applied in the same order to all the nodes."
- *Actually:* that describes **total order broadcast**, which Galera uses for every writeset. TOI and RSU are the two values of `wsrep_OSU_method`, i.e. **how a schema change (DDL) executes**. TOI injects the DDL into the same total order and runs it on all nodes at that position — consistent, but it holds a **cluster-wide lock for the whole ALTER**. RSU desyncs one node, runs the DDL locally, resyncs, and repeats — the cluster stays writable, but the schema is temporarily different across nodes, so the change must be backward compatible.
- *Why it matters:* "you need to add a column to a 500M-row table on a live Galera cluster — how?" TOI freezes writes for the duration. RSU is the answer.

**15. LVS advertises a VIP, not an anycast IP.**
- *Doc says:* "LVS advertises a anycast ip which the app connects to."
- *Actually:* a **virtual IP (VIP)** that floats between load balancers via **VRRP** (keepalived). Anycast is a routing-layer construct (the same address announced from multiple locations via BGP) and is a different thing entirely.

→ GCache/IST/SST, TOI vs RSU, `wsrep_*` metrics and the `wsrep_sync_wait` nuance are now in `dbms/phase5_scaling/content/day_22c_mariadb_galera_cluster.py`.

---

## D. Kafka

**16. Replication factor is bounded by brokers, not partitions.**
- *Doc says:* "[replication factor] can never be more than the number of partitions. If it is less than number of paritions, then some of the paritions don't need to have data."
- *Actually:* RF ≤ **number of brokers**. A topic with **1 partition and RF=3** is completely normal. Partitions and replicas are orthogonal: partitions split the data, replicas copy each partition.

**17. Followers do read and write — they just don't serve clients.**
- *Doc says:* "Replicas never read or write anything and are used to prevent data loss."
- *Actually:* each follower issues **fetch requests** to the leader and **appends to its own log** — that's precisely how it stays in the ISR. What it doesn't do is serve **producers**. (And since Kafka 2.4 / KIP-392, consumers *can* fetch from the closest replica for rack locality.)

**18. The partitioner is `murmur2(key) % numPartitions`, not `% (n-1)`.**
- *Doc says:* "hashed via murmur hash and mod (n-1) paritions."
- *Actually:* modulo the partition **count**. `% (n-1)` would never route to the last partition.

**19. Null-key messages are not round-robined (any more).**
- *Doc says:* "by default all the partition get messages in a round robin fashion."
- *Actually:* since Kafka 2.4 the default is the **sticky partitioner**: fill one partition's batch, then switch. Round-robin per record produced tiny batches and hurt throughput. Same uniform distribution over time, much better batching.

**20. Auto-commit is client-side and periodic, not broker-side on delivery.**
- *Doc says:* "Auto means: the kafka cluster automatically increases the committed offset as soon as it has sent the messages to the consumer."
- *Actually:* `enable.auto.commit=true` makes the **consumer** commit its current position **inside `poll()`**, at most every `auto.commit.interval.ms` (default 5s). The **broker never advances a group's offsets on delivery** — it has no idea whether you processed anything.
- *Why it matters:* the data-loss window with auto-commit is "up to 5 seconds of *processed-but-uncommitted*, and everything *committed-but-unprocessed*", which is a completely different failure story from "committed on send."

**21. ZooKeeper is gone.**
- *Doc says:* presents ZooKeeper as how Kafka works, with no caveat.
- *Actually:* **KRaft** (self-managed Raft quorum of controllers) is production-ready since 3.3, default for new clusters since 3.5, and **ZooKeeper was removed entirely in Kafka 4.0**. Talking about the ZK ensemble in 2027 will date you. Know it as history; lead with KRaft.

**22. Rebalance is only stop-the-world if it's eager.**
- *Doc says:* "during the rebalancing of the consumer group, none of the consumers... consumes any messages."
- *Actually:* true for the **eager** protocol. **Cooperative/incremental** rebalancing (KIP-429, `CooperativeStickyAssignor`) revokes only the partitions that must move; everyone else keeps consuming.

---

## E. Elasticsearch

**23. The ack rule on failure is stated backwards.**
- *Doc says:* "If during the replication the primary or replica node goes down then the client gets the ack."
- *Actually:* if a **replica** fails, the primary asks the master to remove it from the in-sync set, and **then** acks the client. If the **primary** fails, the request is **not** acked — the master promotes a replica and the client retries.

**24. Adding a node does not turn the cluster yellow.**
- *Doc says:* "let's say you add a node to a cluster, first the primary nodes will be rebalanced. Till the rebalancing is complete the cluster will be yellow."
- *Actually:* **yellow means unassigned replicas.** Shard **relocation** during a rebalance keeps the cluster **green** — the source copy keeps serving until the target copy is fully initialized, then the source is dropped. Adding capacity to a healthy cluster never degrades its health.
- *Why it matters:* "your cluster went yellow — what happened?" The answer is "a replica became unassigned" (a node holding replicas left, or `number_of_replicas` exceeds the nodes available), never "we're rebalancing."

**25. The ES section is duplicated verbatim** (once around the Kafka section, again after Pinot). Delete one.

→ Segments/translog/refresh, the coordinating→primary→replica stages, query-then-fetch, and cluster health are now in `dbms/phase6_nosql/content/day_29b_elasticsearch_distributed.py`.

---

## F. RabbitMQ

**26. A channel is not a TCP connection.**
- *Doc says:* "RMQ Channel: It is the TCP connection between the rmq client and server. 1 TCP connection can have multiple channels." (The two sentences contradict each other.)
- *Actually:* a channel is a lightweight **logical** connection **multiplexed over** one TCP connection. Channels are cheap; TCP connections are not. Channels are **not thread-safe** — one per thread.

**27. Classic mirrored queues (`ha-mode`) are removed.**
- *Doc says:* "ha-mode -> queue mirroring for leaders to replicas."
- *Actually:* classic mirrored queues were deprecated in 3.9 and **removed in RabbitMQ 4.0**. **Quorum queues** (Raft-based) are the replacement, and streams for high-throughput replay.

**28. TCP back-pressure is the receive window, not withheld ACKs.**
- *Doc says:* "You have a ack for each segment that you send over the network. If the rate are too high, you stop sending ack for the segments which slows down the publishing. ???" (the `???` in my notes was right to be suspicious)
- *Actually:* when a queue process stops granting **credits** to its channel, the channel stops granting to the connection reader, and the reader **stops reading the socket**. The OS receive buffer fills, the advertised **receive window** closes, and the publisher's `send()` blocks. TCP ACKs keep flowing; the *window* is what goes to zero.

---

## G. Flink & Pinot

**29. RocksDB is a state backend, not a distributed file system.**
- *Doc says:* "a distributed file system (e.g., RocksDB (it is just bounded by the disk of the cluster), HDFS, S3) for data storage."
- *Actually:* two separate things. **State backend** = where working state lives (`HashMapStateBackend` in heap, or `EmbeddedRocksDBStateBackend`, an embedded LSM KV store on local disk). **Checkpoint storage** = where snapshots are durably written (HDFS/S3). RocksDB is the former and is not distributed at all.

**30. Checkpoints alone don't give end-to-end exactly-once.**
- *Doc says:* "This is also how exactly once semantics is achieved because you are applying a change only once to the system."
- *Actually:* checkpoints give exactly-once **state**. End-to-end exactly-once additionally requires a **replayable source** (Kafka offsets stored *in* the checkpoint) **and a transactional or idempotent sink** (two-phase commit). Without the transactional sink you have at-least-once at the sink, no matter how good the checkpointing is.

**31. It's the "multi-stage" query engine, not "multiset."**
- *Doc says:* "Video 10: Multiset Query Engine."
- *Actually:* Pinot's **multi-stage query engine** (v2), which adds an intermediate exchange stage so it can do distributed joins and window functions.

---

## H. Smaller things

- **Redis quiz has holes:** Q8, Q15, Q24, Q28, Q41–42, Q48–51 are missing (numbering jumps). Answer A44 says lock release is "GET + DEL... 2 commands" while the body correctly says GET + compare + DEL = 3. Pick one.
- **Redis Set encoding:** the table shows `intset → hashtable` only. Since 7.2 small non-integer sets use a **listpack** too.
- **Aerospike delete + generation:** the doc says a delete increments the generation. For a *non-durable* delete the record is simply gone; it's the **tombstone** (durable delete) that carries the generation and LUT forward for conflict resolution.
- **Clock synchronization section is a two-line stub** ("Quartz clocks... can have defects. accuracy"). Given that the doc elsewhere relies on last-write-wins by timestamp (Aerospike AP mode, XDR conflict resolution) and quotes Kleppmann's Redlock critique, this is the section that ties them together: clock drift is *why* LWW silently loses writes and *why* Redlock is contested. Worth finishing.
- **Empty sections:** Kafka/ES/HBase/Flink/Pinot pop quizzes, HBase, Zookeeper, Cassandra, OpenTSDB, MongoDB, DynamoDB, Postgres, Hazelcast, Savepoints, Temporal, and the R-tree split algorithms (Quadratic/Linear/Exponential/R*) are headings with no body.

---

## What I'd fix first

1. **#2 (Aerospike partition mastership is deterministic)** and **#9 (3PC is not the answer)** — both are places where the doc would make me confidently say something an interviewer knows is wrong.
2. **#7 (the lost-update example)** — it undermines the concept it's meant to teach.
3. **#21 (ZooKeeper)** and **#27 (mirrored queues)** — both are *removed*, not merely dated. Interviewing in 2027 with 2019 facts reads badly.
4. **#20 (Kafka auto-commit)** and **#24 (ES yellow)** — the two most likely to come up as "what happened in production?" questions.
