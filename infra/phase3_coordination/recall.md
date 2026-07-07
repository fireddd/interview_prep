# Recall — Phase 3: Coordination

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track infra/phase3_coordination`.

## Day 08 — Apache ZooKeeper: coordination & consensus
- Q: What IS ZooKeeper (and what is it not), and how do writes vs reads behave?
  A: A coordination KERNEL, not a database: a small, in-RAM, strongly-consistent
     tree of znodes from which you BUILD election, locks, membership, and config.
     Writes go through a leader and commit only on a QUORUM (majority) via ZAB;
     reads are served locally (fast) and may be slightly stale unless you sync().
- Q: Why the specific combination ephemeral + sequential for election/locks,
     rather than a plain /leader key?
  A: A plain key needs a lock to avoid two winners and gives no auto-failover.
     EPHEMERAL ties a znode's life to a client SESSION (dies on heartbeat loss →
     automatic liveness cleanup). SEQUENTIAL appends a monotonic 10-digit counter
     giving a total FIFO order, so exactly one node is lowest (the leader/holder)
     and there's a deterministic successor — no tie-break race.
- Q: In the election recipe, why does each node watch only its predecessor
     instead of the leader?
  A: To avoid the thundering-herd. If all N nodes watch the leader, all N wake
     and re-check when it dies. Watching only your immediate predecessor means
     one node wakes per departure, and you re-evaluate whether you're now lowest.
- Q: How does ZooKeeper avoid split brain?
  A: Writes require a QUORUM (majority). A minority partition cannot commit
     writes or elect a leader, so at most one side makes progress. Odd ensemble
     size (3 tolerates 1, 5 tolerates 2) maximizes fault tolerance per node.
- Q: What's the first thing you monitor on ZooKeeper and why?
  A: Quorum/leader health. No quorum = no writes commit = everything downstream
     (Kafka controller, HBase master, etc.) freezes — the 3am page. Then
     outstanding requests, write latency (quorum + fsync bound), watch count, and
     session expiries (each expiry deletes ephemerals and re-triggers recipes).

## Day 09 — etcd: Raft consensus, MVCC KV, leases
- Q: Walk through how Raft commits a write, and what makes it safe from split
     brain.
  A: The write goes to the leader, which appends it to its log and sends
     AppendEntries to followers. Once a MAJORITY has persisted the entry, the
     leader advances its commit index, APPLIES it to the state machine (the KV),
     and returns success; followers apply on learning the commit index. A
     minority can neither elect a leader nor commit — so no split brain.
- Q: Why an ODD number of nodes?
  A: Fault tolerance is (N-1)/2: 3 tolerates 1, 5 tolerates 2. A 4th node raises
     the quorum requirement to 3 without improving tolerance over 3 — you pay
     latency for no gain. Odd sizes maximize tolerance per node.
- Q: What is etcd's MVCC/revision model and why does Kubernetes depend on it?
  A: A global revision bumps on every write; each key carries create_rev,
     mod_rev, and version. You can read at a past revision and WATCH from a
     revision forward to stream every change since (resumable, no missed events).
     That's exactly how the K8s API server does reliable watches (resourceVersion)
     and optimistic concurrency.
- Q: What is a lease, and how does it give you leader election?
  A: A lease is a TTL object; keys attached to it auto-delete on expiry unless
     the holder sends KeepAlive. Election: candidates try a put-if-absent under a
     lease; the winner holds the key while it keeps the lease alive, and if it
     dies the lease lapses, the key is deleted, and the next candidate wins.
     (etcd's analog of ZooKeeper ephemeral znodes.)
- Q: You stretched etcd across regions and writes got slow — why?
  A: Every write must be fsynced by a MAJORITY, so commit latency ≈ the RTT to
     the slowest node in the quorum. Cross-region RTT (tens of ms) makes every
     write crawl. Keep etcd in one low-RTT region on SSDs; etcd is brutally
     sensitive to disk and peer latency.

## Day 10 — HashiCorp Consul: service discovery, health checks, gossip
- Q: Consul spans three concerns — name them and which mechanism serves each.
  A: DISCOVERY ("where is a healthy instance of X?") via the catalog + health
     checks + DNS/HTTP, built on gossip (eventually consistent). COORDINATION
     ("who is leader / holds the lock?") via KV + sessions on Raft (linearizable).
     CONFIG ("current value of flag Y?") via the watchable Raft-backed KV. The
     discovery layer (gossip) and coordination layer (Raft) are deliberately
     separate.
- Q: How does Consul detect a failed node, and why gossip instead of central
     heartbeats?
  A: Serf/SWIM: each agent periodically pings a random peer; on no ack it asks K
     peers for an INDIRECT ping (ruling out a local blip); still nothing → mark
     SUSPECT and gossip it; if unrefuted → FAILED. Verdicts spread epidemically in
     O(log N) rounds. Central heartbeating is O(N) load on the servers and a
     bottleneck at scale; gossip distributes detection and scales to thousands.
- Q: What makes Consul's service discovery "health-aware," and what's the
     grace-period behavior?
  A: Discovery returns only instances whose checks are PASSING — clients are
     never routed to a dead backend. A critical instance is immediately excluded;
     if a check stays critical past deregister_critical_service_after, the
     instance is fully DEREGISTERED (removed from the catalog).
- Q: A healthy service briefly vanished from discovery during a network blip —
     why, and how do you tune it?
  A: A transient partition made gossip miss acks and flip the node to
     suspect/failed, or a flaky health check went critical, so discovery excluded
     it. Tune check interval/timeout and the deregister grace period, rely on
     indirect probes, and prefer "warning" over hard "critical" for blips —
     gossip trades instant knowledge for eventual, scalable knowledge.
- Q: When is Consul the wrong pick — and when do you reach for etcd/ZooKeeper
     instead?
  A: On plain Kubernetes (Service + CoreDNS + etcd already do discovery/state),
     as a real database or high-throughput KV (Raft quota/latency caveats), or
     when you only need locks/leader election for one system — etcd or ZooKeeper
     are lighter than standing up Consul's whole discovery/mesh stack.
