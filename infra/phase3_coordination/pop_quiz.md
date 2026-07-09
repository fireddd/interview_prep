# Pop Quiz — Infrastructure, Phase 3: Coordination

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech zookeeper`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## ZooKeeper — `day_08_zookeeper.py`
1. What IS ZooKeeper (and what is it NOT), and how do writes vs reads behave?
2. Explain the three znode flavors — persistent, ephemeral, sequential — and what each is for.
3. What is a watch, and what's the one-shot gotcha?
4. Walk the leader-election recipe from sequential-ephemeral znodes — and why watch only your predecessor?
5. How does the ephemeral node + session heartbeat give automatic failover?
6. How does ZooKeeper avoid split brain, and why an ODD ensemble size?
7. When should you NOT use ZooKeeper, and what do you reach for instead?
8. What's the first thing you monitor, and the 3am page?

## etcd — `day_09_etcd.py`
1. Walk through how Raft commits a write, and what makes it safe from split brain.
2. Why an ODD number of nodes?
3. What is etcd's MVCC/revision model, and why does Kubernetes depend on it?
4. What is a lease, and how does it express liveness / give you leader election?
5. How do etcd watches differ from ZooKeeper's?
6. When should you NOT use etcd, and what's the failure mode when you overfill it?
7. Why is etcd brutally sensitive to disk and cross-region latency, and what's the top metric?

## Consul — `day_10_consul.py`
1. Consul spans three concerns — name them and say which mechanism serves each.
2. How does Consul detect a failed node, and why gossip instead of central heartbeats?
3. What makes Consul's service discovery "health-aware," and what's the grace-period behavior?
4. What is Connect, and what does it add?
5. Why is the DNS interface the killer ergonomic?
6. When is Consul the wrong pick — and when do you reach for etcd or ZooKeeper instead?
7. A healthy service briefly vanished from discovery during a network blip — why, and what do you monitor?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## ZooKeeper
1. A coordination KERNEL, not a database: a small, in-RAM, strongly-consistent
   tree of ZNODES (a "distributed filesystem for small data") from which you BUILD
   election, locks, membership, and config. WRITES go through the leader and
   commit only on a QUORUM (majority) via ZAB, so they're totally ordered and
   linearized. READS are served LOCALLY by whatever server you're connected to —
   fast, but possibly slightly stale unless you call `sync()` first.
2. PERSISTENT: survives until explicitly deleted (config, structural nodes).
   EPHEMERAL: bound to the creating client's SESSION and auto-deleted when that
   session ends (liveness/membership). SEQUENTIAL: ZK appends a monotonically
   increasing 10-digit counter to the name, giving a total FIFO order (the basis
   for locks/election). You combine ephemeral + sequential for the recipes.
3. A watch is a ONE-SHOT notification a client sets on a znode
   (exists/getData/getChildren); when that znode changes, ZK fires the watch
   EXACTLY ONCE and you must RE-ARM it. The gotcha: because it's one-shot, changes
   between the fire and the re-arm can be missed, so recipes re-read state on every
   wake rather than trusting the notification alone.
4. Every candidate creates an EPHEMERAL SEQUENTIAL child under `/election`; the
   LOWEST sequence number is the leader. Each non-leader watches ONLY the child
   immediately before it. Watching just your predecessor avoids the THUNDERING
   HERD — if all N watched the leader, all N would wake and re-check on its death.
   When your predecessor's znode vanishes you re-check whether you're now lowest.
5. A client opens a SESSION with a negotiated timeout and sends heartbeats. If the
   ensemble hears nothing for the timeout, the session EXPIRES and every ephemeral
   znode it owns is deleted (and watches fire). So "the node is alive iff its
   session is alive" — a dead leader's ephemeral vanishes automatically and the
   next-in-line is woken, no human in the loop.
6. Writes require a QUORUM (majority), so a minority partition can neither commit
   writes nor elect a leader — at most one side makes progress, no split brain. An
   ODD size maximizes fault tolerance per node: 3 tolerates 1 failure, 5 tolerates
   2; a 4th node raises the quorum to 3 without improving tolerance over 3.
7. NOT as a database or message queue — znodes are KB-scale and the whole dataset
   lives in RAM on every server, so high write throughput or big values melt it
   (use Postgres/Cassandra or Kafka). NOT for service discovery at scale with
   health checks + DNS — that's Consul's or etcd's job (Day 09/10); ZK has
   membership but no built-in health-checking.
8. QUORUM / LEADER health first: no quorum = no writes commit = everything
   downstream (the Kafka controller, HBase master, etc.) FREEZES — that's the 3am
   page. Then outstanding requests, write latency (bounded by quorum + fsync),
   watch count (runaway = a client bug/herd), and session expiries (each one
   deletes ephemerals and re-triggers elections/locks).

## etcd
1. The write goes to the LEADER, which appends it to its log and replicates via
   AppendEntries. Once a MAJORITY has persisted the entry, the leader marks it
   COMMITTED, APPLIES it to the state machine (the KV store), and returns success;
   followers apply on learning the commit index. A minority can neither elect a
   leader (needs majority votes) nor commit — so there's no split brain, and any
   future leader is guaranteed to already hold every committed entry.
2. Fault tolerance is (N-1)/2: 3 tolerates 1, 5 tolerates 2. A 4th node raises the
   quorum requirement to 3 without improving tolerance over 3 — you pay latency
   for no gain. Odd sizes maximize tolerance per node.
3. etcd keeps a global, monotonically increasing REVISION that bumps on EVERY
   write; each key carries `create_revision`, `mod_revision`, and `version`. You
   can read a key AT a past revision and WATCH from a revision forward to stream
   every change since — resumable, no missed events. That's exactly how the K8s
   API server does reliable watches (the `resourceVersion` you see in kubectl) and
   optimistic concurrency (compare-and-swap on `resourceVersion`).
4. A lease is a TTL-bearing object; keys attached to it are AUTO-DELETED when it
   expires unless the holder sends periodic KeepAlive. It's etcd's analog of
   ZooKeeper's ephemeral nodes. Election: candidates attempt a put-if-absent under
   a lease; the winner holds the key while it keeps the lease alive, and if it
   dies the lease lapses, the key is deleted, and the next candidate wins.
5. ZooKeeper watches are ONE-SHOT (fire once, must re-arm, can miss changes in the
   gap). etcd watches are STREAMING and RESUMABLE from a revision — the client
   watches a key or prefix from a revision and etcd streams every subsequent
   PUT/DELETE with its revision, so no events are missed even across a reconnect.
6. NOT as a general database or for large values / high write throughput: etcd has
   a default DB SIZE QUOTA (~2 GiB, sometimes raised to 8) and every write is a
   Raft round-trip + fsync. Blow the quota and the cluster drops into a READ-ONLY
   maintenance alarm until you compact and defrag. Bulk/high-churn data (metrics,
   logs, per-request state) balloons the Raft log and MVCC history — use a TSDB or
   Kafka instead.
7. Raft acks a write only after a MAJORITY has FSYNCED it to the WAL, so commit
   latency ≈ the RTT to the slowest node in the quorum plus disk fsync time.
   Cross-region RTT (tens of ms) makes every write crawl and can trigger election
   flapping; slow disks do the same. Keep etcd in one low-RTT region on SSDs. The
   top metric is HAS-LEADER (`etcd_server_has_leader`): no leader => no writes
   commit => the whole K8s control plane stalls — the 3am page.

## Consul
1. DISCOVERY ("where is a healthy instance of X?") via the catalog + health checks
   + DNS/HTTP, built on GOSSIP (eventually consistent). COORDINATION ("who is
   leader / holds the lock?") via KV + sessions on RAFT (linearizable). CONFIG
   ("current value of flag Y?") via the watchable Raft-backed KV. The discovery
   layer (gossip) and coordination layer (Raft) are deliberately SEPARATE.
2. Serf/SWIM gossip: each agent periodically PINGs a random peer; on no ack it
   asks K other peers for an INDIRECT ping (to rule out a local blip); still
   nothing => mark SUSPECT and gossip it; if unrefuted => FAILED. Verdicts spread
   epidemically in O(log N) rounds. Central heartbeating is O(N) load on the
   servers and a bottleneck at scale; gossip distributes detection and scales to
   thousands of nodes.
3. Discovery returns ONLY instances whose checks are PASSING (HTTP/TCP/gRPC/script
   or a self-reported TTL check) — clients are never routed to a dead backend. A
   CRITICAL instance is immediately excluded from results; if it stays critical
   past `deregister_critical_service_after`, Consul fully DEREGISTERS it from the
   catalog.
4. Connect is Consul's SERVICE MESH: sidecar proxies (Envoy) get identity-based
   mTLS certificates from Consul and enforce INTENTIONS (service-to-service authz:
   "web may talk to db"). Traffic is encrypted and authorized by SERVICE IDENTITY,
   not IP — but the sidecars are real operational weight, so adopt the mesh only
   when you need it.
5. Any app can resolve `web.service.consul` over plain DNS and get back only
   HEALTHY instances — zero client library required. Health-aware routing with no
   code change in every app is the ergonomic that makes discovery frictionless
   (HTTP `/v1/health/service/web?passing` is the richer equivalent).
6. On plain KUBERNETES the built-in Service/Endpoints + CoreDNS already do
   discovery and etcd already holds state, so Consul is redundant unless you
   specifically want its mesh or multi-cluster/multi-runtime discovery. It's not a
   strongly-consistent database or high-throughput KV (same Raft quota/latency
   caveats as etcd). And if you only need LOCKS / leader election for one system,
   etcd (Day 09) or ZooKeeper (Day 08) are lighter than standing up the whole
   Consul discovery/mesh stack.
7. A transient partition made gossip miss acks and flip the node to
   suspect/failed, or a flaky health check went critical, so discovery EXCLUDED a
   healthy instance — gossip trades instant knowledge for eventual, scalable
   knowledge. Monitor Serf/gossip health (`consul.serf.member.failed`, memberlist
   health score) for FALSE deregistrations, the health-check status distribution
   (passing/warning/critical per service), and Raft leader health on the servers.
   Tune check interval/timeout and the deregister grace period, and prefer
   "warning" over hard "critical" for blips.
