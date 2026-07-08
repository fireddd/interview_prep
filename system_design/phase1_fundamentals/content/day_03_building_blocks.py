"""
=============================================================================
Day 3 — The Building-Blocks Catalog
=============================================================================

Probed at: Uber, DE Shaw, Amazon, Google, Meta, Airbnb — the shared vocabulary
of every design round.

Almost every system design is assembled from the same ~10 primitives. If you can
name each one, say in a single line WHEN you reach for it and the ONE tradeoff it
forces, you can compose an architecture on the fly instead of reinventing it. The
gotcha interviewers probe: candidates who sprinkle components ("add a queue, add
a cache") without being able to justify WHEN each helps and what it COSTS.

This file is a testable REGISTRY of building blocks — each with a crisp
"what / when / tradeoff" — plus a tiny in-process model of two of them (a
load-balancer routing policy and a read-through cache) so a tradeoff shows up in
the numbers, not just prose. These are SIMULATIONS of the behaviour, not real
Nginx/Redis.

-----------------------------------------------------------------------------
THE CATALOG AT A GLANCE
-----------------------------------------------------------------------------
    client
       |
    [ CDN ]                 static/edge cache, close to the user
       |
    [ API Gateway ]         one front door: auth, rate-limit, routing
       |
    [ Load Balancer ]       spread traffic across a stateless app tier
       |
    [ App servers ] ---> [ Cache ]          hot data in RAM, read fast
       |     \
       |      ---------> [ Message Queue ]   decouple + absorb bursts (async)
       |
    [ Database ]           the source of truth (SQL or NoSQL)
    [ Blob store ]         big immutable objects (images, video, backups)
    [ Search index ]       full-text / faceted queries the DB is bad at
    [ Coordination svc ]   locks, leader election, config (ZooKeeper/etcd)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


# --- The registry: one entry per building block ------------------------------

@dataclass(frozen=True)
class Block:
    """One building block: what it is, when to reach for it, the one tradeoff."""
    name: str
    what: str
    when: str
    tradeoff: str
    examples: str


CATALOG: dict[str, Block] = {
    "load_balancer": Block(
        name="Load Balancer",
        what="Distributes incoming requests across a pool of identical servers; "
             "L4 routes by IP/port, L7 by HTTP content (path, header, cookie).",
        when="The moment you have >1 app server — to scale horizontally, survive "
             "a node death, and roll deploys without downtime.",
        tradeoff="Adds a hop (latency) and is itself a point of failure — it must "
                 "be made HA (pair + health checks), and it wants a STATELESS app "
                 "tier or you're forced into sticky sessions.",
        examples="Nginx, HAProxy, AWS ELB/ALB, Envoy",
    ),
    "cache": Block(
        name="Cache",
        what="An in-memory key-value store in front of a slower backing store, "
             "holding the hot working set for microsecond reads.",
        when="Read-heavy workloads with a skewed hot set (a few keys get most of "
             "the reads), or to shield an expensive computation / DB query.",
        tradeoff="Introduces a SECOND copy of the truth -> staleness and cache-"
                 "invalidation problems; a cold cache or a stampede on a popular "
                 "miss can hammer the DB. Bounded memory forces an eviction policy.",
        examples="Redis, Memcached (Ristretto/Caffeine in-process)",
    ),
    "cdn": Block(
        name="CDN (Content Delivery Network)",
        what="A geographically distributed edge cache for static/cacheable "
             "content served from a POP near the user.",
        when="Serving images, video, JS/CSS, or any cacheable response to a global "
             "audience — cut latency and offload origin bandwidth.",
        tradeoff="Invalidation is slow/costly and eventual (TTL or purge); "
                 "poorly suited to highly personalized or rapidly-changing data. "
                 "Another vendor/system to operate.",
        examples="Cloudflare, Akamai, CloudFront, Fastly",
    ),
    "message_queue": Block(
        name="Message Queue",
        what="A durable buffer between producers and consumers that decouples "
             "them in time; work is enqueued and processed asynchronously.",
        when="Smooth out bursts (backpressure), decouple services, run slow work "
             "off the request path (email, thumbnails), or fan out events.",
        tradeoff="Adds async complexity: ordering, at-least-once duplicates (need "
                 "idempotent consumers), retries, DLQs, and end-to-end latency. "
                 "It's now another stateful system to keep alive.",
        examples="RabbitMQ, AWS SQS; Kafka/Pulsar for a durable log",
    ),
    "database": Block(
        name="Database",
        what="The durable source of truth. SQL (relational, ACID, joins) vs NoSQL "
             "(KV/document/wide-column/graph, tuned to an access pattern).",
        when="Always — the question is WHICH: strong consistency + rich queries "
             "-> SQL; massive scale + a known point-lookup pattern -> NoSQL.",
        tradeoff="SQL: rich queries + transactions but harder to shard/scale "
                 "writes. NoSQL: horizontal scale + fast known queries but weaker "
                 "consistency, no joins, and the schema is frozen to one access "
                 "pattern.",
        examples="Postgres/MySQL (SQL); DynamoDB, Cassandra, MongoDB (NoSQL)",
    ),
    "blob_store": Block(
        name="Blob / Object Store",
        what="Cheap, durable, effectively-infinite storage for large immutable "
             "objects addressed by key (not queried by content).",
        when="Images, video, backups, logs, ML datasets — anything big you write "
             "once and read by id. Store the blob here, a URL/metadata in the DB.",
        tradeoff="No querying beyond the key, higher per-op latency than a DB, "
                 "and eventual-consistency semantics on some operations. Not for "
                 "small hot records or anything you filter/sort by fields.",
        examples="Amazon S3, Google Cloud Storage, Azure Blob, MinIO",
    ),
    "search_index": Block(
        name="Search Index",
        what="An inverted index for full-text, fuzzy, faceted, and ranked queries "
             "that a row store answers slowly or not at all.",
        when="'Search this text', typeahead, filter-by-many-facets, relevance "
             "ranking — offload these from the primary DB.",
        tradeoff="A DERIVED store you must keep in sync with the DB (dual-write / "
                 "CDC pipeline) -> eventual consistency and operational weight; "
                 "not a system of record.",
        examples="Elasticsearch/OpenSearch, Apache Solr, Lucene",
    ),
    "coordination_service": Block(
        name="Coordination Service",
        what="A strongly-consistent (consensus-backed) store for small critical "
             "metadata: locks, leader election, membership, config, service "
             "discovery.",
        when="You need exactly-one leader, a distributed lock, or a consistent "
             "view of cluster membership/config across many nodes.",
        tradeoff="Consensus = low throughput and latency cost; it's for a little "
                 "bit of critical coordination state, NOT bulk data. Over-relying "
                 "on it (e.g. per-request locks) becomes the bottleneck.",
        examples="ZooKeeper, etcd, Consul (Raft/ZAB under the hood)",
    ),
    "api_gateway": Block(
        name="API Gateway",
        what="A single front door for clients that centralizes cross-cutting "
             "concerns: auth, rate limiting, routing, TLS, request shaping.",
        when="A microservices backend where you don't want every service to "
             "re-implement auth/rate-limiting, and clients want one endpoint.",
        tradeoff="Another hop and a potential bottleneck / single choke point; if "
                 "it does too much it becomes a distributed monolith. Must be HA "
                 "and kept thin.",
        examples="Kong, AWS API Gateway, Apigee, Envoy/Ambassador",
    ),
}


def block(name: str) -> Block:
    """Look up one building block by key (importable, testable)."""
    return CATALOG[name]


def blocks_for_symptom(symptom: str) -> list[str]:
    """Map a design SYMPTOM to the blocks you'd reach for — the 'when' index.

    A tiny decision aid: given a problem phrase, return candidate block keys.
    """
    index = {
        "read-heavy": ["cache", "cdn"],
        "global-users": ["cdn"],
        "bursty-writes": ["message_queue"],
        "slow-work-on-request-path": ["message_queue"],
        "many-app-servers": ["load_balancer"],
        "full-text-search": ["search_index"],
        "large-media": ["blob_store"],
        "leader-election": ["coordination_service"],
        "distributed-lock": ["coordination_service"],
        "cross-cutting-auth": ["api_gateway"],
    }
    return index.get(symptom, [])


# --- Tiny in-process MODEL 1: load-balancer routing policies -----------------
# Not a real LB — just enough to show round-robin vs hash tradeoffs numerically.

class RoundRobinBalancer:
    """Even spread, ignores request identity (no session affinity)."""

    def __init__(self, servers: list[str]):
        self._servers = list(servers)
        self._i = 0

    def route(self, _request_key: str) -> str:
        s = self._servers[self._i % len(self._servers)]
        self._i += 1
        return s


class HashBalancer:
    """Same key -> same server (sticky by content), at the cost of even spread."""

    def __init__(self, servers: list[str]):
        self._servers = list(servers)

    def route(self, request_key: str) -> str:
        # Stable hash so routing is reproducible across runs (no PYTHONHASHSEED).
        import hashlib
        h = int.from_bytes(hashlib.sha1(request_key.encode()).digest()[:4], "big")
        return self._servers[h % len(self._servers)]


# --- Tiny in-process MODEL 2: read-through cache with hit/miss accounting -----

class ReadThroughCache:
    """A read-through cache over a 'slow' backing store, counting hits/misses.

    Demonstrates the cache tradeoff: hits are cheap, but a cold cache pays every
    miss down to the store. This is an in-process SIMULATION, not real Redis.
    """

    def __init__(self, backing: dict[str, str]):
        self._backing = backing
        self._store: dict[str, str] = {}
        self.hits = 0
        self.misses = 0
        self.backing_reads = 0

    def get(self, key: str) -> str | None:
        if key in self._store:
            self.hits += 1
            return self._store[key]
        self.misses += 1
        # Miss -> read from the slow backing store and populate.
        self.backing_reads += 1
        value = self._backing.get(key)
        if value is not None:
            self._store[key] = value
        return value

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0


# --- Demos -------------------------------------------------------------------

def demo_catalog_shape() -> None:
    print("Demo 1: every block has what / when / tradeoff")
    for key, b in CATALOG.items():
        assert b.what and b.when and b.tradeoff, key
        print(f"    {b.name:<22} | {b.tradeoff.split(';')[0][:52]}...")
    assert len(CATALOG) == 9


def demo_symptom_index() -> None:
    print("\nDemo 2: symptom -> the block you reach for")
    cases = [
        ("read-heavy", "cache"),
        ("bursty-writes", "message_queue"),
        ("full-text-search", "search_index"),
        ("leader-election", "coordination_service"),
        ("large-media", "blob_store"),
    ]
    for symptom, expected in cases:
        got = blocks_for_symptom(symptom)
        print(f"    {symptom:<28} -> {got}")
        assert expected in got


def demo_load_balancer_tradeoff() -> None:
    print("\nDemo 3: LB routing — round-robin spreads, hash sticks")
    servers = ["s1", "s2", "s3"]
    rr = RoundRobinBalancer(servers)
    keys = [f"user:{i}" for i in range(30)]
    rr_counts: dict[str, int] = {s: 0 for s in servers}
    for k in keys:
        rr_counts[rr.route(k)] += 1
    print(f"    round-robin spread : {rr_counts}  (perfectly even)")
    assert set(rr_counts.values()) == {10}          # 30/3 each

    h = HashBalancer(servers)
    # Same key routes to the same server every time (session affinity).
    assert h.route("user:7") == h.route("user:7")
    print("    hash: user:7 -> same server on repeat (sticky), but spread is "
          "only approximately even")


def demo_cache_tradeoff() -> None:
    print("\nDemo 4: cache — cold pays every miss, warm is nearly free")
    backing = {f"k{i}": f"v{i}" for i in range(100)}
    cache = ReadThroughCache(backing)
    # A skewed workload: 90% of reads hit 10 hot keys.
    hot = [f"k{i}" for i in range(10)]
    workload = (hot * 90) + [f"k{i}" for i in range(10, 100)]  # 900 hot + 90 cold
    for k in workload:
        cache.get(k)
    print(f"    reads={cache.hits + cache.misses}, hits={cache.hits}, "
          f"misses={cache.misses}, backing_reads={cache.backing_reads}")
    print(f"    hit rate = {cache.hit_rate:.1%}  (misses only pay the store once "
          f"per key)")
    # Every distinct key is fetched from backing exactly once; the rest are hits.
    assert cache.backing_reads == 100            # 100 distinct keys, one miss each
    assert cache.hit_rate > 0.8                  # skewed workload -> high hit rate


def main() -> None:
    demo_catalog_shape()
    demo_symptom_index()
    demo_load_balancer_tradeoff()
    demo_cache_tradeoff()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Most designs are assembled from ~10 primitives: load balancer, cache, CDN,
#   message queue, database, blob store, search index, coordination service, API
#   gateway. Know each one's what / when / ONE tradeoff cold.
# - Every block BUYS something and COSTS something. A cache buys read speed and
#   costs staleness + invalidation; a queue buys decoupling and costs ordering +
#   duplicates. Naming the cost is what separates senior answers.
# - Route by symptom: read-heavy -> cache/CDN; bursty or off-path work -> queue;
#   full-text -> search index; big media -> blob store; leader election / locks
#   -> coordination service; cross-cutting auth/rate-limit -> API gateway.
# - Derived stores (cache, CDN, search index) are NOT the source of truth — you
#   must keep them in sync with the DB, which means eventual consistency and a
#   sync pipeline (dual-write or CDC). Never treat them as authoritative.
# - Coordination services (ZK/etcd) hold a LITTLE critical state (locks, leader,
#   config) at high consistency cost — never bulk data, never per-request locks.
# - The LB and API gateway are choke points: make them HA and keep them thin, or
#   your single front door becomes your single point of failure.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Diego Ongaro & John Ousterhout, "In Search of an Understandable Consensus
#   Algorithm (Raft)" — go deep on the coordination-service block
#   (etcd/Consul/ZooKeeper): leader election + a replicated log —
#   https://raft.github.io/raft.pdf
# - Jay Kreps, Neha Narkhede & Jun Rao, "Kafka: a Distributed Messaging System
#   for Log Processing" — the message-queue / durable-log block from its
#   designers —
#   https://pages.cs.wisc.edu/~akella/CS744/F17/838-CloudPapers/Kafka.pdf
# =============================================================================
