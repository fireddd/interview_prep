"""
=============================================================================
Day 07 — Kafka Streams & ksqlDB: Stream-Table Duality & Changelog State
=============================================================================

Probed at: Confluent, LinkedIn, Uber, Stripe, DoorDash.

Kafka Streams is the reference answer for "stateful stream processing WITHOUT a
separate cluster — just a library in your app." ksqlDB is SQL on top of the same
engine. This file SIMULATES the core mechanisms IN ONE PROCESS — there is no real
Kafka broker, no RocksDB. It models the STREAM-TABLE DUALITY, STATE STORES backed
by CHANGELOG TOPICS (and restore from them), a KStream-KTable JOIN, a KTable
aggregation, and consumer-group REBALANCING that moves state between instances.
Python cannot run the real engine; it runs the *mechanism*.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Kafka Streams is a JAVA LIBRARY, not a cluster. Your app IS the processor;
scaling = running more instances of your app in the same consumer group. Kafka
does the hard parts (partitioning, ordering, offset tracking, group membership).

  a) KStream vs KTable — the STREAM-TABLE DUALITY.
        KStream : an unbounded sequence of independent FACTS/events (an append
                  log). "user clicked at t" — every record matters.
        KTable  : a CHANGELOG interpreted as the LATEST value per key (an
                  upsert/materialized view). "user's current city".
        Duality: a table is the snapshot you get by replaying a stream keeping
        the last value per key; a stream is the sequence of changes to a table.

        stream of changes         ->   table (latest per key)
        (u1, NYC)(u2, SF)(u1, LA) ->   {u1: LA, u2: SF}

  b) STATE STORES backed by CHANGELOG TOPICS. Stateful operators (aggregations,
     joins) keep a local key-value STATE STORE (RocksDB). Every update is ALSO
     written to a compacted CHANGELOG TOPIC in Kafka. The changelog is the
     durable source of truth: if an instance dies, another instance REBUILDS the
     store by replaying the changelog. Local store = speed; changelog = durability.

        put(k,v) --> local store (RocksDB)  and  --> changelog topic (Kafka)
        crash -> new instance replays changelog -> store restored

  c) JOINS.
        KStream-KTable : enrich each event with the CURRENT table value (lookup).
                         Only the stream side triggers output. (clicks x profile)
        KStream-KStream: windowed join of two event streams.
        KTable-KTable  : join two materialized views (upsert both sides).
     Co-partitioning is required: both sides keyed the same way, same partition
     count, so matching keys land on the same task.

  d) TASKS, PARTITIONS & REBALANCING. The topology is split into TASKS, one per
     input partition. Tasks are distributed across app instances in the consumer
     group. Add/remove an instance -> a REBALANCE reassigns partitions (and
     therefore tasks and their state). The new owner RESTORES state from the
     changelog before resuming — so state follows the partition.

  e) ksqlDB. A SQL layer over Kafka Streams: CREATE STREAM / CREATE TABLE and
     streaming SQL (SELECT ... EMIT CHANGES) compile down to the same topology,
     state stores, and changelogs. Same engine, SQL surface.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Event-driven microservices that need stateful stream processing INSIDE the app
  with no extra cluster to operate — enrichment, joins, per-key aggregations,
  materialized views serving interactive queries.
- Teams already all-in on Kafka who want processing co-located with the data and
  scaled by just running more app instances.
- Exactly-once processing WITHIN Kafka (read-process-write) via transactions.
- ksqlDB when the transformation is naturally expressed as SQL and you want fast
  iteration without writing/deploying a JVM app.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Data NOT in Kafka, or heavy multi-source pipelines. Kafka Streams reads/writes
  Kafka; if your sources/sinks are elsewhere, a general engine like FLINK
  (day_05) with many connectors fits better.
- Very LARGE state, complex event-time windowing, or the richest exactly-once
  across heterogeneous sinks — Flink's dedicated cluster and state backends are
  stronger; Kafka Streams state is bounded by your app instances' local disks.
- Heavy BATCH / historical reprocessing at scale — that's SPARK (day_06).
- When you need a standalone processing cluster your ops team manages centrally;
  Kafka Streams pushes that responsibility into every app deployment.
- Cross-cluster / cross-datacenter joins — co-partitioning within one Kafka
  cluster is the model; spanning clusters is painful.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- CONSUMER LAG per partition (records-lag-max). The core "are we keeping up?"
  signal; sustained lag means under-provisioned instances or a hot partition.
  This is the usual 3am page.
- REBALANCES: frequency and duration. Frequent rebalances (from crashes, long GC,
  or session timeouts) stall processing while state restores — "rebalance storms"
  are a classic Kafka Streams outage. Watch restore time.
- STATE STORE RESTORE TIME / changelog size. Big changelogs mean slow failover;
  compaction lag makes restores worse.
- PROCESS / PUNCTUATE latency, and commit latency (offsets + state committed
  together for exactly-once).
- Thread state (RUNNING vs REBALANCING), task count per instance, and
  under-replicated changelog partitions on the broker side.
- For ksqlDB: query status (RUNNING/ERROR), messages-processed-rate, and the
  same consumer lag on the query's internal topics.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Explain stream-table duality."
   A KStream is a log of independent events; a KTable is a changelog read as the
   latest value per key. Aggregate/reduce a stream keyed by k and you get a table
   (latest per key); observe the sequence of updates to a table and you get a
   stream of changes. They are two views of the same data.

Q: "KStream-KTable join vs KStream-KStream join?"
   KStream-KTable is a LOOKUP: each event is enriched with the table's current
   value for its key; only the stream drives output (great for enrichment).
   KStream-KStream is a WINDOWED join of two event streams (both sides within a
   time window produce matches).

Q: "How is state made fault-tolerant without a database?"
   Each state store is backed by a compacted CHANGELOG TOPIC in Kafka. Local
   RocksDB gives speed; the changelog gives durability. On failure another
   instance replays the changelog to rebuild the store, then resumes.

Q: "What happens on a rebalance?"
   Partitions (and their tasks + state) are reassigned across the group. The new
   owner restores each store from its changelog before processing, so state
   follows the partition. Frequent rebalances are costly — tune session/heartbeat
   and avoid long GC pauses; cooperative rebalancing reduces stop-the-world.

Q: "Kafka Streams vs Flink vs ksqlDB?"
   Kafka Streams = library, no cluster, best when everything is in Kafka and you
   want processing inside your service. Flink = dedicated cluster, richer event
   time/state/connectors for low-latency large-state jobs. ksqlDB = SQL over
   Kafka Streams for fast, declarative pipelines.

Q: "When would you NOT use Kafka Streams?"  (the anti-pattern probe)
   Sources/sinks outside Kafka, very large or complex event-time state, big batch
   reprocessing, or a need for a centrally-operated cluster -> Flink or Spark.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a StateStore backed by a changelog list (with restore-from-changelog),
KTable = latest-per-key over a changelog, a KStream-KTable enrichment join, a
KTable aggregation (count per key), and a rebalance that moves a partition's
state to a new task by replaying the changelog.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


# -----------------------------------------------------------------------------
# Importable helper: materialize a table from a changelog (stream-table duality).
# -----------------------------------------------------------------------------
def table_from_changelog(records: list[tuple[str, Any]]) -> dict[str, Any]:
    """A KTable is a changelog read as the LATEST value per key.

    A value of None is a TOMBSTONE (delete), matching Kafka log-compaction
    semantics. Pure and deterministic.
    """
    table: dict[str, Any] = {}
    for key, value in records:
        if value is None:
            table.pop(key, None)          # tombstone -> delete
        else:
            table[key] = value            # upsert -> latest wins
    return table


def partition_of(key: str, num_partitions: int) -> int:
    """Kafka's default-style key partitioner (stable hash)."""
    digest = hashlib.sha1(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % num_partitions


# -----------------------------------------------------------------------------
# State store backed by a changelog topic
# -----------------------------------------------------------------------------
class StateStore:
    """Local KV store whose every write is ALSO appended to a changelog topic.

    Local dict = speed (stands in for RocksDB). The changelog list = durability:
    restore_from_changelog rebuilds the store exactly, which is how Kafka Streams
    recovers state on failure or rebalance.
    """

    def __init__(self, name: str, changelog: Optional[list] = None):
        self.name = name
        self._store: dict[str, Any] = {}
        # The changelog is the durable source of truth (a compacted Kafka topic).
        self.changelog: list[tuple[str, Any]] = changelog if changelog is not None else []

    def put(self, key: str, value: Any) -> None:
        self._store[key] = value
        self.changelog.append((key, value))        # dual write to changelog

    def delete(self, key: str) -> None:
        self._store.pop(key, None)
        self.changelog.append((key, None))         # tombstone

    def get(self, key: str) -> Optional[Any]:
        return self._store.get(key)

    def snapshot(self) -> dict[str, Any]:
        return dict(self._store)

    def restore_from_changelog(self) -> None:
        """Rebuild local state by replaying the changelog (compaction applied)."""
        self._store = table_from_changelog(self.changelog)


# -----------------------------------------------------------------------------
# KTable: a materialized view over a changelog, backed by a state store
# -----------------------------------------------------------------------------
class KTable:
    def __init__(self, name: str):
        self.store = StateStore(name)

    def upsert(self, key: str, value: Any) -> None:
        self.store.put(key, value)

    def get(self, key: str) -> Optional[Any]:
        return self.store.get(key)

    def to_dict(self) -> dict[str, Any]:
        return self.store.snapshot()

    def to_changelog_stream(self) -> list[tuple[str, Any]]:
        """Duality the other direction: a table's changes AS a stream."""
        return list(self.store.changelog)


# -----------------------------------------------------------------------------
# KStream: a sequence of events with the streaming operators we need
# -----------------------------------------------------------------------------
@dataclass
class KStream:
    records: list[tuple[str, Any]]           # (key, value) events

    def filter(self, pred: Callable[[str, Any], bool]) -> "KStream":
        return KStream([(k, v) for k, v in self.records if pred(k, v)])

    def map_values(self, fn: Callable[[Any], Any]) -> "KStream":
        return KStream([(k, fn(v)) for k, v in self.records])

    def join_ktable(self, table: KTable,
                    joiner: Callable[[Any, Any], Any]) -> "KStream":
        """KStream-KTable LOOKUP join: enrich each event with the table's
        current value for its key. Events with no table match are dropped
        (inner join); only the stream side drives output.
        """
        out = []
        for k, v in self.records:
            right = table.get(k)
            if right is not None:
                out.append((k, joiner(v, right)))
        return KStream(out)

    def group_by_key_count(self, table_name: str = "counts") -> KTable:
        """KTable aggregation: count events per key, materialized + changelogged.

        Reducing a stream keyed by k into a per-key aggregate yields a KTable —
        stream-table duality in action. Each update is written through the state
        store (and thus the changelog).
        """
        table = KTable(table_name)
        for k, _ in self.records:
            current = table.get(k) or 0
            table.upsert(k, current + 1)     # goes to store + changelog
        return table


# -----------------------------------------------------------------------------
# Rebalancing: move a partition's task + state to another instance
# -----------------------------------------------------------------------------
@dataclass
class Task:
    """One task per input partition; owns the state store for that partition."""
    partition: int
    store: StateStore
    owner: str


def assign_tasks(partitions: list[int], instances: list[str]) -> dict[int, str]:
    """Range-style assignment of partitions to consumer-group instances."""
    assignment: dict[int, str] = {}
    for i, p in enumerate(partitions):
        assignment[p] = instances[i % len(instances)]
    return assignment


# =============================================================================
# DEMOS
# =============================================================================

def demo_stream_table_duality() -> None:
    """A changelog stream materializes to a table; the table emits a changelog."""
    changelog = [("u1", "NYC"), ("u2", "SF"), ("u1", "LA"), ("u2", None)]
    table = table_from_changelog(changelog)
    # Latest value per key; u2 was tombstoned (deleted).
    assert table == {"u1": "LA"}, table

    # The other direction: build a KTable, read its changes back out as a stream.
    kt = KTable("city")
    kt.upsert("u1", "NYC"); kt.upsert("u1", "LA")
    assert kt.to_dict() == {"u1": "LA"}
    assert kt.to_changelog_stream() == [("u1", "NYC"), ("u1", "LA")]
    print("[ok] stream-table duality: changelog <-> latest-per-key table")


def demo_stream_table_join() -> None:
    """Enrich a click stream with a user-profile KTable (lookup join)."""
    profiles = KTable("profiles")
    profiles.upsert("u1", {"city": "NYC"})
    profiles.upsert("u2", {"city": "SF"})

    clicks = KStream([("u1", "/home"), ("u2", "/cart"),
                      ("u3", "/home"),          # no profile -> dropped (inner)
                      ("u1", "/checkout")])
    enriched = clicks.join_ktable(
        profiles, joiner=lambda page, prof: f"{prof['city']}:{page}")
    assert enriched.records == [
        ("u1", "NYC:/home"), ("u2", "SF:/cart"), ("u1", "NYC:/checkout")
    ], enriched.records
    print(f"[ok] KStream-KTable join enriched clicks: {enriched.records}")


def demo_ktable_aggregation() -> None:
    """groupByKey().count() over a stream produces a changelogged KTable."""
    clicks = KStream([("u1", "x"), ("u2", "x"), ("u1", "x"), ("u1", "x")])
    counts = clicks.group_by_key_count()
    assert counts.to_dict() == {"u1": 3, "u2": 1}, counts.to_dict()
    # Every intermediate update was written to the changelog (durability).
    assert counts.store.changelog == [
        ("u1", 1), ("u2", 1), ("u1", 2), ("u1", 3)
    ]
    print(f"[ok] KTable aggregation (count per key): {counts.to_dict()}")


def demo_changelog_restore() -> None:
    """Kill the local store; a new instance rebuilds it from the changelog."""
    store = StateStore("agg")
    store.put("a", 1); store.put("b", 2); store.put("a", 5); store.delete("b")
    assert store.snapshot() == {"a": 5}

    # Instance crash: local store lost, but the changelog survives in Kafka.
    surviving_changelog = list(store.changelog)
    restored = StateStore("agg", changelog=surviving_changelog)
    restored.restore_from_changelog()
    assert restored.snapshot() == {"a": 5}, restored.snapshot()
    print("[ok] state store restored from changelog after crash -> {'a': 5}")


def demo_rebalance_moves_state() -> None:
    """A rebalance reassigns a partition; the new owner restores state from the
    changelog before serving — state follows the partition."""
    # Two partitions, initially one instance (appA) owns both.
    keys = ["u1", "u2", "u3", "u4"]
    parts = sorted({partition_of(k, 2) for k in keys})
    assert len(parts) == 2                     # both partitions are populated
    assign_before = assign_tasks(parts, ["appA"])
    assert set(assign_before.values()) == {"appA"}

    # A second instance joins -> REBALANCE reassigns partitions across the group.
    assign_after = assign_tasks(parts, ["appA", "appB"])
    moved = [p for p in parts if assign_before[p] != assign_after[p]]
    assert moved, "expected at least one partition to change owner"
    part = moved[0]                            # a partition that changed hands

    # Build that partition's state while appA owned it (writes go to changelog).
    src_store = StateStore(f"counts-p{part}")
    for k in keys:
        if partition_of(k, 2) == part:
            cur = src_store.get(k) or 0
            src_store.put(k, cur + 1)
    original = src_store.snapshot()

    # The new owner rebuilds the store purely from the changelog (no shared disk).
    migrated = StateStore(f"counts-p{part}", changelog=list(src_store.changelog))
    migrated.restore_from_changelog()
    assert migrated.snapshot() == original, (migrated.snapshot(), original)
    print(f"[ok] rebalance: partition {part} moved "
          f"{assign_before[part]} -> {assign_after[part]}, state restored "
          f"intact ({original})")


def demo_ksqldb_view() -> None:
    """ksqlDB CREATE TABLE ... AS SELECT count(*) compiles to the same topology.

    We just show the SQL-ish surface produces the same aggregate KTable.
    """
    #   CREATE TABLE clicks_by_user AS
    #     SELECT user, COUNT(*) FROM clicks GROUP BY user EMIT CHANGES;
    clicks = KStream([("u1", 1), ("u1", 1), ("u2", 1)])
    clicks_by_user = clicks.group_by_key_count("clicks_by_user")
    assert clicks_by_user.to_dict() == {"u1": 2, "u2": 1}
    print("[ok] ksqlDB SELECT COUNT(*) GROUP BY == the same KTable aggregation")


def demo_how_real_kafka_streams_differs() -> None:
    print(
        "[note] How the real system differs: real Kafka Streams runs inside your "
        "JVM app, keeps state in RocksDB, and dual-writes each update to a "
        "compacted CHANGELOG topic in Kafka; tasks map 1:1 to input partitions "
        "and move on consumer-group rebalances (cooperative rebalancing reduces "
        "stop-the-world); exactly-once uses Kafka transactions to commit offsets "
        "and state atomically. This file models duality, changelog restore, "
        "joins, and rebalancing — not the broker or RocksDB."
    )


def main() -> None:
    demo_stream_table_duality()
    demo_stream_table_join()
    demo_ktable_aggregation()
    demo_changelog_restore()
    demo_rebalance_moves_state()
    demo_ksqldb_view()
    demo_how_real_kafka_streams_differs()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Kafka Streams is a LIBRARY, not a cluster: your app is the processor and you
#   scale by running more instances in the same consumer group. Kafka handles
#   partitioning, ordering, offsets, and group membership.
# - STREAM-TABLE DUALITY: a KStream is a log of events; a KTable is a changelog
#   read as the latest value per key (None = tombstone). Aggregate a stream ->
#   table; observe a table's changes -> stream. table_from_changelog() shows it.
# - STATE STORES are backed by compacted CHANGELOG TOPICS: local RocksDB for
#   speed, changelog for durability. On crash/rebalance a new instance REPLAYS
#   the changelog to rebuild the store — state follows the partition.
# - JOINS: KStream-KTable is an enrichment LOOKUP (only the stream drives output);
#   KStream-KStream is windowed; KTable-KTable joins two views. All require
#   co-partitioning (same key, same partition count).
# - REBALANCING reassigns partitions/tasks/state across instances and is a top
#   operational risk (restore time, rebalance storms). Monitor consumer lag,
#   rebalance rate/duration, and restore time. Prefer Kafka Streams when
#   everything is in Kafka; reach for Flink (large/complex state, many
#   connectors) or Spark (big batch) when it isn't.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kafka Streams docs, "Core Concepts" — the stream-table duality,
#   KStream vs KTable, and time semantics —
#   https://kafka.apache.org/documentation/streams/core-concepts
# - Kafka Streams docs, "Architecture" — tasks per partition, state stores,
#   changelog-backed fault tolerance, and rebalancing —
#   https://kafka.apache.org/documentation/streams/architecture
# - Confluent, "Introducing Kafka Streams: Stream Processing Made Simple"
#   (Jay Kreps) — the library model and stream/table duality argued —
#   https://www.confluent.io/blog/introducing-kafka-streams-stream-processing-made-simple/
# - ksqlDB docs, "Stream Processing" — SQL over the same engine: streams,
#   tables, and materialized views —
#   https://docs.ksqldb.io/en/latest/concepts/stream-processing/
# =============================================================================
