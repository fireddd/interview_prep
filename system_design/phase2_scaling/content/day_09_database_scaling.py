"""
=============================================================================
Day 9 — Database Scaling
=============================================================================

Probed at: Uber, DE Shaw, Amazon, Stripe, Databricks, Meta.

The database is where scaling gets hard, because the DB holds the STATE the
rest of the system tries to avoid. This lesson is the toolkit and, crucially,
the ORDER you reach for the tools: replication (read scaling + HA), then
sharding (write + data scaling), plus functional partitioning and
denormalization. It bridges to the `dbms/` track — the "why the query plan
changes across a shard boundary" belongs there; here it's at design altitude.

We simulate a sharded key space and MEASURE the cost that matters in
interviews: a query that hits ONE shard vs a query that must FAN OUT to all
shards (a scatter-gather). The cost shows up in the number of shards touched.
In-process; the routing is real, there's no database cluster.

-----------------------------------------------------------------------------
REPLICATION (scale reads, gain HA)
-----------------------------------------------------------------------------
Keep full copies of the DB. Primary takes writes; replicas take reads.
- LEADER-FOLLOWER (primary-replica): the default. Reads scale with replicas;
  the primary is a write bottleneck and a failover point. Replicas lag =>
  eventual consistency (read-your-writes can go stale — route critical reads
  to the primary or use a session-consistency token).
- MULTI-LEADER / LEADER-LESS: multiple write points (geo, or Dynamo-style
  quorum). Scales/avails writes but introduces WRITE CONFLICTS you must
  resolve (last-write-wins, vector clocks, CRDTs). More power, more pain.
Replication does NOT increase total storage or single-key write throughput —
every replica holds the whole dataset and must apply every write.

-----------------------------------------------------------------------------
SHARDING / HORIZONTAL PARTITIONING (scale writes + data)
-----------------------------------------------------------------------------
Split the ROWS of one logical table across many DBs (shards), each holding a
DISJOINT subset. Now writes AND storage scale horizontally. The whole game is
the PARTITION KEY (shard key):
- Route each row by `shard = f(partition_key)` (range, hash, or a consistent-
  hashing ring from Day 8 so resharding moves ~1/N of data).
- A query that filters on the partition key hits ONE shard (cheap). A query
  that doesn't must SCATTER-GATHER across ALL shards (expensive, and it caps
  your fan-out). Choosing the key = choosing which queries are cheap.
- Bad keys create HOT SHARDS (e.g. sharding by country when 90% of users are
  in one country, or by a monotonically increasing id so all new writes hit
  the last shard). Pick a high-cardinality, evenly-distributed key aligned to
  your dominant access pattern.
The partition key is nearly IRREVERSIBLE — changing it reshuffles everything.

-----------------------------------------------------------------------------
FEDERATION / FUNCTIONAL PARTITIONING (split by feature)
-----------------------------------------------------------------------------
Split by TABLE/domain rather than by row: users DB, orders DB, inventory DB on
separate machines. Simple, aligns with service boundaries, relieves a shared
DB — but a query that JOINS across two functions now crosses a network
boundary (you join in the app, or denormalize). Often the FIRST DB scaling
move because it's low-risk.

-----------------------------------------------------------------------------
DENORMALIZATION (trade writes/space for read speed)
-----------------------------------------------------------------------------
Once data is split, cross-partition JOINs are expensive, so you pre-compute:
duplicate/embed data so a read hits ONE place. Cost: writes must update every
copy (fan-out) and you own the consistency of the duplicates. This is why NoSQL
models "the query first" — you store data shaped like the read you'll serve.

-----------------------------------------------------------------------------
THE GOTCHA THEY'RE TESTING
-----------------------------------------------------------------------------
"What's your shard key?" is THE question. If you pick one that doesn't match
the dominant query, every important read becomes a scatter-gather across all
shards; if you pick a low-cardinality/monotonic one, you get a hot shard. And
you must volunteer that sharding kills cross-shard transactions and JOINs —
which is exactly what pushes you toward denormalization and sagas (Phase 4).
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


def _hash(text: str) -> int:
    """Stable hash so shard assignment is reproducible across runs."""
    return int.from_bytes(hashlib.sha1(text.encode()).digest()[:8], "big")


# --- A sharded table: rows partitioned by a chosen key -----------------------

@dataclass
class Shard:
    """One physical shard: a slice of rows plus a query counter (for cost)."""
    index: int
    rows: dict[str, dict] = field(default_factory=dict)
    queries_served: int = 0

    def insert(self, row_id: str, row: dict) -> None:
        self.rows[row_id] = row

    def scan(self, predicate) -> list[dict]:
        """Serve a query: bump the counter, return matching rows in this shard."""
        self.queries_served += 1
        return [r for r in self.rows.values() if predicate(r)]


class ShardedTable:
    """A logical table split across `n` shards by a hash of the partition key.

    `partition_key` names the column we shard on. Queries that filter on that
    column route to ONE shard; queries on any other column must scatter-gather.
    """

    def __init__(self, n_shards: int, partition_key: str, id_key: str = "user_id"):
        if n_shards <= 0:
            raise ValueError("need >=1 shard")
        self._shards = [Shard(i) for i in range(n_shards)]
        self._pk = partition_key          # column we ROUTE by
        self._id = id_key                 # column that uniquely identifies a row

    def _route(self, pk_value: str) -> Shard:
        return self._shards[_hash(pk_value) % len(self._shards)]

    def insert(self, row: dict) -> None:
        # Route by the partition key, but STORE under the row's unique id so
        # many rows sharing a partition-key value (e.g. same country) coexist.
        pk_value = str(row[self._pk])
        self._route(pk_value).insert(str(row[self._id]), row)

    # -- single-shard query: filters on the partition key ---------------------

    def query_by_partition_key(self, pk_value: str) -> list[dict]:
        """Cheap path: we know the shard, so touch exactly ONE shard."""
        shard = self._route(pk_value)
        return shard.scan(lambda r: str(r[self._pk]) == pk_value)

    # -- scatter-gather query: filters on a NON-partition column --------------

    def query_by_other(self, column: str, value) -> list[dict]:
        """Expensive path: no shard is implied, so fan out to ALL shards."""
        results: list[dict] = []
        for shard in self._shards:
            results.extend(shard.scan(lambda r: r.get(column) == value))
        return results

    def shards_touched(self) -> int:
        """How many shards served >=1 query since the last reset (cost proxy)."""
        return sum(1 for s in self._shards if s.queries_served > 0)

    def reset_counters(self) -> None:
        for s in self._shards:
            s.queries_served = 0

    def load_distribution(self) -> list[int]:
        return [len(s.rows) for s in self._shards]


def shard_of(pk_value: str, n_shards: int) -> int:
    """Importable helper: which shard index a key routes to (hash % N)."""
    return _hash(pk_value) % n_shards


# --- Demos -------------------------------------------------------------------

def _seed(table: ShardedTable, n: int = 6000) -> None:
    for i in range(n):
        table.insert({
            "user_id": f"u{i}",
            "country": "US" if i % 3 else "IN",       # ~1/3 IN, ~2/3 US
            "email": f"u{i}@example.com",
        })


def demo_good_shard_key_even_load() -> None:
    """Sharding by a high-cardinality key (user_id) spreads rows evenly."""
    table = ShardedTable(n_shards=4, partition_key="user_id")
    _seed(table)
    dist = table.load_distribution()
    print(f"  rows per shard (key=user_id): {dist}")
    spread = max(dist) - min(dist)
    # High-cardinality + hashed key => near-even; assert within 10% of ideal.
    ideal = sum(dist) / len(dist)
    assert spread < 0.10 * ideal, dist
    print("[ok] good shard key (user_id): rows spread evenly across shards")


def demo_single_shard_vs_scatter_gather() -> None:
    """Query on the partition key hits ONE shard; other columns fan out to ALL."""
    table = ShardedTable(n_shards=4, partition_key="user_id")
    _seed(table)

    # Filter on the partition key => single shard.
    table.reset_counters()
    rows = table.query_by_partition_key("u4242")
    assert len(rows) == 1 and rows[0]["email"] == "u4242@example.com"
    assert table.shards_touched() == 1
    print(f"  query by user_id: touched {table.shards_touched()} shard (cheap)")

    # Filter on a NON-partition column => scatter-gather across every shard.
    table.reset_counters()
    us_users = table.query_by_other("country", "US")
    assert len(us_users) == 4000                       # 2/3 of 6000
    assert table.shards_touched() == 4                 # all shards queried
    print(f"  query by country: touched {table.shards_touched()} shards (scatter-gather)")
    print("[ok] partition-key query = 1 shard; non-key query = fan-out to all")


def demo_bad_shard_key_hot_shard() -> None:
    """Sharding by a LOW-cardinality key (country) creates a hot shard."""
    table = ShardedTable(n_shards=4, partition_key="country")
    _seed(table)                                       # only 2 distinct countries
    dist = table.load_distribution()
    print(f"  rows per shard (key=country): {dist}")
    # Only 2 distinct values => at most 2 shards hold data; the rest are empty
    # and one shard is HOT. Assert the imbalance is severe.
    nonempty = [d for d in dist if d > 0]
    assert len(nonempty) <= 2, dist                    # <=2 shards used
    assert max(dist) >= 0.5 * sum(dist)                # one shard >= half the data
    print("[ok] bad shard key (country): low cardinality => hot shard + dead shards")


def demo_denormalization_read_cost() -> None:
    """Denormalizing (embedding) turns a cross-'table' join into a single read.

    Normalized: to render an order you'd read orders THEN users (two lookups,
    and across shards that's two round trips). Denormalized: the order row
    embeds the user's display name, so the read hits ONE place.
    """
    # Normalized world: two separate tables/lookups.
    users = {"u1": {"user_id": "u1", "name": "Alice"}}
    orders_norm = {"o1": {"order_id": "o1", "user_id": "u1", "total": 42}}

    def render_normalized(order_id: str) -> dict:
        order = orders_norm[order_id]                  # lookup 1
        user = users[order["user_id"]]                 # lookup 2 (cross-partition!)
        return {"order_id": order_id, "user": user["name"], "total": order["total"]}

    # Denormalized world: the user's name is embedded on the order row.
    orders_denorm = {"o1": {"order_id": "o1", "user_id": "u1",
                            "user_name": "Alice", "total": 42}}

    def render_denormalized(order_id: str) -> dict:
        order = orders_denorm[order_id]                # single lookup
        return {"order_id": order_id, "user": order["user_name"], "total": order["total"]}

    assert render_normalized("o1") == render_denormalized("o1")
    print("[ok] denormalization: 2 lookups (cross-partition join) collapse to 1 read")
    print("     cost moves to WRITES: renaming a user must update every embedded copy")


def main() -> None:
    print("=== Day 9: Database scaling — replication, sharding, denormalization ===\n")
    demo_good_shard_key_even_load();        print()
    demo_single_shard_vs_scatter_gather();  print()
    demo_bad_shard_key_hot_shard();         print()
    demo_denormalization_read_cost()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Reach for tools in order: functional partitioning (split by feature, low
#   risk) and read REPLICAS first (scale reads + HA), then SHARDING when writes
#   or data outgrow one primary. Replication scales reads; sharding scales writes.
# - Replication trades consistency for read throughput: replicas lag, so
#   read-your-writes can go stale — route critical reads to the primary or carry
#   a session token. Replicas don't add write throughput or storage capacity.
# - The PARTITION KEY is the whole game. A query filtering on it hits ONE shard;
#   any other query must scatter-gather across ALL shards. Pick a high-cardinality,
#   evenly-distributed key aligned to your dominant access pattern — the demo
#   shows user_id spreading evenly while country creates a hot shard.
# - The shard key is nearly irreversible; changing it reshuffles the dataset. Use
#   consistent hashing (Day 8) so adding shards moves only ~1/N of the data.
# - Sharding kills cross-shard JOINs and transactions — which pushes you toward
#   DENORMALIZATION (embed data so a read hits one place; writes now fan out to
#   every copy) and sagas/2PC for multi-shard writes (Phase 4).
# - "What's your shard key, and which queries does it make cheap vs a scatter-
#   gather?" is the question. Have an answer before you mention sharding.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Giuseppe DeCandia et al., "Dynamo: Amazon's Highly Available Key-value
#   Store" (2007, ACM SOSP) — production partitioning + replication with
#   quorum reads/writes —
#   https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
# - Notion Engineering, "Herding elephants: lessons learned from sharding
#   Postgres at Notion" — choosing a shard key and running the cutover in
#   production, with the hot-shard traps this lesson warns about —
#   https://www.notion.com/blog/sharding-postgres-at-notion
# =============================================================================
