"""
=============================================================================
Day 26 — DynamoDB: Partition/Sort Keys, Single-Table Design, GSI/LSI, Capacity
=============================================================================

Probed at: Amazon (its own paper/system — expect deep questions), Uber, Netflix,
Stripe, Airbnb. This is the highest-yield NoSQL topic in a modern SWE loop:
DynamoDB forces you to design the DATA MODEL AROUND THE ACCESS PATTERNS, which is
the exact mental flip an interviewer wants to see.

The one thing a candidate who has actually run DynamoDB says: "provisioning more
table capacity does NOT fix throttling." Per-partition throughput is capped
(~3000 RCU / ~1000 WCU) no matter how much you provision at the table level, so a
skewed key throttles while the table sits 90% idle. Someone who has only read the
marketing thinks capacity is a single table-wide dial; someone who has been paged
at 3am knows the dial is per-partition and the fix is the KEY, not the number.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO AWS, NO network, NO
real DynamoDB. We build a tiny partitioned table — `DynamoTable` — plus a
per-partition throughput model and an asynchronously-maintained GSI. We model the
parts that matter: partition key (PK) routing, sort key (SK) range queries within
a partition, item collections, secondary indexes, hot-partition throttling, and
consistent-vs-eventual reads — which is the part being examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE KEY MODEL — everything flows from this

Every item has a PRIMARY KEY, which is either:
  - just a PARTITION KEY (PK)  -> a pure key-value get, OR
  - PARTITION KEY + SORT KEY (SK)  -> a "composite" key.

  PARTITION KEY: an internal hash of the PK picks the physical PARTITION.
      Determines WHERE the item lives and how load is spread. get by PK is O(1).
  SORT KEY: within a partition, items are stored SORTED by SK. This unlocks
      RANGE QUERIES: "all items with PK=X and SK between A and B", "SK begins_with
      'ORDER#'", "the latest N". A Query hits ONE partition and scans a contiguous
      SK range — cheap and fast. (A Scan reads the WHOLE table — avoid it.)

An ITEM COLLECTION = all items sharing the same partition key (different SKs).
That is how you model one-to-many and store MULTIPLE ENTITY TYPES together. There
is a HARD LIMIT: an item collection can grow to at most 10GB if the table has a
Local Secondary Index (LSI). Without an LSI the collection is unbounded (it can
span partition splits); with one, all its items must fit in a single partition's
10GB, and once you hit that ceiling further writes to that collection FAIL
PERMANENTLY. An unbounded one-to-many under an LSI is a design bug that detonates
in production, not in the demo.

b) STORAGE, THE WRITE PATH, AND THE READ PATH

Each partition's data is replicated 3x across Availability Zones. One replica per
partition is the LEADER. Paxos is used to elect that leader. The write path:

    client -> request router: PutItem
    router hashes the PK -> the owning partition -> its LEADER replica
    leader applies the write and replicates to the other 2 AZ replicas
    once a QUORUM of replicas has the write, the leader ACKs the client
    the write is durable across AZs at the moment of the ack

The read path has two modes, and the difference is a real interview question:
  - EVENTUALLY CONSISTENT read (the DEFAULT): may be served by ANY replica,
    including one that has not yet caught up, so it can return a stale value.
    Costs HALF of a strongly-consistent read.
  - STRONGLY CONSISTENT read: always goes to the LEADER, so it reflects every
    acked write. Costs 2x an eventually-consistent read. NOT available on a GSI
    (a GSI has no leader you can pin — it is maintained asynchronously).

TRANSACTIONS: `TransactWriteItems` / `TransactGetItems` give all-or-nothing
across up to 100 items, but only within a SINGLE REGION, and each transactional
operation costs 2x the normal capacity. They are not a substitute for modeling.

c) SINGLE-TABLE DESIGN (the thing that confuses everyone)

Relational instinct: one table per entity, join at read time. DynamoDB has NO
JOINS. So you do the OPPOSITE: put MANY entity types in ONE table and pre-join
them into the same item collection, keyed so that ONE Query returns everything a
screen needs. You OVERLOAD the partition/sort keys — generic names (PK, SK) hold
different meanings per row type:

    PK              SK                 attributes...
    USER#123        PROFILE            name=alice, email=...
    USER#123        ORDER#2024-01-02   total=30, status=SHIPPED   <- same
    USER#123        ORDER#2024-01-05   total=12, status=NEW       <- partition
    ORDER#1001      ITEM#sku9          qty=2, price=15

  Query(PK="USER#123") -> the user's profile AND all their orders in ONE request,
      returning a HETEROGENEOUS item collection.
  Query(PK="USER#123", SK begins_with "ORDER#") -> just the orders, sorted by
      date because the SK embeds the date.

You design the keys by writing down the ACCESS PATTERNS first, then choosing
PK/SK (and GSIs) so each pattern is a single-partition Query. For a SECOND access
path you OVERLOAD A GSI the same way (a generic `GSI1PK`/`GSI1SK` that different
row types populate differently). This key-overloading idiom is the whole game and
the #1 thing Amazon interviewers probe.

d) SECONDARY INDEXES: GSI vs LSI

  LSI (Local Secondary Index): SAME partition key, DIFFERENT sort key. Lets you
      re-sort/query WITHIN a partition by another attribute. Must be created AT
      TABLE CREATION; shares the base partition's throughput; counts against the
      10GB item-collection limit; supports STRONGLY-CONSISTENT reads. Rarely the
      answer, and the 10GB coupling is a real trap.
  GSI (Global Secondary Index): a WHOLE NEW partition key + sort key over the same
      items — effectively a reshaped copy of the table maintained for you. Lets
      you query by a completely different attribute (e.g. "all orders with
      status=SHIPPED"). Can be ADDED ANYTIME. Has its OWN capacity. Is replicated
      ASYNCHRONOUSLY, so a GSI read is ALWAYS eventually consistent — there is no
      strong-read option. And the sharp edge: if a GSI is under-provisioned and
      throttles, the WRITE to the BASE TABLE is eventually throttled too, because
      DynamoDB will not let the base table run arbitrarily far ahead of an index
      it cannot update.

  PROJECTIONS control what a GSI copies: KEYS_ONLY (just the keys — smallest,
  but any other attribute needs a fetch back to the base table), INCLUDE (keys +
  a named subset), or ALL (the whole item — largest index, no fetch-back). This
  trades index storage/write cost against an extra base-table read.

Mnemonic: LSI = same PK, new SK (local re-sort, strong reads, create-time only).
GSI = new PK entirely (global re-partition, eventual only, add anytime). When in
doubt, it's a GSI.

e) HOT PARTITIONS, ADAPTIVE CAPACITY, CAPACITY MODES — the named pathology

THE PATHOLOGY IS HOT-PARTITION THROTTLING. Per-partition throughput is capped at
roughly 3000 RCU and 1000 WCU REGARDLESS of what you provision at the table
level. So if one partition key takes a disproportionate share of traffic (a
celebrity user, a monotonic date key like "METRICS#2026-07-03", a low-cardinality
PK), that single partition throttles at its cap while the rest of the table sits
idle — the table looks massively under-utilised on the dashboard and requests
still fail. This is the same skew problem as sharding on a monotonic key (Day 20).

Fixes, in order of preference:
  - Pick a HIGH-CARDINALITY / composite partition key so traffic spreads.
  - WRITE-SHARDING: append a deterministic suffix (PK = "DATE#2026-07-03#" +
    shard) so writes fan out across N synthetic partitions; reads must fan IN
    across all shards and merge.
  - ADAPTIVE CAPACITY: DynamoDB now automatically isolates a hot partition onto
    its own physical partition and shifts unused table capacity toward it. It
    smooths real skew but it is NOT INSTANTANEOUS and does NOT excuse a bad key —
    a sudden viral spike still throttles before adaptive capacity reacts.

Capacity modes:
- PROVISIONED vs ON-DEMAND: provisioned = you set RCU/WCU (cheaper at steady,
  predictable load; can autoscale but throttles on spikes). BURST CAPACITY lets a
  partition briefly borrow unused capacity from the last ~5 minutes. On-demand =
  pay per request, instant scale for spiky/unknown load, more expensive per unit.
- RCU/WCU ARITHMETIC: 1 WCU = one 1KB write per second (a 3.5KB write costs 4
  WCU — rounded up per KB). 1 RCU = one 4KB STRONGLY-consistent read per second,
  OR two 4KB EVENTUALLY-consistent reads (eventual is half price). Transactions
  double both.

f) DYNAMODB STREAMS AND TTL

STREAMS: an ordered change log PER ITEM (ordering is guaranteed within a partition
key, not globally), retained 24h. This is the CDC / outbox mechanism — you trigger
a Lambda, replicate to another store, or fan out events. TTL: set a timestamp
attribute and DynamoDB deletes expired items in the BACKGROUND — it is best-effort
and can lag hours behind the expiry time, so never rely on TTL for immediate
deletion or for hiding a value from a read.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Known access patterns at massive scale with predictable single-digit-ms latency:
  user sessions, shopping carts, device/IoT state, event sourcing, leaderboards.
- Key-value and one-to-many lookups you can express as a single-partition Query.
- Serverless stacks where you want zero servers to operate and per-request billing.
- Anything that fits the single-table idiom: a handful of access patterns you can
  enumerate up front and satisfy with the base table plus one or two GSIs.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Ad-hoc or ANALYTICAL queries: no joins, no arbitrary WHERE, no aggregation. If
  you need those, stream the table to S3 and query with Athena, or ETL into a
  warehouse (Redshift/Snowflake). Do NOT Scan a big table to answer a report.
- Access patterns you do NOT know up front. DynamoDB punishes late-discovered
  query needs; a relational database (Postgres) keeps you flexible. Reach for
  Dynamo only once the patterns are stable.
- Workloads needing MULTI-REGION STRONG consistency. Global Tables are
  multi-region but LAST-WRITER-WINS and eventually consistent across regions.
- Anything where cost is dominated by Scans or by huge items — you are paying
  DynamoDB prices for a workload a columnar store does for pennies.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- `ThrottledRequests`, `ReadThrottleEvents`, `WriteThrottleEvents` — THE 3AM PAGE.
  Non-zero throttling on an under-utilised table is the hot-partition signature.
- `ConsumedReadCapacityUnits` / `ConsumedWriteCapacityUnits` vs the provisioned
  ceiling — the LEADING indicator; watch the ratio climb toward 1.0 per partition,
  not just table-wide (table-wide hides the skew).
- `SuccessfulRequestLatency` (p99) — the lagging indicator that a customer felt it.
- `UserErrors` (client 4xx: bad request, conditional-check failure) vs
  `SystemErrors` (DynamoDB 5xx) — different root causes, do not conflate them.
- GSI `OnlineIndexThrottleEvents` — a throttled GSI backpressures base writes.
- Streams `IteratorAge` — a RISING iterator age means your consumer is falling
  behind; once it exceeds the 24h retention you PERMANENTLY LOSE change records.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "You're throttled. Just provision more table capacity, right?" (MISCONCEPTION)
   No — this is the classic wrong answer. Per-partition throughput is capped
   (~3000 RCU / ~1000 WCU) independent of the table total, so a skewed key
   throttles while the table is 90% idle. Provisioning more raises a ceiling you
   are not hitting. The fix is a higher-cardinality or write-sharded KEY (or let
   adaptive capacity isolate the hot partition), not a bigger number.

Q: "Can I do a strongly-consistent read on a GSI?" (MISCONCEPTION)
   Never. A GSI is maintained asynchronously and is ALWAYS eventually consistent;
   there is no strong-read option. If you need read-your-writes on that access
   path, query the base table (which supports strong reads) or accept the lag.

Q: "How do you model a user with their orders in one table?"
   Single-table design: overload PK/SK. PK="USER#123" with SK="PROFILE" for the
   profile and SK="ORDER#<date>" for each order. One Query on PK returns the whole
   heterogeneous item collection; a begins_with("ORDER#") narrows to orders,
   already sorted by date. A second access path gets an overloaded GSI.

Q: "GSI vs LSI — when does the difference bite?"
   LSI shares the partition key and must exist at table creation, supports strong
   reads, and drags the item collection into the 10GB limit. GSI has its own key
   and capacity, can be added later, is eventual-only, and can backpressure base
   writes if it throttles. Default to a GSI; reach for an LSI only when you need a
   strongly-consistent alternate sort within a bounded partition.

Q: "When would you NOT pick DynamoDB?"
   When the access patterns aren't known yet, when you need joins/ad-hoc
   analytics (use Postgres, or export to Athena/a warehouse), or when the workload
   is Scan-heavy. DynamoDB rewards a small, fixed set of key-based patterns and
   punishes flexibility.

Q: "How do you fan a change out to another system?"
   DynamoDB Streams: an ordered-per-item, 24h-retention change log. Trigger a
   Lambda for CDC / an outbox / cross-store replication. Watch `IteratorAge` — if
   the consumer lags past 24h you lose records.

Q: "Is TTL immediate?"
   No. TTL deletes are a best-effort BACKGROUND process that can lag hours. Never
   rely on it to hide a value promptly; filter expired items on read if it matters.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
The code models: PK hashing to a partition; SK-sorted item collections and range
Queries; single-table key overloading; a GSI as a reshaped view; a PER-PARTITION
throughput cap that throttles a hot key while the table has headroom; an
asynchronously-maintained index that a strong read cannot fix; and write-sharding
that spreads a hot key back under the cap. It deliberately omits the network, the
3x-AZ Paxos replication, real byte-level capacity accounting, item-size math,
pagination tokens, and the Streams/TTL background machinery.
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


# --- Per-partition throughput (the named pathology) -------------------------

# Real DynamoDB caps a single physical partition at roughly these rates no matter
# how much you provision table-wide. They are the reason "provision more" does not
# fix a hot key.
MAX_WCU_PER_PARTITION = 1000
MAX_RCU_PER_PARTITION = 3000


@dataclass
class PartitionedThroughput:
    """Table-level provisioned capacity spread across N partitions, WITH the
    hard per-partition cap that table-level provisioning cannot exceed.

    This is the model an interviewer wants: `table_wcu` is your dial, but each
    partition serves at most `min(table_wcu / num_partitions, cap)` per second, so
    a partition every write lands on throttles at the cap while the rest idle.
    """
    table_wcu: int
    num_partitions: int
    per_partition_consumed: dict[int, float] = field(default_factory=dict)
    total_consumed: float = 0.0

    def _fair_share(self) -> float:
        # Even split of the table dial across partitions (ignoring adaptive
        # capacity, which we model separately as an explicit isolation step).
        return self.table_wcu / self.num_partitions

    def partition_wcu_cap(self) -> float:
        """The effective per-partition ceiling: the smaller of the fair share of
        the table dial and the hard physical cap."""
        return min(self._fair_share(), MAX_WCU_PER_PARTITION)

    def write(self, partition_index: int, units: float = 1.0) -> bool:
        """Spend WCU on one partition. Returns False (THROTTLED) once that single
        partition exceeds its own ceiling — even if the table has headroom."""
        used = self.per_partition_consumed.get(partition_index, 0.0)
        if used + units > self.partition_wcu_cap():
            return False                        # THROTTLED on this partition
        self.per_partition_consumed[partition_index] = used + units
        self.total_consumed += units
        return True

    def headroom_fraction(self) -> float:
        """Fraction of the TABLE dial still unused — the dashboard number that
        looks fine while a single partition is on fire."""
        return 1.0 - (self.total_consumed / self.table_wcu)


@dataclass
class AsyncReplicatedGSI:
    """A GSI maintained ASYNCHRONOUSLY: base-table writes land in a pending queue
    and only appear in the index once `propagate()` runs. There is deliberately
    NO strongly-consistent read path — a GSI cannot be made read-your-writes.
    """
    pk_attr: str
    _index: dict[str, list[Item]] = field(default_factory=lambda: defaultdict(list))
    _pending: list[Item] = field(default_factory=list)

    def on_base_write(self, item: Item) -> None:
        self._pending.append(dict(item))        # not yet visible to index reads

    def propagate(self) -> int:
        """Apply buffered base-table writes to the index (the async catch-up)."""
        n = len(self._pending)
        for item in self._pending:
            if self.pk_attr in item:
                self._index[str(item[self.pk_attr])].append(item)
        self._pending.clear()
        return n

    def query(self, gpk: str, strongly_consistent: bool = False) -> list[Item]:
        if strongly_consistent:
            raise ValueError(
                "a GSI is ALWAYS eventually consistent — no strong read exists")
        return [dict(it) for it in self._index.get(gpk, [])]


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


def demo_hot_partition_throttles_despite_headroom() -> None:
    print("\nDemo 7: a hot partition throttles while the table is mostly idle")
    # Provision 10,000 WCU across 10 partitions -> a 1,000 WCU fair share each,
    # which happens to equal the hard per-partition cap.
    cap = PartitionedThroughput(table_wcu=10_000, num_partitions=10)
    assert cap.partition_wcu_cap() == 1000

    # Every write targets the SAME partition (a monotonic/celebrity key).
    served = sum(1 for _ in range(2000) if cap.write(partition_index=3))
    # It serves exactly its own 1,000-WCU ceiling, then throttles the rest...
    assert served == 1000
    # ...even though 90% of the TABLE's provisioned capacity is untouched.
    assert cap.headroom_fraction() == 0.9
    print(f"  one partition served {served} writes then throttled, with "
          f"{cap.headroom_fraction():.0%} of the table dial still free")
    print("  [ok] throttling is PER-PARTITION; 'provision more' does not fix a "
          "skewed key")


def demo_write_sharding_spreads_a_hot_key() -> None:
    print("\nDemo 8: write-sharding spreads the hot key back under the cap")
    cap = PartitionedThroughput(table_wcu=10_000, num_partitions=10)
    # Same 2,000 writes, but a shard suffix fans them across synthetic partitions.
    served = 0
    for i in range(2000):
        pk = write_sharded_pk("METRICS#2026-07-03", 10, f"EVT#{i:04d}")
        # Map the synthetic PK onto one of the 10 physical partitions.
        part = _partition_of(pk, 10)
        if cap.write(partition_index=part):
            served += 1
    # With load spread across partitions we serve far more than the single-key 1000
    # and touch multiple partitions.
    assert served > 1000
    assert len(cap.per_partition_consumed) > 1
    print(f"  sharded writes served {served} across "
          f"{len(cap.per_partition_consumed)} partitions (vs 1000 on one hot key)")
    print("  [ok] a write-sharding suffix is the hot-partition cure; read side "
          "must fan in and merge (Day 20's sharding trade-off)")


def demo_gsi_is_eventually_consistent() -> None:
    print("\nDemo 9: a GSI lags the base table and cannot be read strongly")
    gsi = AsyncReplicatedGSI(pk_attr="status")
    # A base-table write is buffered, NOT yet visible to a GSI query.
    gsi.on_base_write({"PK": "USER#7", "SK": "ORDER#2002", "status": "SHIPPED"})
    assert gsi.query("SHIPPED") == []            # stale: propagation hasn't run

    # There is no strong-read escape hatch on a GSI.
    strong_read_available = True
    try:
        gsi.query("SHIPPED", strongly_consistent=True)
    except ValueError:
        strong_read_available = False
    assert not strong_read_available

    # After async propagation the write shows up.
    assert gsi.propagate() == 1
    assert len(gsi.query("SHIPPED")) == 1
    print("  base write invisible to the GSI until propagation; strong read "
          "rejected; visible only after catch-up")
    print("  [ok] a GSI is ALWAYS eventually consistent (own capacity, async "
          "maintenance) — never a read-your-writes path")


def demo_how_real_dynamodb_differs() -> None:
    print(
        "\n[note] How the real system differs: real DynamoDB routes through a "
        "request router to partitions replicated 3x across AZs, with a Paxos-"
        "elected leader per partition and a quorum ack; capacity is metered in "
        "real RCU/WCU with burst buckets, autoscaling, and adaptive capacity that "
        "isolates a hot partition onto its own hardware (not instantly); GSIs "
        "replicate asynchronously with their own throughput and can backpressure "
        "base writes when throttled; Streams, TTL, transactions, and 1MB query "
        "pages are real background/limit machinery. This file models the key "
        "routing, the per-partition throttle, and the eventual-consistency "
        "semantics — the parts an interview actually examines."
    )


def main() -> None:
    demo_point_get_and_item_collection()
    demo_sort_key_range_query()
    demo_gsi_new_access_pattern()
    demo_sparse_gsi()
    demo_hot_partition_and_sharding()
    demo_capacity_and_consistency()
    demo_hot_partition_throttles_despite_headroom()
    demo_write_sharding_spreads_a_hot_key()
    demo_gsi_is_eventually_consistent()
    demo_how_real_dynamodb_differs()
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
# - THE PATHOLOGY IS HOT-PARTITION THROTTLING. Per-partition throughput is capped
#   (~3000 RCU / ~1000 WCU) regardless of the table dial, so a skewed key throttles
#   while the table sits idle. "Provision more" is the wrong answer — the fix is a
#   high-cardinality or WRITE-SHARDED key (reads fan in), or adaptive capacity
#   isolating the partition (not instant). Same skew as monotonic sharding (Day 20).
# - A GSI is ALWAYS eventually consistent (async maintenance, own capacity); there
#   is no strong-read option, and a throttled GSI can backpressure base writes.
#   An LSI shares the PK, is create-time only, allows strong reads, and drags the
#   item collection into the 10GB cap — an unbounded collection under an LSI fails.
# - Capacity: provisioned (cheap, steady, throttles on spikes, has burst) vs
#   on-demand (spiky, instant scale, pricier). 1 WCU = one 1KB write/s; 1 RCU =
#   one 4KB strong read/s or two eventual reads; transactions cost 2x.
# - Streams give an ordered-per-item 24h change log for CDC/outbox (watch
#   IteratorAge); TTL deletes in the background (best-effort, can lag hours). The
#   3am page is ThrottledRequests/ReadThrottleEvents/WriteThrottleEvents.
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
# - AWS docs — "Best practices for designing and using partition keys
#   effectively" — the per-partition throughput cap, adaptive capacity, and
#   write-sharding, straight from the source —
#   https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html
# - AWS docs — "Change data capture with DynamoDB Streams" — ordering
#   guarantees, 24h retention, and the IteratorAge you page on —
#   https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Streams.html
# =============================================================================
