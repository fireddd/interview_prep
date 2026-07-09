"""
=============================================================================
Day 20 — Partitioning & Sharding (range vs hash vs directory, hot shards)
=============================================================================

Probed at: Uber, Amazon, Databricks, DoorDash — anywhere data outgrows a box.

Replication (Day 19) puts the SAME data on many machines. PARTITIONING (a.k.a.
SHARDING) puts DIFFERENT data on different machines so that both the dataset and
the write load split. Each row lives in exactly one partition, chosen by its
PARTITION KEY. Pick that key well and load spreads evenly; pick it badly and one
shard melts while the rest idle (a HOT SHARD / HOT KEY).

This is an IN-PROCESS SIMULATION: "shards" are just buckets in a dict and the
routing functions are pure and deterministic (hashlib, no per-process salt), so
the key distribution you see is reproducible. No real cluster, no network.

-----------------------------------------------------------------------------
THREE WAYS TO ASSIGN A KEY TO A SHARD
-----------------------------------------------------------------------------
1. RANGE sharding: contiguous key ranges per shard (A–H, I–P, Q–Z; or time
   ranges). GREAT for range scans ("all orders in March") because they touch
   few shards. TERRIBLE for monotonic keys (timestamps, auto-increment ids):
   every new write targets the SAME newest shard -> a write hot spot.

2. HASH sharding: shard = hash(key) % N. Scatters keys uniformly, killing the
   monotonic-write hot spot. BUT you LOSE range scans (adjacent keys land on
   random shards), and a single hot KEY (one celebrity user) still hammers one
   shard no matter how good the hash is.

3. DIRECTORY (lookup) sharding: a metadata service maps key -> shard explicitly.
   Maximum flexibility (rebalance a single key, split a hot tenant) at the cost
   of an extra lookup hop and a directory you must keep available and consistent.

        RANGE                 HASH                    DIRECTORY
    key -> [lo,hi)        key -> h(k)%N          key -> lookup table -> shard
    scan-friendly        even spread            fully flexible
    monotonic = hot      no range scans         extra hop + metadata svc

-----------------------------------------------------------------------------
THE TWO PAINS INTERVIEWERS PROBE
-----------------------------------------------------------------------------
- HOT SHARD / HOT KEY: even a perfect hash cannot save you when the SKEW is in
  the workload, not the keyspace. If 90% of reads are for user "celeb", that
  one key's shard is hot. Fixes: split the hot key (append a random suffix and
  fan out), cache it, or give it its own shard. See the design menu below.
- RESHARDING with `hash(key) % N`: change N (add a shard) and the modulus
  changes for almost EVERY key -> a near-total data reshuffle. This is why real
  systems use CONSISTENT HASHING or a fixed large number of virtual partitions
  mapped to physical shards (see lld Day 68) — adding a shard then moves only
  ~1/N of the keys, not ~all of them.

-----------------------------------------------------------------------------
DESIGNING THE SHARD KEY (avoid the hot shard before it exists)
-----------------------------------------------------------------------------
1. HIGH CARDINALITY, UNIFORM DISTRIBUTION. Cardinality caps your shard count: a
   `country` key with 8 real values cannot use 64 shards, ever.

2. COMPOSITE KEYS raise cardinality when one attribute is too coarse. Instead of
   `user_id`, shard on `(user_id, session_id)` or `(tenant_id, bucket)`. The
   cost: any query that knows only `user_id` must now fan out across shards, so
   only do this when the extra attribute is present on the read path too.

3. SALTED KEYS for a known hot key. Prefix a small random salt:
       write: shard_key = f"{salt}#{product_id}"   salt in [0, S)
       read : query all S salts and MERGE the results
   You have traded ONE hot shard for S parallel reads. The salt cardinality S is
   the dial: bigger S spreads writes further and makes every read S times more
   expensive. Salt only the keys that are actually hot; a global salt taxes every
   read in the system.

4. AVOID MONOTONIC WRITE KEYS (timestamps, auto-increment ids, ULIDs) under RANGE
   sharding — every insert lands on the newest shard. If you need time ordering,
   prefix with something that scatters:
       shard_key = hash(user_id) : timestamp        # scatter, then order locally
   Now writes spread across shards while each shard's rows stay time-ordered, so
   a per-user time-range scan is still one shard and one sequential read. (This
   is exactly why Cassandra splits a primary key into a PARTITION key and a
   CLUSTERING key.)

5. PRE-SPLIT GENEROUSLY. Start with far more partitions than nodes — say 1024
   virtual partitions on 4 nodes — and map many partitions to each node. Growing
   then means REASSIGNING partitions, not rehashing keys. Kafka fixes partition
   count per topic, Aerospike fixes 4096, Redis Cluster fixes 16384: all the same
   idea. Splitting later is painful; over-provisioning partitions is cheap.

-----------------------------------------------------------------------------
WHEN THE HOT SHARD ALREADY EXISTS (mitigation, in escalation order)
-----------------------------------------------------------------------------
- READ path: put a cache in front (Day 22). On a miss, use a single-flight lock
  so one request repopulates it instead of a thundering herd (Day 07 of
  system_design). Add read replicas for that shard specifically.
- WRITE path: absorb the spike in a log (Kafka) and let consumers drain into the
  store at a rate it can sustain. This decouples ingress rate from storage
  capacity — the hot shard is now backpressured, not overwhelmed.
- REBALANCE: move or split the hot partition onto a less loaded node. This
  requires spare capacity, which is why you keep headroom.
- SHED: rate-limit per client/key (429) and put a circuit breaker in front of the
  shard so a slow shard fails fast instead of consuming every caller's threads
  and cascading (system_design Days 13 and 16).
- Watch for the metric that finds it: per-partition request rate and p99, not
  cluster averages. A cluster at 40% CPU can have one shard pinned at 100%.
=============================================================================
"""

from __future__ import annotations

import hashlib
from collections import Counter


# --- Deterministic hashing (stable across runs; unlike built-in hash()) -----

def stable_hash(key: str) -> int:
    """A process-stable 64-bit hash. Python's built-in hash(str) is salted per
    process (PYTHONHASHSEED), so it would make shard assignment non-reproducible.
    """
    digest = hashlib.sha1(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


# --- The three routing strategies (importable, pure) ------------------------

def hash_shard(key: str, num_shards: int) -> int:
    """HASH sharding: shard index in [0, num_shards). Uniform, no range scans."""
    if num_shards <= 0:
        raise ValueError("num_shards must be positive")
    return stable_hash(key) % num_shards


def range_shard(key: str, boundaries: list[str]) -> int:
    """RANGE sharding: `boundaries` are the inclusive upper bounds per shard,
    sorted ascending. Returns the first shard whose bound >= key (last shard
    catches everything above the final bound). Good for scans, bad for
    monotonically increasing keys (they all fall in the last shard).
    """
    for i, bound in enumerate(boundaries):
        if key <= bound:
            return i
    return len(boundaries)      # overflow shard for keys past the last boundary


class DirectoryRouter:
    """DIRECTORY sharding: an explicit key -> shard map with a default fallback
    (hash). Lets you pin/relocate individual hot keys without touching others,
    at the cost of maintaining this lookup table (the extra hop).
    """

    def __init__(self, num_shards: int):
        self._num_shards = num_shards
        self._overrides: dict[str, int] = {}

    def pin(self, key: str, shard: int) -> None:
        if not 0 <= shard < self._num_shards:
            raise ValueError("shard out of range")
        self._overrides[key] = shard

    def route(self, key: str) -> int:
        if key in self._overrides:
            return self._overrides[key]
        return hash_shard(key, self._num_shards)


def distribution(keys: list[str], num_shards: int) -> Counter:
    """Importable helper: how many of `keys` land on each shard under hashing."""
    return Counter(hash_shard(k, num_shards) for k in keys)


def reshuffle_fraction(keys: list[str], old_n: int, new_n: int) -> float:
    """Fraction of keys that CHANGE shard when resharding old_n -> new_n under
    naive `hash % N`. Demonstrates why modulo resharding is agony.
    """
    moved = sum(1 for k in keys
                if hash_shard(k, old_n) != hash_shard(k, new_n))
    return moved / len(keys)


# --- Demos ------------------------------------------------------------------

def demo_hash_even_distribution() -> None:
    print("Demo 1: HASH sharding spreads random keys ~evenly across shards")
    keys = [f"user:{i}" for i in range(10_000)]
    n = 8
    dist = distribution(keys, n)
    counts = [dist[s] for s in range(n)]
    ideal = len(keys) / n
    spread = (max(counts) - min(counts)) / ideal
    print(f"  {len(keys)} keys over {n} shards; per-shard counts = {counts}")
    print(f"  max-min spread = {spread:.1%} of the ideal {ideal:.0f}/shard")
    assert len(dist) == n                      # every shard gets some keys
    assert spread < 0.15, spread               # well balanced (< 15% swing)


def demo_range_hot_shard() -> None:
    print("Demo 2: RANGE sharding + MONOTONIC keys = a write hot shard")
    boundaries = ["order:0299", "order:0599", "order:0899"]   # 4 shards (0..3)
    # New orders arrive with ever-increasing ids -> all recent writes land last.
    recent_writes = [f"order:{i:04d}" for i in range(900, 1000)]
    shards_hit = Counter(range_shard(k, boundaries) for k in recent_writes)
    print(f"  100 newest orders route to shards: {dict(shards_hit)}")
    assert set(shards_hit) == {3}              # 100% on the last shard = hot spot
    # The SAME keys under hashing would scatter across all shards instead:
    hashed = distribution(recent_writes, 4)
    print(f"  under HASH sharding the same keys scatter: {dict(sorted(hashed.items()))}")
    assert len(hashed) == 4


def demo_hot_key_defeats_good_hash() -> None:
    print("Demo 3: a HOT KEY melts one shard even with a perfect hash")
    n = 8
    # 90% of the request stream is for a single celebrity key.
    requests = ["user:celeb"] * 9000 + [f"user:{i}" for i in range(1000)]
    load = Counter(hash_shard(k, n) for k in requests)
    hottest = load.most_common(1)[0]
    print(f"  request load per shard = {dict(sorted(load.items()))}")
    print(f"  shard {hottest[0]} carries {hottest[1]/len(requests):.0%} of traffic "
          f"(all the celeb reads)")
    assert hottest[1] >= 9000                  # the celeb's shard is hammered
    # Fix: split the hot key into fanned-out sub-keys so its load spreads.
    fanned = [f"user:celeb#{i % n}" for i in range(9000)]
    fixed_load = Counter(hash_shard(k, n) for k in fanned)
    fixed_hottest = max(fixed_load.values()) / 9000
    print(f"  after fan-out (celeb#0..{n-1}) the hot key spreads: "
          f"{dict(sorted(fixed_load.items()))}")
    # The single melted shard (91%) is gone; load is spread over several shards.
    assert fixed_hottest < 0.50, fixed_hottest
    assert len(fixed_load) >= 4                 # now hits several shards, not one


def demo_directory_pin() -> None:
    print("Demo 4: DIRECTORY sharding pins a hot tenant to its own shard")
    router = DirectoryRouter(num_shards=4)
    natural = router.route("tenant:big")
    router.pin("tenant:big", shard=3)          # relocate just this one key
    assert router.route("tenant:big") == 3
    # Every other key is unaffected — still routed by hash.
    assert router.route("tenant:small") == hash_shard("tenant:small", 4)
    print(f"  'tenant:big' moved from shard {natural} -> 3; others unchanged")


def demo_resharding_pain() -> None:
    print("Demo 5: resharding pain — `hash % N` moves almost everything")
    keys = [f"key:{i}" for i in range(10_000)]
    moved_4_to_5 = reshuffle_fraction(keys, 4, 5)
    print(f"  going from 4 -> 5 shards with naive modulo moves "
          f"{moved_4_to_5:.0%} of all keys")
    assert moved_4_to_5 > 0.70                  # ~80% reshuffle — brutal
    print("  -> real systems use consistent hashing / fixed virtual partitions")
    print("     so adding a shard moves only ~1/N of keys (see lld Day 68).")


def main() -> None:
    demo_hash_even_distribution()
    print()
    demo_range_hot_shard()
    print()
    demo_hot_key_defeats_good_hash()
    print()
    demo_directory_pin()
    print()
    demo_resharding_pain()
    print("\nAll partitioning demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Sharding splits DIFFERENT rows across machines (vs replication's copies).
#   Each row's PARTITION KEY decides its shard; the key choice is the whole game.
# - Range sharding keeps scans cheap but makes monotonic keys (timestamps, auto
#   ids) a write hot spot. Hash sharding spreads writes evenly but kills range
#   scans. Directory sharding is maximally flexible but adds a lookup hop + a
#   metadata service to keep available.
# - A HOT KEY beats even a perfect hash: skew in the WORKLOAD (one celebrity)
#   concentrates on one shard. Fixes: fan the key out with a suffix, cache it,
#   or give it a dedicated shard.
# - Naive `hash(key) % N` resharding moves ~all keys when N changes (demo: ~80%
#   for 4->5). Consistent hashing / a large fixed set of virtual partitions
#   bounds that to ~1/N so adding capacity is cheap.
# - Postgres/MySQL do range/hash declarative partitioning within one server;
#   true horizontal sharding across servers (Vitess, Citus, DynamoDB, Cassandra)
#   is app/router-level — this file models that router, not a single engine.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Karger, D. et al., "Consistent Hashing and Random Trees" (1997, STOC) —
#   the paper that makes adding a shard move only ~1/N of keys, not ~all —
#   https://www.cs.princeton.edu/courses/archive/fall09/cos518/papers/chash.pdf
# - DeCandia, G. et al., "Dynamo: Amazon's Highly Available Key-value Store"
#   (2007, SOSP) — consistent hashing + virtual nodes + hot-spot handling in
#   a production store —
#   https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
# - PostgreSQL manual — "Table Partitioning" — declarative RANGE / LIST / HASH
#   partitioning and when each fits —
#   https://www.postgresql.org/docs/current/ddl-partitioning.html
# =============================================================================
