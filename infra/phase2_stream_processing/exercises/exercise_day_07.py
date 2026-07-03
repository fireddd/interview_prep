"""
Exercise — Day 07: Kafka Streams & ksqlDB (duality, changelog state, joins)

Read content/day_07_kafka_streams_ksqldb.py first, then do this without peeking.

=============================================================================
QUIZ (answer out loud before coding)
=============================================================================
Q1. State stream-table duality precisely: what is a KStream, what is a KTable,
    and how do you turn one into the other?
Q2. In a KTable's changelog, what does a value of None mean, and what Kafka topic
    feature makes it work?
Q3. KStream-KTable join vs KStream-KStream join: which is a lookup/enrichment,
    which is windowed, and which side(s) drive output?
Q4. Where does Kafka Streams keep state, how is it made durable without a
    database, and what happens to that state during a rebalance?
Q5. (NOT / MONITOR) When would you NOT pick Kafka Streams (name the alternative),
    and what are the top operational signals you'd alert on?

--- ANSWERS ---
A1. A KStream is an unbounded log of independent events (facts). A KTable is a
    changelog interpreted as the LATEST value per key (a materialized view).
    Aggregate/reduce a stream keyed by k -> a table (latest per key); read a
    table's sequence of updates -> a stream of changes. Two views of one dataset.
A2. None is a TOMBSTONE: it deletes the key from the materialized table. It works
    because the changelog topic is LOG-COMPACTED — compaction keeps the latest
    value per key and physically removes keys whose latest value is a tombstone.
A3. KStream-KTable is a LOOKUP/enrichment: each stream event is joined with the
    table's CURRENT value for its key; only the STREAM side drives output.
    KStream-KStream is a WINDOWED join of two event streams (both sides within
    the window produce matches). Both require co-partitioning.
A4. In a LOCAL state store (RocksDB) for speed, made durable by dual-writing
    every update to a compacted CHANGELOG TOPIC in Kafka. On a rebalance the
    partition (and its task + state) is reassigned; the new owner RESTORES the
    store by replaying the changelog before resuming — state follows the partition.
A5. NOT Kafka Streams when sources/sinks aren't in Kafka or state is very large /
    windowing is complex (use Flink), or for big batch reprocessing (Spark), or
    when you need a centrally-operated processing cluster. Alerts: consumer lag,
    rebalance rate/duration, state-store restore time, changelog/compaction lag,
    under-replicated changelog partitions.

=============================================================================
HANDS-ON TASK — extend the simulation
=============================================================================
Implement (a) a changelog-materialized state store and (b) a KStream-KTable
enrichment join, and (c) a per-key count aggregation.

Fill in the stubs marked TODO(you). Requirements:
  * table_from_changelog(records): latest value per key; None = delete (tombstone).
  * ChangelogStore: put/delete write through to a changelog list; get reads local
    state; restore_from_changelog() rebuilds local state from the changelog.
  * stream_table_join(stream, table_dict, joiner): inner join — for each (k, v)
    event, if k is in the table, emit (k, joiner(v, table[k])); else drop it.
  * count_by_key(stream): return {key: count} AND the changelog of intermediate
    updates (each increment appended), proving duality/durability.
Then run this file: tests() must pass and it must exit 0.
"""

from __future__ import annotations

from typing import Any, Callable, Optional


def table_from_changelog(records: list[tuple[str, Any]]) -> dict[str, Any]:
    # TODO(you): fold the changelog into latest-per-key; None deletes the key.
    raise NotImplementedError


class ChangelogStore:
    def __init__(self, changelog: Optional[list] = None):
        # TODO(you): local dict state + a changelog list (durable source of truth)
        raise NotImplementedError

    def put(self, key: str, value: Any) -> None:
        # TODO(you): update local state AND append (key, value) to changelog.
        raise NotImplementedError

    def delete(self, key: str) -> None:
        # TODO(you): remove locally AND append a (key, None) tombstone.
        raise NotImplementedError

    def get(self, key: str) -> Optional[Any]:
        # TODO(you): read local state.
        raise NotImplementedError

    def restore_from_changelog(self) -> None:
        # TODO(you): rebuild local state by replaying the changelog.
        raise NotImplementedError


def stream_table_join(stream: list[tuple[str, Any]], table: dict[str, Any],
                      joiner: Callable[[Any, Any], Any]) -> list[tuple[str, Any]]:
    # TODO(you): inner KStream-KTable lookup join.
    raise NotImplementedError


def count_by_key(stream: list[tuple[str, Any]]):
    # TODO(you): return (counts_dict, changelog_of_updates).
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_table_from_changelog(records):
    table = {}
    for key, value in records:
        if value is None:
            table.pop(key, None)
        else:
            table[key] = value
    return table


class _RefStore:
    def __init__(self, changelog=None):
        self._state = {}
        self.changelog = changelog if changelog is not None else []

    def put(self, key, value):
        self._state[key] = value
        self.changelog.append((key, value))

    def delete(self, key):
        self._state.pop(key, None)
        self.changelog.append((key, None))

    def get(self, key):
        return self._state.get(key)

    def snapshot(self):
        return dict(self._state)

    def restore_from_changelog(self):
        self._state = _ref_table_from_changelog(self.changelog)


def _ref_stream_table_join(stream, table, joiner):
    out = []
    for k, v in stream:
        right = table.get(k)
        if right is not None:
            out.append((k, joiner(v, right)))
    return out


def _ref_count_by_key(stream):
    counts = {}
    changelog = []
    for k, _ in stream:
        counts[k] = counts.get(k, 0) + 1
        changelog.append((k, counts[k]))
    return counts, changelog


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # duality + tombstones
    changelog = [("u1", "NYC"), ("u2", "SF"), ("u1", "LA"), ("u2", None)]
    assert _ref_table_from_changelog(changelog) == {"u1": "LA"}

    # changelog store: mutate, "crash", restore from changelog
    store = _RefStore()
    store.put("a", 1); store.put("b", 2); store.put("a", 5); store.delete("b")
    assert store.snapshot() == {"a": 5}
    restored = _RefStore(changelog=list(store.changelog))
    restored.restore_from_changelog()
    assert restored.snapshot() == {"a": 5}

    # stream-table enrichment join (inner: u3 has no profile -> dropped)
    profiles = {"u1": "NYC", "u2": "SF"}
    clicks = [("u1", "/home"), ("u2", "/cart"), ("u3", "/x"), ("u1", "/pay")]
    enriched = _ref_stream_table_join(
        clicks, profiles, lambda page, city: f"{city}:{page}")
    assert enriched == [("u1", "NYC:/home"), ("u2", "SF:/cart"),
                        ("u1", "NYC:/pay")]

    # count aggregation + its changelog (duality/durability)
    counts, cl = _ref_count_by_key([("u1", 1), ("u2", 1), ("u1", 1), ("u1", 1)])
    assert counts == {"u1": 3, "u2": 1}
    assert cl == [("u1", 1), ("u2", 1), ("u1", 2), ("u1", 3)]

    # If the learner filled the public stubs, smoke-test them too.
    try:
        assert table_from_changelog([("k", 1), ("k", None)]) == {}
        s = ChangelogStore()
        s.put("x", 9)
        s2 = ChangelogStore(changelog=list(s.changelog))
        s2.restore_from_changelog()
        assert s2.get("x") == 9
        assert stream_table_join([("a", 1)], {"a": 10},
                                 lambda v, r: v + r) == [("a", 11)]
        c, _ = count_by_key([("a", 1), ("a", 1)])
        assert c == {"a": 2}
    except NotImplementedError:
        pass                                          # stubs not filled — ok


if __name__ == "__main__":
    tests()
    print("All tests passed.")
