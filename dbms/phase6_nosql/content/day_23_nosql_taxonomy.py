"""
=============================================================================
Day 23 — NoSQL Taxonomy: The Families, BASE vs ACID, and When to Reach for It
=============================================================================

Probed at: Amazon, Uber, Google, Meta, Netflix — every system-design loop that
touches storage.

"NoSQL" is a terrible name (it means "Not Only SQL", not "no SQL"). It is not
one thing — it is a half-dozen storage FAMILIES that each drop some relational
guarantee to buy scale, latency, or a better fit for a specific access pattern.
The senior-level skill an interviewer probes is NOT "can you name Mongo" — it is
"can you map a WORKLOAD to the family whose data model and access pattern fit,
and say out loud what you gave up to get there."

This file is a CLEARLY-LABELED IN-PROCESS SIMULATION. Nothing here talks to a
real database. We model the *decision*: a `recommend_store(workload)` function
that encodes the tradeoffs an interviewer wants you to reason about, plus tiny
data-model sketches so the differences are concrete, not hand-wavy.

-----------------------------------------------------------------------------
THE FAMILIES (memorize the one-liners)
-----------------------------------------------------------------------------
  KEY-VALUE       (Redis, DynamoDB, Aerospike, Memcached)
      A giant dict: get/put/delete by primary key. O(1) point access, no
      server-side query over values. Fastest thing there is. Sessions, caches,
      feature flags, shopping carts.

  DOCUMENT        (MongoDB, Couchbase, DynamoDB(doc mode), Firestore)
      Self-contained JSON-ish documents grouped in collections. Flexible schema,
      rich queries WITHIN a document, no joins across them. Catalogs, user
      profiles, CMS, anything with nested/variable shape.

  WIDE-COLUMN     (Cassandra, ScyllaDB, HBase, Bigtable)
      Rows keyed by a partition key, each holding a wide, sparse set of columns;
      you design the table AROUND the query. Massive write throughput, linear
      scale-out, tunable consistency. Time-ordered event logs, IoT, messaging.

  TIME-SERIES     (InfluxDB, TimescaleDB, Prometheus)
      Append-heavy (timestamp, tags, fields) points; auto-retention and
      downsampling. Metrics, sensor data, observability.

  SEARCH          (Elasticsearch, OpenSearch, Solr)
      Inverted index for full-text + relevance ranking + aggregations. A search
      LAYER, usually not your source of truth. Logs, product search, autocomplete.

  IN-MEMORY       (Redis, Memcached)
      Data lives in RAM for microsecond access; durability is optional/secondary.
      Caches, rate limiters, leaderboards, ephemeral queues.

  GRAPH           (Neo4j, Neptune, JanusGraph)
      Nodes + edges as first-class citizens; O(1) hop traversal instead of
      recursive joins. Social graphs, fraud rings, recommendations, permissions.

-----------------------------------------------------------------------------
THE FAMILY MATRIX (the four you get asked to compare head-to-head)
-----------------------------------------------------------------------------
  Attribute      | Key-Value    | Document   | Wide-Column | Graph
  ---------------+--------------+------------+-------------+------------
  Data model     | opaque val   | JSON docs  | sparse wide | nodes +
                 | by key       | in colls   | col rows    | edges
  Primary access | O(1) get/put | query in   | query baked | multi-hop
                 | by key       | one doc    | into table  | traversal
  Scaling model  | hash-part.,  | shard by   | linear add- | hard to
                 | linear       | shard key  | node ring   | shard
  Consistency    | tunable      | tunable    | tunable     | often 1-
  (default)      | (AP-lean)    | (doc-atom) | (quorum)    | node/strong
  Killer use     | sessions,    | catalogs,  | event logs, | social,
                 | carts,cache  | profiles   | IoT, msgs   | fraud rings
  Example        | Redis,       | MongoDB,   | Cassandra,  | Neo4j,
  engines        | DynamoDB     | Couchbase  | HBase       | Neptune

-----------------------------------------------------------------------------
ACID vs BASE — the trade you are actually making
-----------------------------------------------------------------------------
  ACID (classic RDBMS):  Atomicity, Consistency, Isolation, Durability.
      Every reader sees a single, correct, up-to-date truth. You pay for it with
      coordination — which caps write throughput and hurts you across a WAN.

  BASE (many NoSQL):     Basically Available, Soft state, Eventually consistent.
      The system stays up and fast under partition/scale; different replicas may
      briefly disagree and CONVERGE later. You trade "always correct now" for
      "always available, correct soon."

  CAP in one breath: under a network Partition you must choose Availability OR
  Consistency. RDBMS on a single node dodges the choice; a distributed store
  cannot. "Eventually consistent" is a CHOICE, not a bug — it is the price of
  staying available while scaled across machines.

-----------------------------------------------------------------------------
WHEN NoSQL BEATS RELATIONAL ... AND WHEN IT DOESN'T
-----------------------------------------------------------------------------
NoSQL wins when:
  - The access pattern is known and narrow (get-by-key, append, one query shape)
    and you need it to scale horizontally to huge volume / very low latency.
  - The data is naturally hierarchical/schemaless (documents) or a graph.
  - You need microsecond reads (in-memory) or millions of writes/sec (wide-col).

Relational wins (do NOT reach for NoSQL) when:
  - You need ad-hoc queries and JOINs across many entities (analytics, reporting).
  - You need multi-row/multi-table transactions with strong invariants (money).
  - Your data is modest in size — a single Postgres box handles a LOT, and gives
    you ACID, SQL, and joins for free. "We might scale someday" is not a reason.

The honest senior answer is usually POLYGLOT PERSISTENCE: Postgres for the
system of record, Redis for the cache, Elasticsearch for search, a time-series
DB for metrics. Different workloads, different stores. (That is the capstone.)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# --- The knowledge base: one row per family --------------------------------

@dataclass(frozen=True)
class StoreFamily:
    """A NoSQL (or relational) family and the shape of problem it fits."""
    name: str
    examples: tuple[str, ...]
    data_model: str
    access_pattern: str
    consistency: str          # "ACID" | "BASE/tunable" | "cache"
    picks_when: str


FAMILIES: dict[str, StoreFamily] = {
    "relational": StoreFamily(
        "Relational (SQL)", ("PostgreSQL", "MySQL", "SQLite"),
        "Tables of typed rows; foreign keys; normalized.",
        "Ad-hoc SQL, JOINs across entities, multi-row transactions.",
        "ACID",
        "System of record, strong invariants, ad-hoc queries, joins.",
    ),
    "key_value": StoreFamily(
        "Key-Value", ("Redis", "DynamoDB", "Aerospike", "Memcached"),
        "A distributed dict: opaque value addressed by primary key.",
        "O(1) get/put/delete by key. No query over the value body.",
        "tunable",
        "Sessions, carts, feature flags, low-latency point lookups.",
    ),
    "document": StoreFamily(
        "Document", ("MongoDB", "Couchbase", "Firestore"),
        "Self-contained JSON documents grouped in collections.",
        "Query WITHIN a document; secondary indexes; no cross-doc joins.",
        "tunable",
        "Variable/nested shape: profiles, catalogs, CMS.",
    ),
    "wide_column": StoreFamily(
        "Wide-Column", ("Cassandra", "ScyllaDB", "HBase", "Bigtable"),
        "Partition-keyed rows of sparse, wide, sorted columns.",
        "Query designed INTO the table; range scan within a partition.",
        "tunable",
        "Huge write volume, time-ordered events, linear scale-out.",
    ),
    "time_series": StoreFamily(
        "Time-Series", ("InfluxDB", "TimescaleDB", "Prometheus"),
        "(timestamp, tags, fields) points; retention + rollups built in.",
        "Append + time-range scan + downsample/aggregate.",
        "tunable",
        "Metrics, sensors, observability, high-cardinality telemetry.",
    ),
    "search": StoreFamily(
        "Search", ("Elasticsearch", "OpenSearch", "Solr"),
        "Inverted index over analyzed text + doc store.",
        "Full-text match, relevance ranking (BM25), aggregations.",
        "BASE",
        "Full-text search, log analytics, faceting — as a LAYER.",
    ),
    "in_memory": StoreFamily(
        "In-Memory", ("Redis", "Memcached"),
        "Data structures held in RAM; durability optional.",
        "Microsecond get/put; native lists/sets/sorted-sets/counters.",
        "cache",
        "Caches, rate limiters, leaderboards, ephemeral queues.",
    ),
    "graph": StoreFamily(
        "Graph", ("Neo4j", "Neptune", "JanusGraph"),
        "Nodes and edges as first-class, index-free adjacency.",
        "Multi-hop traversal in O(edges), not recursive JOINs.",
        "tunable",
        "Social graphs, fraud rings, recommendations, permissions.",
    ),
}


# --- The workload description an interviewer hands you ----------------------

@dataclass
class Workload:
    """A caricature of the requirements you get in a design round.

    Fields are intentionally the axes an interviewer probes. Defaults are the
    'boring' relational answer, so you only set what actually matters.
    """
    name: str
    primary_access: str = "point"       # point | range | full_text | traversal | adhoc | append
    needs_joins: bool = False
    needs_multi_row_txn: bool = False    # strong invariants across rows (money)
    latency_sensitive: bool = False      # sub-millisecond / microsecond target
    write_heavy: bool = False            # firehose of writes, scale-out needed
    schema: str = "fixed"               # fixed | flexible | nested | graph | timeseries
    ephemeral: bool = False              # OK to lose on restart (cache-like)
    huge_scale: bool = False             # beyond a single big box
    notes: str = ""


@dataclass
class Recommendation:
    family_key: str
    family: StoreFamily
    reason: str
    runners_up: list[str] = field(default_factory=list)


# --- The importable, deterministic decision helper -------------------------

def recommend_store(workload: Workload) -> Recommendation:
    """Map a Workload to the best-fit StoreFamily with a one-line justification.

    This encodes the SAME decision tree you should say out loud in an interview.
    It is deterministic and pure (no I/O), so it is unit-testable. Order of the
    checks IS the priority: hard invariants first, then access pattern, then the
    scale/latency modifiers.
    """
    # 1) Money-grade invariants trump everything: you need ACID + transactions.
    if workload.needs_multi_row_txn:
        return Recommendation(
            "relational", FAMILIES["relational"],
            "Multi-row transactional invariants require ACID — start relational; "
            "reach for NoSQL only for the pieces that don't need the transaction.",
            ["wide_column"],
        )

    # 2) Ad-hoc queries + joins across entities: that IS the relational sweet spot.
    if workload.needs_joins or workload.primary_access == "adhoc":
        return Recommendation(
            "relational", FAMILIES["relational"],
            "Ad-hoc queries and cross-entity JOINs are what SQL engines and their "
            "planners exist for; NoSQL would force you to denormalize and re-implement joins.",
            ["document"],
        )

    # 3) Access pattern dominates the remaining choices.
    if workload.primary_access == "full_text":
        return Recommendation(
            "search", FAMILIES["search"],
            "Full-text relevance ranking needs an inverted index — a search engine, "
            "kept in sync FROM your system of record (search is a layer, not the truth).",
            ["document"],
        )
    if workload.primary_access == "traversal" or workload.schema == "graph":
        return Recommendation(
            "graph", FAMILIES["graph"],
            "Multi-hop relationship traversal is O(edges) on a graph store but a "
            "pile of recursive self-joins in SQL — model it as nodes and edges.",
            ["relational"],
        )
    if workload.primary_access == "append" or workload.schema == "timeseries":
        return Recommendation(
            "time_series", FAMILIES["time_series"],
            "Append-only timestamped points with retention + downsampling are exactly "
            "what a time-series DB automates; relational chokes on high-cardinality metrics.",
            ["wide_column"],
        )

    # 4) Ephemeral + latency-sensitive point access: an in-memory cache.
    if workload.ephemeral and workload.latency_sensitive:
        return Recommendation(
            "in_memory", FAMILIES["in_memory"],
            "Microsecond point access on data you can afford to lose on restart is "
            "an in-memory store's whole reason to exist (cache / rate-limit / leaderboard).",
            ["key_value"],
        )

    # 5) Firehose of writes at scale beyond one box: wide-column.
    if workload.write_heavy and workload.huge_scale:
        return Recommendation(
            "wide_column", FAMILIES["wide_column"],
            "A write firehose that must scale horizontally with tunable consistency "
            "is the wide-column sweet spot (LSM write path, partition-per-key).",
            ["key_value"],
        )

    # 6) Nested/flexible schema with per-document queries: document store.
    if workload.schema in ("flexible", "nested"):
        return Recommendation(
            "document", FAMILIES["document"],
            "Variable, nested, self-contained records queried one document at a time "
            "fit a document store's flexible schema without migrations.",
            ["key_value"],
        )

    # 7) Simple point get/put by key at scale/low latency: key-value.
    if workload.primary_access == "point" and (workload.latency_sensitive or workload.huge_scale):
        return Recommendation(
            "key_value", FAMILIES["key_value"],
            "Pure get/put by primary key with a latency or scale target is a key-value "
            "store — O(1) access, horizontal partitioning, no query engine to pay for.",
            ["in_memory"],
        )

    # 8) Nothing exotic — a single relational box is the right, boring default.
    return Recommendation(
        "relational", FAMILIES["relational"],
        "No scale, latency, or shape pressure that beats SQL — default to a single "
        "relational box; it gives you ACID, joins, and ad-hoc queries for free.",
        ["document"],
    )


def is_base_by_default(family_key: str) -> bool:
    """True if the family relaxes strong consistency by default (BASE-ish)."""
    return FAMILIES[family_key].consistency in ("BASE", "tunable", "cache")


# --- Demos ------------------------------------------------------------------

def demo_family_catalog() -> None:
    print("Demo 1: the NoSQL families and their one-line fit")
    for fam in FAMILIES.values():
        print(f"  {fam.name:16s} e.g. {fam.examples[0]:14s} -> {fam.picks_when}")
    assert len(FAMILIES) == 8  # 7 NoSQL families + relational baseline
    print("  [ok] 8 families catalogued")


def demo_routing_decisions() -> None:
    print("\nDemo 2: recommend_store maps workloads to families (says the WHY)")
    cases = [
        (Workload("payments ledger", needs_multi_row_txn=True), "relational"),
        (Workload("BI dashboards", primary_access="adhoc", needs_joins=True), "relational"),
        (Workload("product search box", primary_access="full_text"), "search"),
        (Workload("friend-of-friend graph", primary_access="traversal"), "graph"),
        (Workload("server CPU metrics", schema="timeseries", primary_access="append"), "time_series"),
        (Workload("web session cache", ephemeral=True, latency_sensitive=True), "in_memory"),
        (Workload("IoT event firehose", write_heavy=True, huge_scale=True), "wide_column"),
        (Workload("user profiles", schema="nested"), "document"),
        (Workload("feature-flag lookups", primary_access="point", huge_scale=True), "key_value"),
        (Workload("tiny internal CRUD app"), "relational"),
    ]
    for wl, expected in cases:
        rec = recommend_store(wl)
        print(f"  {wl.name:24s} -> {rec.family.name:16s} :: {rec.reason.split(' — ')[0][:52]}")
        assert rec.family_key == expected, f"{wl.name}: got {rec.family_key}, want {expected}"
    print("  [ok] all 10 workloads routed to the expected family")


def demo_base_vs_acid() -> None:
    print("\nDemo 3: which families relax strong consistency by default")
    assert is_base_by_default("key_value") is True
    assert is_base_by_default("search") is True
    assert is_base_by_default("relational") is False
    for key in ("relational", "key_value", "wide_column", "search"):
        label = "BASE-ish" if is_base_by_default(key) else "ACID"
        print(f"  {FAMILIES[key].name:16s} default -> {label}")
    print("  [ok] relational is ACID; the rest trade it for scale/availability")


def demo_priority_over_pattern() -> None:
    print("\nDemo 4: hard invariants OUTRANK a tempting access pattern")
    # A write-heavy, huge-scale workload LOOKS like wide-column ... but if it
    # also needs multi-row transactions, correctness wins: relational (or a
    # NewSQL variant), not eventual consistency.
    wl = Workload("bank ledger at scale", write_heavy=True, huge_scale=True,
                  needs_multi_row_txn=True)
    rec = recommend_store(wl)
    assert rec.family_key == "relational"
    print(f"  {wl.name} -> {rec.family.name} (txn invariant beats the write pattern)")
    print("  [ok] you never trade correctness for scale unless the domain allows it")


def main() -> None:
    demo_family_catalog()
    demo_routing_decisions()
    demo_base_vs_acid()
    demo_priority_over_pattern()
    print("\nAll demos passed (in-process decision simulation — no real database).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINES DIFFER
# =============================================================================
# This file simulates the DECISION, not any engine. Real stores blur the lines:
# DynamoDB is key-value AND document AND (via GSIs) queryable; Redis is in-memory
# AND (with modules) a document/search/time-series store; Postgres has JSONB
# (document), pg_trgm/tsvector (search), and TimescaleDB (time-series) extensions.
# So "which family" is a starting point, not a law — and one product often spans
# several. The reasoning (map workload -> guarantee you can give up) is the part
# that transfers; the product names shift year to year.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - "NoSQL" is 7 FAMILIES (KV, document, wide-column, time-series, search,
#   in-memory, graph), each dropping a relational guarantee to buy scale, latency,
#   or a better fit for one access pattern. Name the family by the WORKLOAD.
# - ACID vs BASE is the core trade: strong-and-coordinated vs available-and-
#   eventually-consistent. CAP forces the choice only under a partition, which is
#   only a concern once you are distributed across machines.
# - Route by priority: hard invariants (multi-row txn) and ad-hoc joins -> stay
#   relational; then let the ACCESS PATTERN pick (full_text->search, traversal->
#   graph, append->time-series); scale/latency modifiers pick KV vs in-memory vs
#   wide-column. `recommend_store` encodes exactly that order.
# - NoSQL does NOT win by default. A single Postgres box gives you ACID, joins,
#   and ad-hoc SQL for free and scales further than people think. "Might scale
#   someday" is not a reason to give those up today.
# - The real senior answer is usually POLYGLOT PERSISTENCE: SQL system-of-record
#   + Redis cache + Elasticsearch search + time-series metrics. Different
#   workloads, different stores — which is exactly this phase's capstone.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Pritchett, D., "BASE: An Acid Alternative" (ACM Queue 2008) — the
#   canonical argument for trading strong consistency for availability, and
#   where the BASE (Basically Available, Soft-state, Eventual consistency)
#   acronym in this lesson comes from —
#   https://queue.acm.org/detail.cfm?id=1394128
# - DeCandia, G. et al., "Dynamo: Amazon's Highly Available Key-value
#   Store" (2007, SOSP) — the founding paper of the key-value family:
#   consistent hashing, quorums, and eventual consistency —
#   https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
# - Chang, F. et al., "Bigtable: A Distributed Storage System for
#   Structured Data" (2006, OSDI) — the wide-column family's origin: a
#   sparse, sorted, column-family map over SSTables —
#   https://research.google.com/archive/bigtable-osdi06.pdf
# =============================================================================
