"""
=============================================================================
Day 26 — DynamoDB: Partition/Sort Keys, Single-Table Design, GSI/LSI, Capacity
=============================================================================

Probed at: Amazon (its own paper/system — expect deep questions), Uber, Netflix,
Stripe, Airbnb. This is the highest-yield NoSQL topic in a modern SWE loop:
DynamoDB forces you to design the DATA MODEL AROUND THE ACCESS PATTERNS, which is
the exact mental flip an interviewer wants to see.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO AWS, NO network, NO
real DynamoDB. We build a tiny partitioned table — `DynamoTable` — that models
the parts that matter: partition key (PK) routing, sort key (SK) range queries
within a partition, item collections, a Global Secondary Index (GSI), hot-
partition detection, and consistent-vs-eventual reads.

-----------------------------------------------------------------------------
THE KEY MODEL — everything flows from this
-----------------------------------------------------------------------------
Every item has a PRIMARY KEY, which is either:
  - just a PARTITION KEY (PK)  -> a pure key-value get, OR
  - PARTITION KEY + SORT KEY (SK)  -> a "composite" key.

  PARTITION KEY: hash(PK) picks the physical PARTITION. Determines WHERE the item
      lives and how load is spread. get by PK is O(1).
  SORT KEY: within a partition, items are stored SORTED by SK. This unlocks
      RANGE QUERIES: "all items with PK=X and SK between A and B", "SK begins_with
      'ORDER#'", "the latest N". A Query hits ONE partition and scans a contiguous
      SK range — cheap and fast. (A Scan reads the WHOLE table — avoid it.)

An ITEM COLLECTION = all items sharing the same partition key (different SKs).
That is how you model one-to-many and store MULTIPLE ENTITY TYPES together.

-----------------------------------------------------------------------------
SINGLE-TABLE DESIGN (the thing that confuses everyone)
-----------------------------------------------------------------------------
Relational instinct: one table per entity, join at read time. DynamoDB has NO
JOINS. So you do the OPPOSITE: put MANY entity types in ONE table and pre-join
them into the same item collection, keyed so that ONE Query returns everything a
screen needs. Generic key names (PK, SK) hold different meanings per row type:

    PK              SK                 attributes...
    USER#42         PROFILE            name=alice, email=...
    USER#42         ORDER#1001         total=30, status=SHIPPED   <- same
    USER#42         ORDER#1002         total=12, status=NEW       <- partition
    ORDER#1001      ITEM#sku9          qty=2, price=15

  Query(PK="USER#42") -> the user's profile AND all their orders in ONE request.
  Query(PK="USER#42", SK begins_with "ORDER#") -> just the orders, sorted.

You design the keys by writing down the ACCESS PATTERNS first, then choosing
PK/SK (and GSIs) so each pattern is a single-partition Query. This is the whole
game and the #1 thing Amazon interviewers probe.

-----------------------------------------------------------------------------
SECONDARY INDEXES: GSI vs LSI
-----------------------------------------------------------------------------
  LSI (Local Secondary Index): SAME partition key, DIFFERENT sort key. Lets you
      re-sort/query WITHIN a partition by another attribute. Must be created at
      table creation; shares the partition's throughput; strongly-consistent
      reads possible. Rarely the answer.
  GSI (Global Secondary Index): a WHOLE NEW partition key + sort key over the same
      items — effectively a reshaped copy of the table maintained for you. Lets
      you query by a completely different attribute (e.g. "all orders with
      status=SHIPPED"). Has its OWN capacity; reads are EVENTUALLY consistent
      only; can be added anytime. This is the workhorse for extra access patterns.

Mnemonic: LSI = same PK, new SK (local re-sort). GSI = new PK entirely (global
re-partition). When in doubt, it's a GSI.

-----------------------------------------------------------------------------
HOT PARTITIONS, ADAPTIVE CAPACITY, CAPACITY MODES
-----------------------------------------------------------------------------
- A HOT PARTITION = one partition key taking a disproportionate share of traffic
  (celebrity user, monotonic date key, low-cardinality PK). It gets throttled
  while others sit idle. Fixes: pick a high-cardinality PK; add a WRITE-SHARDING
  suffix (PK = "DATE#2026-07-03#" + shard) and fan reads across shards.
- ADAPTIVE CAPACITY: DynamoDB automatically shifts throughput toward hot
  partitions and isolates a heavy key — smooths, but does NOT excuse a bad key.
- PROVISIONED vs ON-DEMAND: provisioned = you set RCU/WCU (cheaper at steady,
  predictable load; can autoscale but throttles on spikes). On-demand = pay per
  request, instant scale for spiky/unknown load, more expensive per unit.
- READS: EVENTUALLY consistent (default, cheaper, may miss a very recent write)
  vs STRONGLY consistent (reads the leader replica, sees latest, 2x cost, not
  available on GSIs).
=============================================================================
"""

from __future__ import annotations

import bisect
import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Optional


Item = dict[str, Any]


def _partition_of(pk: str, num_partitions: int) -> int:
    """Deterministic hash of the partition key -> physical partition index."""
    h = int.from_bytes(hashlib.sha1(pk.encode()).digest()[:4], "big")
    return h % num_partitions


# --- The table --------------------------------------------------------------

class DynamoTable:
    """A tiny DynamoDB-style table: PK routes to a partition; items are sorted
    by SK within a partition; a GSI reshapes the data by a new PK/SK.

    Storage layout mirrors the mental model:
        self._parts[partition_index] = { pk: [ (sk, item), ... sorted by sk ] }
    """

    def __init__(self, pk_name: str = "PK", sk_name: str = "SK",
                 num_partitions: int = 8):
        self._pk = pk_name
        self._sk = sk_name
        self._nparts = num_partitions
        # partition index -> partition key -> sorted list of (sk, item)
        self._parts: list[dict[str, list[tuple[str, Item]]]] = \
            [defaultdict(list) for _ in range(num_partitions)]
        self._gsis: dict[str, "GSI"] = {}
        # crude per-partition request meter for hot-partition detection
        self.partition_hits: list[int] = [0] * num_partitions

    # -- helpers -------------------------------------------------------------

    def _bucket(self, pk: str) -> list[tuple[str, Item]]:
        idx = _partition_of(pk, self._nparts)
        self.partition_hits[idx] += 1
        return self._parts[idx][pk]

    def partition_index(self, pk: str) -> int:
        return _partition_of(pk, self._nparts)

    # -- writes --------------------------------------------------------------

    def put_item(self, item: Item) -> None:
        """Insert/replace an item. Keeps the item collection sorted by SK."""
        pk, sk = item[self._pk], item.get(self._sk, "")
        bucket = self._bucket(pk)
        keys = [s for s, _ in bucket]
        i = bisect.bisect_left(keys, sk)
        if i < len(keys) and keys[i] == sk:
            bucket[i] = (sk, item)              # overwrite same PK+SK
        else:
            bucket.insert(i, (sk, item))         # keep sorted by SK
        for gsi in self._gsis.values():          # maintain every GSI on write
            gsi.on_put(item)

    # -- point read ----------------------------------------------------------

    def get_item(self, pk: str, sk: str = "",
                 strongly_consistent: bool = False) -> Optional[Item]:
        """O(1) partition lookup + binary search for the exact PK+SK item.

        `strongly_consistent` is modeled as a flag we surface (a real strong read
        goes to the leader replica); our single copy always returns latest, but
        we assert the API distinction so the semantics are explicit.
        """
        bucket = self._bucket(pk)
        keys = [s for s, _ in bucket]
        i = bisect.bisect_left(keys, sk)
        if i < len(keys) and keys[i] == sk:
            return dict(bucket[i][1])
        return None

    # -- query (single partition, SK range) ----------------------------------

    def query(self, pk: str, sk_prefix: Optional[str] = None,
              sk_between: Optional[tuple[str, str]] = None,
              limit: Optional[int] = None,
              scan_forward: bool = True) -> list[Item]:
        """Query ONE partition, returning items in SK order.

        Supports the common DynamoDB conditions:
          - sk_prefix: SK begins_with(prefix)
          - sk_between: lo <= SK <= hi (inclusive range)
          - scan_forward=False: descending SK (e.g. "latest N")
        This is the cheap, fast access path — one partition, contiguous SK range.
        """
        bucket = self._bucket(pk)
        rows = [item for sk, item in bucket
                if _sk_matches(sk, sk_prefix, sk_between)]
        if not scan_forward:
            rows = list(reversed(rows))
        if limit is not None:
            rows = rows[:limit]
        return [dict(r) for r in rows]

    # -- scan (the anti-pattern, included to contrast) -----------------------

    def scan(self) -> list[Item]:
        """Read EVERY item across EVERY partition. O(table). Interviewers want
        you to REACH FOR query, not scan — scan is the fallback of last resort."""
        out: list[Item] = []
        for part in self._parts:
            for bucket in part.values():
                out.extend(dict(item) for _, item in bucket)
        return out

    # -- GSI -----------------------------------------------------------------

    def add_gsi(self, name: str, pk_attr: str, sk_attr: str) -> "GSI":
        gsi = GSI(name, pk_attr, sk_attr)
        # Backfill from existing items (as DynamoDB does when you add a GSI).
        for part in self._parts:
            for bucket in part.values():
                for _, item in bucket:
                    gsi.on_put(item)
        self._gsis[name] = gsi
        return gsi

    def query_gsi(self, name: str, pk: str, sk_prefix: Optional[str] = None
                  ) -> list[Item]:
        return self._gsis[name].query(pk, sk_prefix)

    # -- hot partition detection --------------------------------------------

    def hottest_partition(self) -> tuple[int, int]:
        """(partition_index, hit_count) of the busiest partition — a stand-in for
        the CloudWatch signal you'd use to spot a hot key."""
        idx = max(range(self._nparts), key=lambda i: self.partition_hits[i])
        return idx, self.partition_hits[idx]


def _sk_matches(sk: str, prefix: Optional[str],
                between: Optional[tuple[str, str]]) -> bool:
    if prefix is not None and not sk.startswith(prefix):
        return False
    if between is not None and not (between[0] <= sk <= between[1]):
        return False
    return True


# --- Global Secondary Index -------------------------------------------------

class GSI:
    """A reshaped view over the base items keyed by a DIFFERENT attribute.

    Maintained on every base-table write (eventually consistent in real Dynamo;
    synchronous here). Items missing the GSI's key attributes are simply absent
    from the index — DynamoDB's "sparse index" behavior, which is itself useful.
    """

    def __init__(self, name: str, pk_attr: str, sk_attr: str):
        self.name = name
        self._pk_attr = pk_attr
        self._sk_attr = sk_attr
        self._parts: dict[str, list[tuple[str, Item]]] = defaultdict(list)

    def on_put(self, item: Item) -> None:
        if self._pk_attr not in item:
            return                              # sparse index: skip this item
        gpk = str(item[self._pk_attr])
        gsk = str(item.get(self._sk_attr, ""))
        bucket = self._parts[gpk]
        # replace if same (base PK,SK) already projected, else insert sorted
        base_id = (item.get("PK"), item.get("SK"))
        bucket[:] = [(s, it) for (s, it) in bucket
                     if (it.get("PK"), it.get("SK")) != base_id]
        keys = [s for s, _ in bucket]
        bucket.insert(bisect.bisect_left(keys, gsk), (gsk, item))

    def query(self, gpk: str, sk_prefix: Optional[str] = None) -> list[Item]:
        bucket = self._parts.get(gpk, [])
        return [dict(it) for sk, it in bucket
                if sk_prefix is None or sk.startswith(sk_prefix)]


# --- Capacity mode (conceptual) ---------------------------------------------

@dataclass
class ProvisionedCapacity:
    """Provisioned throughput: fixed RCU/WCU per second; requests beyond the
    limit are THROTTLED. Contrast with on-demand (pay-per-request, no throttle).
    """
    rcu: int
    wcu: int
    _consumed_r: float = field(default=0.0)

    def read(self, item_kb: float, strongly_consistent: bool) -> bool:
        """Try to spend read capacity. 1 RCU = 1 strongly-consistent read of 4KB,
        or 2 eventually-consistent reads of 4KB. Returns False if throttled."""
        units = max(1.0, item_kb / 4.0)
        if not strongly_consistent:
            units /= 2.0                        # eventual reads are half-price
        if self._consumed_r + units > self.rcu:
            return False                        # THROTTLED
        self._consumed_r += units
        return True

    def reset_second(self) -> None:
        self._consumed_r = 0.0


def write_sharded_pk(base: str, shard_count: int, value: str) -> str:
    """Spread a hot key across `shard_count` synthetic partitions by suffixing a
    deterministic shard id — the standard hot-partition fix. Reads must fan out
    across all shards and merge."""
    shard = int.from_bytes(hashlib.sha1(value.encode()).digest()[:2], "big") % shard_count
    return f"{base}#{shard}"


# --- Demos ------------------------------------------------------------------

def build_single_table() -> DynamoTable:
    """One table holding USER, ORDER, and ORDER-ITEM entities (single-table)."""
    t = DynamoTable()
    t.put_item({"PK": "USER#42", "SK": "PROFILE", "name": "alice", "email": "a@x.io"})
    t.put_item({"PK": "USER#42", "SK": "ORDER#1001", "total": 30, "status": "SHIPPED"})
    t.put_item({"PK": "USER#42", "SK": "ORDER#1002", "total": 12, "status": "NEW"})
    t.put_item({"PK": "USER#42", "SK": "ORDER#1003", "total": 99, "status": "SHIPPED"})
    t.put_item({"PK": "USER#7",  "SK": "PROFILE", "name": "bob", "email": "b@x.io"})
    t.put_item({"PK": "USER#7",  "SK": "ORDER#2001", "total": 5, "status": "NEW"})
    return t


def demo_point_get_and_item_collection() -> None:
    print("Demo 1: PK routes to a partition; PK+SK is an exact item get")
    t = build_single_table()
    prof = t.get_item("USER#42", "PROFILE")
    assert prof["name"] == "alice"
    # An ITEM COLLECTION = everything under one partition key (mixed entity types).
    collection = t.query("USER#42")
    assert [i["SK"] for i in collection] == ["ORDER#1001", "ORDER#1002",
                                             "ORDER#1003", "PROFILE"]
    print(f"  get(USER#42, PROFILE) -> {prof['name']}; collection has {len(collection)} items")
    print("  [ok] one partition holds the profile AND all orders (no joins)")


def demo_sort_key_range_query() -> None:
    print("\nDemo 2: SORT KEY unlocks range queries in ONE partition")
    t = build_single_table()
    # All ORDERS for the user (begins_with) — the single-request 'orders page'.
    orders = t.query("USER#42", sk_prefix="ORDER#")
    assert [o["SK"] for o in orders] == ["ORDER#1001", "ORDER#1002", "ORDER#1003"]
    # A bounded range of orders.
    mid = t.query("USER#42", sk_between=("ORDER#1002", "ORDER#1002"))
    assert len(mid) == 1 and mid[0]["SK"] == "ORDER#1002"
    # Latest order first (descending SK), limit 1.
    latest = t.query("USER#42", sk_prefix="ORDER#", scan_forward=False, limit=1)
    assert latest[0]["SK"] == "ORDER#1003"
    print("  begins_with ORDER# -> 3 orders; between -> 1; latest-first limit 1 -> #1003")
    print("  [ok] Query hits one partition + contiguous SK range (cheap/fast)")


def demo_gsi_new_access_pattern() -> None:
    print("\nDemo 3: a GSI reshapes the data to query by a NEW attribute")
    t = build_single_table()
    # Base table cannot answer "all SHIPPED orders" without a full Scan.
    # Add a GSI keyed by status -> order id. Now it's a single Query.
    t.add_gsi("by_status", pk_attr="status", sk_attr="SK")
    shipped = t.query_gsi("by_status", "SHIPPED")
    assert sorted(i["SK"] for i in shipped) == ["ORDER#1001", "ORDER#1003"]
    # A NEW write is reflected in the GSI (maintained on put).
    t.put_item({"PK": "USER#7", "SK": "ORDER#2002", "total": 8, "status": "SHIPPED"})
    shipped2 = t.query_gsi("by_status", "SHIPPED")
    assert len(shipped2) == 3
    print(f"  GSI by status: SHIPPED -> {sorted(i['SK'] for i in shipped2)}")
    print("  [ok] GSI = new partition key over the same items (own access path)")


def demo_sparse_gsi() -> None:
    print("\nDemo 4: a SPARSE GSI indexes only items that HAVE the key attribute")
    t = DynamoTable()
    t.put_item({"PK": "TASK#1", "SK": "A", "urgent": "YES"})
    t.put_item({"PK": "TASK#2", "SK": "B"})               # no 'urgent' attr
    t.add_gsi("urgent_only", pk_attr="urgent", sk_attr="SK")
    urgent = t.query_gsi("urgent_only", "YES")
    assert len(urgent) == 1 and urgent[0]["PK"] == "TASK#1"
    print("  only the item WITH 'urgent' appears in the sparse GSI")
    print("  [ok] sparse index = a cheap filtered view (great for 'flagged' rows)")


def demo_hot_partition_and_sharding() -> None:
    print("\nDemo 5: hot partition detection + write-sharding fix")
    # BAD: a single monotonic partition key -> every write on one partition.
    bad = DynamoTable(num_partitions=8)
    for i in range(50):
        bad.put_item({"PK": "METRICS#2026-07-03", "SK": f"EVT#{i:03d}", "v": i})
    idx, hits = bad.hottest_partition()
    # All 50 writes landed on ONE partition -> that partition is scorching hot.
    assert hits >= 50
    concentration = hits / sum(bad.partition_hits)
    assert concentration > 0.9
    print(f"  bad key: partition {idx} took {concentration:.0%} of traffic (HOT)")

    # GOOD: write-sharding suffix spreads the same logical key across partitions.
    good = DynamoTable(num_partitions=8)
    used = set()
    for i in range(50):
        pk = write_sharded_pk("METRICS#2026-07-03", 8, f"EVT#{i:03d}")
        used.add(good.partition_index(pk))
        good.put_item({"PK": pk, "SK": f"EVT#{i:03d}", "v": i})
    _, hot_hits = good.hottest_partition()
    assert len(used) > 1 and hot_hits < hits    # load spread across partitions
    print(f"  sharded key: writes spread across {len(used)} partitions (no single hot spot)")
    print("  [ok] high-cardinality / sharded PK is the hot-partition cure")


def demo_capacity_and_consistency() -> None:
    print("\nDemo 6: provisioned capacity throttles; eventual reads are half-price")
    cap = ProvisionedCapacity(rcu=10, wcu=10)
    # Eventually-consistent 4KB reads cost 0.5 RCU each -> ~20 fit in 10 RCU.
    ok_eventual = sum(1 for _ in range(20) if cap.read(4.0, strongly_consistent=False))
    assert ok_eventual == 20
    cap.reset_second()
    # Strongly-consistent 4KB reads cost 1 RCU each -> only 10 fit, then THROTTLE.
    ok_strong = sum(1 for _ in range(20) if cap.read(4.0, strongly_consistent=True))
    assert ok_strong == 10
    print(f"  10 RCU/s served 20 eventual reads but only 10 strong reads (then throttled)")
    print("  [ok] strong reads cost 2x and can be throttled; GSIs are eventual-only")


def main() -> None:
    demo_point_get_and_item_collection()
    demo_sort_key_range_query()
    demo_gsi_new_access_pattern()
    demo_sparse_gsi()
    demo_hot_partition_and_sharding()
    demo_capacity_and_consistency()
    print("\nAll demos passed (in-process simulation — not real DynamoDB/AWS).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - Real DynamoDB spreads partitions across many storage nodes, replicates each
#   3-ways across AZs, and routes by an internal hash of the partition key; we use
#   modulo over in-process dicts. Partitions split automatically as data/traffic
#   grows — you never see partition boundaries.
# - GSIs are maintained ASYNCHRONOUSLY (eventually consistent, with their OWN
#   throughput) and can throttle independently; our GSI updates synchronously on
#   put. Strongly-consistent reads hit the leader replica; here there is one copy.
# - Capacity is RCU/WCU with burst buckets, autoscaling, and adaptive capacity
#   that isolates a hot key; we model a crude per-second meter. Item size, 1MB
#   query page limits, and pagination tokens are simplified away.
# - Transactions (TransactWriteItems), streams (change data capture), TTL, and
#   PartiQL are out of scope. The KEY MODELING lesson — design keys/GSIs around
#   access patterns so each is a single-partition Query — is what transfers.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Design the DATA MODEL AROUND THE ACCESS PATTERNS. Partition key = WHERE
#   (hash -> partition, O(1) get); sort key = ORDER within a partition (unlocks
#   cheap begins_with / between / latest-N range Queries). Never Scan in prod.
# - SINGLE-TABLE DESIGN: no joins, so co-locate many entity types in one item
#   collection (same PK, different SKs) and generic key names, so ONE Query
#   returns everything a screen needs (profile + orders in one request).
# - GSI vs LSI: LSI = same PK, new SK (local re-sort, strong reads, create-time
#   only). GSI = a brand-new PK/SK over the same items (new access pattern, own
#   capacity, eventually consistent, add anytime). When in doubt it's a GSI; a
#   sparse GSI only indexes items that have the key attribute — a cheap filter.
# - HOT PARTITIONS come from low-cardinality/monotonic keys (a date, a celebrity).
#   Adaptive capacity smooths but does not excuse it; the fix is a high-cardinality
#   or WRITE-SHARDED key, with reads fanning out across shards.
# - Capacity: provisioned (cheap, steady, can throttle on spikes) vs on-demand
#   (spiky, instant scale, pricier). Reads: eventual (default, half-cost, may miss
#   a just-written value) vs strong (leader read, 2x cost, not on GSIs).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Elhemali, M. et al., "Amazon DynamoDB: A Scalable, Predictably
#   Performant, and Fully Managed NoSQL Database Service" (2022, USENIX
#   ATC) — how partition/sort keys, adaptive capacity, and hot-partition
#   handling actually work in production —
#   https://www.usenix.org/system/files/atc22-elhemali.pdf
# - DeBrie, A., "The What, Why, and When of Single-Table Design with
#   DynamoDB" — the definitive walkthrough of collapsing many entities
#   into one table with GSIs — https://www.alexdebrie.com/posts/dynamodb-single-table/
# - DeCandia, G. et al., "Dynamo: Amazon's Highly Available Key-value
#   Store" (2007, SOSP) — the ancestor paper; consistent hashing and
#   quorums that DynamoDB's partitioning inherits —
#   https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
# =============================================================================
