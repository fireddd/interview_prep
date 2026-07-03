"""
=============================================================================
PHASE 9 CAPSTONE: REAL-TIME ANALYTICS PIPELINE
=============================================================================
A self-contained, systems-flavored LLD build that composes the distributed
patterns from this phase into ONE runnable, in-process pipeline -- the kind
of end-to-end integration round that Databricks / LinkedIn / Confluent /
Datadog run, followed by live extensions.

The problem (as an interviewer would state it)
----------------------------------------------
  "Design a real-time analytics pipeline. A producer publishes click/view
   events into an in-process message queue (topics, partitions, per-key
   ordering, consumer offsets). A consumer drains the queue, aggregates
   counts per key, and stores the running totals in a distributed cache
   with TTL and consistent-hashing routing. Periodically we flush
   aggregates to a flaky downstream 'warehouse' guarded by a circuit
   breaker so a broken sink can't take the pipeline down. A feature flag
   gates whether we also compute a new per-country dimension via a
   deterministic percentage rollout. Make it extensible -- I'll ask you to
   add things."

REQUIREMENTS
------------
Functional:
  - Message queue: topics -> fixed partition count; produce(key,value)
    hashes the key to a partition so all events for one key land in the
    same partition (per-key ordering). Consumers track a committed offset
    per partition and only advance past processed records.
  - Distributed cache: N cache nodes on a hash ring (consistent hashing
    with virtual nodes). get/set/incr route a key to its owning node; one
    replica. Each entry carries a TTL checked against an injectable clock,
    so expiry is deterministic (no wall-clock sleeps).
  - Circuit breaker: guards the warehouse sink. States CLOSED / OPEN /
    HALF_OPEN. It opens after a failure threshold, rejects fast while OPEN,
    transitions to HALF_OPEN after a cool-down measured on an injected
    clock, then closes on a success (or re-opens on a failure).
  - Feature flag: a deterministic percentage rollout buckets a unit id via
    a stable hash; when enabled it gates computation of a new aggregation
    dimension (counts per country).

Non-functional:
  - In-memory, stdlib only, deterministic, no input(), single-threaded.
  - All time comes from an injected clock; failures are injected -- the
    whole run is reproducible and every outcome is asserted.

PATTERNS USED (one seam per real distributed-systems axis)
----------------------------------------------------------
  Message queue      -> decouples producer from consumer; partitions give
                        per-key ordering + parallel-consumer offsets  (D69).
  Consistent hashing -> spreads aggregate keys across cache nodes with
                        minimal reshuffle when a node joins/leaves    (D68).
  TTL cache          -> bounds memory + models staleness against a clock (D68).
  Circuit breaker    -> isolates a flaky downstream sink (resilience;
                        the Netflix Hystrix idea) so it fails fast.
  Feature flag       -> deterministic rollout bucketing gates a new code
                        path without a deploy                          (D74).

LIVE EXTENSIONS THIS DESIGN ABSORBS WITHOUT REWRITING EXISTING CLASSES
----------------------------------------------------------------------
  - Add a cache node          -> ring.add_node(); only ~1/N keys remap.
  - Add a second replica      -> return the next R distinct nodes on the ring.
  - New topic / more partitions -> queue.create_topic(name, partitions).
  - New consumer group         -> independent committed offsets per group.
  - New rollout dimension      -> another feature flag + aggregation key.
  - Swap breaker policy        -> tune threshold / cool_down, same wrapper.

Usage:
    python3 capstone_realtime_analytics_pipeline.py

Dependencies: Python stdlib only.
=============================================================================
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum, auto


# ===========================================================================
# CLOCK  (injectable; every time-dependent component reads from it)
# ===========================================================================

class Clock:
    """A manual clock. Tests/main advance it explicitly so TTL expiry and
    circuit-breaker cool-downs are deterministic -- never a wall-clock sleep."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def _stable_hash(key: str) -> int:
    """Deterministic hash across runs/interpreters (Python's builtin hash is
    salted per-process). md5 is fine here -- we only need a stable spread."""
    digest = hashlib.md5(key.encode("utf-8")).hexdigest()
    return int(digest, 16)


# ===========================================================================
# MESSAGE QUEUE  (topics + partitions + per-key ordering + consumer offsets)
# ===========================================================================

@dataclass
class Record:
    key: str
    value: dict
    offset: int


class Topic:
    """A topic is a fixed list of partitions. A record's key is hashed to a
    partition so every event for the same key preserves append order."""

    def __init__(self, name: str, partitions: int) -> None:
        self.name = name
        self.partition_count = partitions
        self._partitions: list[list[Record]] = [[] for _ in range(partitions)]

    def partition_for(self, key: str) -> int:
        return _stable_hash(key) % self.partition_count

    def append(self, key: str, value: dict) -> int:
        p = self.partition_for(key)
        offset = len(self._partitions[p])
        self._partitions[p].append(Record(key, value, offset))
        return p

    def records(self, partition: int, from_offset: int) -> list[Record]:
        return self._partitions[partition][from_offset:]

    def high_water_mark(self, partition: int) -> int:
        return len(self._partitions[partition])


class MessageQueue:
    """In-process broker. create_topic / produce, plus per-(group,topic,
    partition) committed offsets so multiple consumer groups read the same
    log independently."""

    def __init__(self) -> None:
        self._topics: dict[str, Topic] = {}
        # committed[(group, topic)][partition] = next offset to read
        self._committed: dict[tuple[str, str], dict[int, int]] = defaultdict(dict)

    def create_topic(self, name: str, partitions: int) -> None:
        if name in self._topics:
            raise ValueError(f"topic exists: {name}")
        self._topics[name] = Topic(name, partitions)

    def produce(self, topic: str, key: str, value: dict) -> int:
        return self._topics[topic].append(key, value)

    def committed_offset(self, group: str, topic: str, partition: int) -> int:
        return self._committed[(group, topic)].get(partition, 0)

    def poll(self, group: str, topic: str) -> list[Record]:
        """Return all uncommitted records across every partition, in
        (partition, offset) order -- a batch drain for one consumer group."""
        t = self._topics[topic]
        batch: list[Record] = []
        for p in range(t.partition_count):
            start = self.committed_offset(group, topic, p)
            batch.extend(t.records(p, start))
        return batch

    def commit(self, group: str, topic: str) -> None:
        """Advance each partition's committed offset to its high-water mark
        (records returned by the last poll are now processed)."""
        t = self._topics[topic]
        for p in range(t.partition_count):
            self._committed[(group, topic)][p] = t.high_water_mark(p)


# ===========================================================================
# DISTRIBUTED CACHE  (consistent hashing + TTL, one replica)
# ===========================================================================

@dataclass
class _Entry:
    value: int
    expires_at: float


class CacheNode:
    """One cache shard: a TTL key-value store over an injected clock."""

    def __init__(self, node_id: str, clock: Clock) -> None:
        self.node_id = node_id
        self._clock = clock
        self._store: dict[str, _Entry] = {}

    def _live(self, key: str) -> _Entry | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        if entry.expires_at <= self._clock.now():
            del self._store[key]           # lazy expiry on access
            return None
        return entry

    def get(self, key: str) -> int | None:
        entry = self._live(key)
        return entry.value if entry else None

    def set(self, key: str, value: int, ttl: float) -> None:
        self._store[key] = _Entry(value, self._clock.now() + ttl)

    def incr(self, key: str, delta: int, ttl: float) -> int:
        entry = self._live(key)
        base = entry.value if entry else 0
        new = base + delta
        self._store[key] = _Entry(new, self._clock.now() + ttl)
        return new

    def key_count(self) -> int:
        return len(self._store)


class ConsistentHashRing:
    """Maps keys to cache nodes with virtual nodes for even spread. Adding or
    removing a node remaps only ~1/N of keys, not the whole space."""

    def __init__(self, clock: Clock, vnodes: int = 64) -> None:
        self._clock = clock
        self._vnodes = vnodes
        self._nodes: dict[str, CacheNode] = {}
        self._ring: dict[int, str] = {}          # hash point -> node_id
        self._sorted_points: list[int] = []

    def add_node(self, node_id: str) -> CacheNode:
        node = CacheNode(node_id, self._clock)
        self._nodes[node_id] = node
        for v in range(self._vnodes):
            point = _stable_hash(f"{node_id}#{v}")
            self._ring[point] = node_id
        self._sorted_points = sorted(self._ring)
        return node

    def remove_node(self, node_id: str) -> None:
        for v in range(self._vnodes):
            self._ring.pop(_stable_hash(f"{node_id}#{v}"), None)
        self._nodes.pop(node_id, None)
        self._sorted_points = sorted(self._ring)

    def node_for(self, key: str) -> CacheNode:
        """First node clockwise from the key's hash point."""
        if not self._sorted_points:
            raise RuntimeError("empty ring")
        h = _stable_hash(key)
        for point in self._sorted_points:
            if h <= point:
                return self._nodes[self._ring[point]]
        return self._nodes[self._ring[self._sorted_points[0]]]  # wrap around

    def node_id_for(self, key: str) -> str:
        return self.node_for(key).node_id


class DistributedCache:
    """Facade over the ring: routes get/set/incr to the owning node so
    callers never touch the topology (one replica)."""

    def __init__(self, ring: ConsistentHashRing, ttl: float) -> None:
        self._ring = ring
        self._ttl = ttl

    def incr(self, key: str, delta: int) -> int:
        return self._ring.node_for(key).incr(key, delta, self._ttl)

    def get(self, key: str) -> int | None:
        return self._ring.node_for(key).get(key)

    def route(self, key: str) -> str:
        return self._ring.node_id_for(key)


# ===========================================================================
# CIRCUIT BREAKER  (CLOSED / OPEN / HALF_OPEN against an injected clock)
# ===========================================================================

class BreakerState(Enum):
    CLOSED = auto()
    OPEN = auto()
    HALF_OPEN = auto()


class CircuitOpenError(Exception):
    """Raised when a call is rejected fast because the breaker is OPEN."""


class CircuitBreaker:
    """Trips OPEN after `threshold` consecutive failures. While OPEN it
    rejects immediately until `cool_down` seconds pass (per injected clock),
    then allows ONE trial call in HALF_OPEN: success -> CLOSED, failure ->
    OPEN again with a fresh cool-down."""

    def __init__(self, clock: Clock, threshold: int, cool_down: float) -> None:
        self._clock = clock
        self._threshold = threshold
        self._cool_down = cool_down
        self.state = BreakerState.CLOSED
        self._failures = 0
        self._opened_at = 0.0

    def _maybe_half_open(self) -> None:
        if (self.state is BreakerState.OPEN and
                self._clock.now() - self._opened_at >= self._cool_down):
            self.state = BreakerState.HALF_OPEN

    def call(self, fn, *args, **kwargs):
        self._maybe_half_open()
        if self.state is BreakerState.OPEN:
            raise CircuitOpenError("circuit is OPEN -- rejecting fast")
        try:
            result = fn(*args, **kwargs)
        except Exception:
            self._on_failure()
            raise
        self._on_success()
        return result

    def _on_success(self) -> None:
        self._failures = 0
        self.state = BreakerState.CLOSED

    def _on_failure(self) -> None:
        self._failures += 1
        # A failed trial in HALF_OPEN, or crossing the threshold, opens it.
        if (self.state is BreakerState.HALF_OPEN or
                self._failures >= self._threshold):
            self.state = BreakerState.OPEN
            self._opened_at = self._clock.now()


# ===========================================================================
# WAREHOUSE SINK  (flaky downstream the breaker guards)
# ===========================================================================

class WarehouseSink:
    """A downstream that fails on demand (injected failure schedule) so the
    circuit breaker's transitions are fully deterministic."""

    def __init__(self) -> None:
        self._fail = False
        self.flushed: list[tuple[str, int]] = []

    def set_failing(self, failing: bool) -> None:
        self._fail = failing

    def flush(self, key: str, count: int) -> None:
        if self._fail:
            raise ConnectionError(f"warehouse down; cannot flush {key}")
        self.flushed.append((key, count))


# ===========================================================================
# FEATURE FLAG  (deterministic percentage rollout bucketing)
# ===========================================================================

class FeatureFlag:
    """A percentage rollout. A unit id (e.g. a shard/tenant key) hashes to a
    stable bucket 0..99; enabled when bucket < rollout_percent. Toggling the
    percentage flips whole buckets deterministically -- same input, same
    answer, every run."""

    def __init__(self, name: str, rollout_percent: int = 0) -> None:
        self.name = name
        self._rollout_percent = rollout_percent

    def set_rollout(self, percent: int) -> None:
        self._rollout_percent = percent

    def is_enabled(self, unit_id: str) -> bool:
        bucket = _stable_hash(f"{self.name}:{unit_id}") % 100
        return bucket < self._rollout_percent


# ===========================================================================
# AGGREGATOR  (the consumer: queue -> counts -> cache, flag-gated dimension)
# ===========================================================================

# A view/click event carries an entity key (what was viewed) and a country.
EVENT_TTL = 300.0                                    # cache TTL for aggregates
_AGG_TOPIC = "events"
_GROUP = "aggregators"


class Aggregator:
    """Drains the queue for its consumer group, increments per-key counts in
    the distributed cache, and -- when the per-country feature flag is on for
    a key -- also maintains a per-(key,country) dimension."""

    def __init__(self, queue: MessageQueue, cache: DistributedCache,
                 country_flag: FeatureFlag) -> None:
        self._queue = queue
        self._cache = cache
        self._country_flag = country_flag

    @staticmethod
    def count_key(entity: str) -> str:
        return f"count:{entity}"

    @staticmethod
    def country_key(entity: str, country: str) -> str:
        return f"count:{entity}:{country}"

    def run_once(self) -> int:
        """Poll a batch, aggregate it, commit offsets. Returns #records."""
        batch = self._queue.poll(_GROUP, _AGG_TOPIC)
        for rec in batch:
            entity = rec.value["entity"]
            self._cache.incr(self.count_key(entity), 1)
            # Flag-gated new dimension: bucket by the entity key so a given
            # entity is consistently in or out of the rollout.
            if self._country_flag.is_enabled(entity):
                country = rec.value["country"]
                self._cache.incr(self.country_key(entity, country), 1)
        self._queue.commit(_GROUP, _AGG_TOPIC)
        return len(batch)


# ===========================================================================
# DEMO DRIVER
# ===========================================================================

@dataclass
class World:
    clock: Clock
    queue: MessageQueue
    ring: ConsistentHashRing
    cache: DistributedCache
    country_flag: FeatureFlag
    aggregator: Aggregator
    sink: WarehouseSink = field(default_factory=WarehouseSink)


def _build_world() -> World:
    clock = Clock(now=1000.0)

    queue = MessageQueue()
    queue.create_topic(_AGG_TOPIC, partitions=4)

    ring = ConsistentHashRing(clock, vnodes=64)
    for node_id in ("cache-a", "cache-b", "cache-c"):
        ring.add_node(node_id)
    cache = DistributedCache(ring, ttl=EVENT_TTL)

    country_flag = FeatureFlag("per_country_dimension", rollout_percent=0)
    aggregator = Aggregator(queue, cache, country_flag)

    return World(clock, queue, ring, cache, country_flag, aggregator)


# The batch of raw events we replay. entity = what was viewed/clicked.
_EVENTS = [
    ("video:funny_cats", "US"),
    ("video:funny_cats", "US"),
    ("video:funny_cats", "IN"),
    ("post:hello_world", "IN"),
    ("post:hello_world", "DE"),
    ("video:funny_cats", "US"),
    ("post:hello_world", "IN"),
    ("video:cooking_101", "FR"),
]


def _publish_events(world: World) -> dict[str, int]:
    """Producer side. Returns the expected per-entity totals for asserting."""
    expected: dict[str, int] = defaultdict(int)
    for entity, country in _EVENTS:
        world.queue.produce(_AGG_TOPIC, key=entity,
                            value={"entity": entity, "country": country})
        expected[entity] += 1
    return dict(expected)


def main() -> None:
    print("=" * 70)
    print("  PHASE 9 CAPSTONE: REAL-TIME ANALYTICS PIPELINE")
    print("=" * 70)

    world = _build_world()

    # -----------------------------------------------------------------------
    # SCENARIO 1: publish -> consume -> aggregate -> assert counts + routing.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 1] Produce -> consume -> aggregate into the cache")
    print("-" * 70)
    expected = _publish_events(world)
    print(f"  published       : {len(_EVENTS)} events, "
          f"{len(expected)} distinct entities")

    # Per-key ordering guarantee: all events for one entity share a partition.
    topic = world.queue._topics[_AGG_TOPIC]
    for entity in expected:
        parts = {topic.partition_for(entity)}
        assert len(parts) == 1                       # a key -> exactly one partition
    print(f"  partitioning    : each entity pinned to a single partition (ordering)")

    processed = world.aggregator.run_once()
    assert processed == len(_EVENTS)
    print(f"  consumed        : {processed} records, offsets committed")

    for entity, count in expected.items():
        got = world.cache.get(Aggregator.count_key(entity))
        node = world.cache.route(Aggregator.count_key(entity))
        print(f"    {entity:<22} count={got}  ->  node {node}")
        assert got == count, f"{entity}: expected {count}, got {got}"

    # Re-polling after commit yields nothing (offsets advanced, no double count).
    assert world.aggregator.run_once() == 0
    assert world.cache.get(Aggregator.count_key("video:funny_cats")) == 4
    print("  idempotent drain: re-poll consumed 0 (committed offsets held)")

    # Consistent hashing actually spreads a population of keys across all
    # nodes (3 real aggregate keys are too few to guarantee spread, so probe
    # with a larger population to show the ring balances load).
    spread = {world.cache.route(f"count:probe:{i}") for i in range(300)}
    assert spread == {"cache-a", "cache-b", "cache-c"}
    print(f"  cache routing   : 300 probe keys spread over all "
          f"{len(spread)} nodes")

    # -----------------------------------------------------------------------
    # SCENARIO 1b: TTL expiry against the injected clock.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 1b] TTL expiry on the injected clock")
    print("-" * 70)
    key = Aggregator.count_key("post:hello_world")
    assert world.cache.get(key) == 3
    world.clock.advance(EVENT_TTL + 1)               # push past the TTL window
    assert world.cache.get(key) is None              # entry expired, lazily
    print(f"  advanced clock +{EVENT_TTL + 1:.0f}s -> aggregate expired (None)")

    # -----------------------------------------------------------------------
    # SCENARIO 2: circuit breaker guards a flaky warehouse sink.
    #             CLOSED -> OPEN -> HALF_OPEN -> CLOSED.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 2] Circuit breaker around the warehouse sink")
    print("-" * 70)
    breaker = CircuitBreaker(world.clock, threshold=3, cool_down=30.0)
    sink = world.sink
    assert breaker.state is BreakerState.CLOSED
    print(f"  initial state   : {breaker.state.name}")

    # Sink starts failing -> drive failures up to the threshold to OPEN it.
    sink.set_failing(True)
    failures = 0
    for _ in range(3):
        try:
            breaker.call(sink.flush, "video:funny_cats", 4)
        except ConnectionError:
            failures += 1
    assert failures == 3
    assert breaker.state is BreakerState.OPEN
    print(f"  after {failures} fails  : {breaker.state.name} (threshold=3)")

    # While OPEN it rejects fast without even touching the sink.
    rejected_fast = False
    try:
        breaker.call(sink.flush, "video:funny_cats", 4)
    except CircuitOpenError:
        rejected_fast = True
    assert rejected_fast
    print("  during cool-down: call rejected fast (CircuitOpenError)")

    # Cool-down elapses -> next call is allowed as a HALF_OPEN trial. The sink
    # has recovered, so the trial succeeds and the breaker CLOSES.
    world.clock.advance(31.0)                         # > cool_down of 30s
    sink.set_failing(False)
    result_ok = breaker.call(sink.flush, "video:funny_cats", 4)
    assert result_ok is None                          # flush returns None on success
    assert breaker.state is BreakerState.CLOSED
    assert ("video:funny_cats", 4) in sink.flushed
    print(f"  after +31s trial: HALF_OPEN succeeded -> {breaker.state.name}, flushed")

    # Prove the HALF_OPEN -> OPEN path too: fail the trial, reopen.
    breaker2 = CircuitBreaker(world.clock, threshold=1, cool_down=10.0)
    sink.set_failing(True)
    try:
        breaker2.call(sink.flush, "x", 1)             # threshold=1 -> OPEN
    except ConnectionError:
        pass
    assert breaker2.state is BreakerState.OPEN
    world.clock.advance(11.0)                          # allow a HALF_OPEN trial
    failed_trial = False
    try:
        breaker2.call(sink.flush, "x", 1)             # trial fails -> back to OPEN
    except ConnectionError:
        failed_trial = True
    assert failed_trial
    assert breaker2.state is BreakerState.OPEN
    print("  half-open fail  : trial failure re-OPENed the breaker")

    # -----------------------------------------------------------------------
    # SCENARIO 3: feature flag gates a new per-country aggregation dimension.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 3] Feature flag gates a new per-country dimension")
    print("-" * 70)

    # Fresh world so counts are clean for this scenario.
    world2 = _build_world()
    _publish_events(world2)

    # Flag OFF (0% rollout): no entity buckets in, so NO country keys exist.
    assert not any(world2.country_flag.is_enabled(e) for e, _ in _EVENTS)
    world2.aggregator.run_once()
    assert world2.cache.get(Aggregator.country_key("video:funny_cats", "US")) is None
    print("  flag @0%        : per-country dimension NOT computed (all None)")

    # Toggle the flag to 100% and replay -> every entity now buckets in and the
    # new dimension appears with correct per-country splits.
    world3 = _build_world()
    world3.country_flag.set_rollout(100)
    _publish_events(world3)
    assert all(world3.country_flag.is_enabled(e) for e, _ in _EVENTS)
    world3.aggregator.run_once()

    # funny_cats: US x3, IN x1  ->  assert both dimensions materialized.
    us = world3.cache.get(Aggregator.country_key("video:funny_cats", "US"))
    inn = world3.cache.get(Aggregator.country_key("video:funny_cats", "IN"))
    total = world3.cache.get(Aggregator.count_key("video:funny_cats"))
    print(f"  flag @100%      : video:funny_cats total={total}, US={us}, IN={inn}")
    assert total == 4 and us == 3 and inn == 1
    # hello_world: IN x2, DE x1
    assert world3.cache.get(Aggregator.country_key("post:hello_world", "IN")) == 2
    assert world3.cache.get(Aggregator.country_key("post:hello_world", "DE")) == 1
    print("  new dimension appeared only after the flag was rolled out")

    # Determinism: a partial rollout buckets the SAME entities every run.
    flag_a = FeatureFlag("per_country_dimension", rollout_percent=50)
    flag_b = FeatureFlag("per_country_dimension", rollout_percent=50)
    entities = sorted({e for e, _ in _EVENTS})
    assert [flag_a.is_enabled(e) for e in entities] == \
           [flag_b.is_enabled(e) for e in entities]
    print("  determinism     : 50% rollout buckets identical entities each run")

    # -----------------------------------------------------------------------
    # SCENARIO 4: consistent hashing -- add a node, only a few keys remap.
    # -----------------------------------------------------------------------
    print("\n[SCENARIO 4] Add a cache node -> minimal key remap")
    print("-" * 70)
    ring = world.ring
    probe_keys = [Aggregator.count_key(f"entity:{i}") for i in range(200)]
    before = {k: ring.node_id_for(k) for k in probe_keys}
    ring.add_node("cache-d")                          # 3 nodes -> 4 nodes
    after = {k: ring.node_id_for(k) for k in probe_keys}
    remapped = sum(1 for k in probe_keys if before[k] != after[k])
    frac = remapped / len(probe_keys)
    print(f"  added cache-d   : {remapped}/{len(probe_keys)} keys remapped "
          f"({frac:.0%})")
    # Adding a 4th node should move well under half the keys (ideal ~1/4).
    assert 0 < remapped < len(probe_keys) // 2

    print("\n" + "=" * 70)
    print("  All capstone scenarios passed. The pipeline composes: message")
    print("  queue (partitions + offsets) + consistent-hashing TTL cache +")
    print("  circuit breaker (CLOSED/OPEN/HALF_OPEN) + a deterministic")
    print("  feature-flag rollout, end to end.")
    print("=" * 70)


if __name__ == "__main__":
    main()
