"""
=============================================================================
CAPSTONE — Streaming Pipeline (one event-time job, end to end)
=============================================================================

Probed at: Uber, Netflix, Databricks, Stripe, Confluent, DoorDash.

This capstone fuses Phase 2's three engines — Flink (day 05), Spark (day 06),
and Kafka Streams / ksqlDB (day 07) — into ONE stateful event-time pipeline
and proves the four ideas that separate a senior streaming answer from a
junior one: event-time windowing with watermarks and late data, exactly-once
via checkpoint/restore, stream-table join + changelog-backed state, and the
shuffle boundary that defines Spark stages.

IMPORTANT — this is an IN-PROCESS SIMULATION. There is no JobManager, no
RocksDB, no cluster, no network shuffle. Windows, watermarks, checkpoints, and
changelogs are plain Python objects advanced by explicit inputs — no wall
clock, no sleeps, so every result is deterministic. A real engine adds
distributed state backends, barrier alignment across a network, parallel
subtasks, and durable checkpoints to object storage. We model the MECHANISM,
not the engine — never claim this *is* Flink/Spark/Kafka Streams.

-----------------------------------------------------------------------------
WHAT THE PIPELINE PROVES
-----------------------------------------------------------------------------
  Event time    : records carry an event timestamp; a bounded-out-of-order
                  watermark = max_event_time - allowed_lateness. A keyed
                  TUMBLING window fires when the watermark passes its end.
  Late data     : an event whose time is below the watermark is LATE; policy
                  DROP discards it, SIDE_OUTPUT diverts it (both shown).
  Exactly-once  : checkpoint the operator state + input offset; on a crash,
                  restore and replay from the checkpointed offset — the result
                  matches the no-crash run (no double counting).
  Stream-table  : a KStream of clicks enriched by a KTable of users (join);
                  a KTable aggregation whose state store is rebuilt purely by
                  replaying its CHANGELOG.
  Shuffle       : narrow ops (map/filter) fuse into one stage; a wide op
                  (reduceByKey) forces a shuffle and a second stage.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


# --- Event-time windowing with watermarks (Flink, day 05) -------------------

@dataclass(frozen=True)
class Event:
    key: str
    value: int
    event_time: int  # logical ms since epoch — NOT wall clock


def window_start(event_time: int, size: int) -> int:
    """The tumbling window an event belongs to, by EVENT time."""
    return event_time - (event_time % size)


class LatePolicy(Enum):
    DROP = "drop"
    SIDE_OUTPUT = "side_output"


class KeyedTumblingWindows:
    """Per-key tumbling windows keyed by event time. A watermark of
    W = max_event_time_seen - allowed_lateness declares "no event older than W
    will arrive". A window whose end <= W is complete and fires. An event with
    event_time < W is LATE and handled per the configured policy."""

    def __init__(self, size: int, allowed_lateness: int, policy: LatePolicy) -> None:
        self.size = size
        self.allowed_lateness = allowed_lateness
        self.policy = policy
        self.watermark = -1
        self._max_seen = -(10 ** 12)
        # (key, window_start) -> summed value
        self._buffers: dict[tuple[str, int], int] = {}
        self.fired: dict[tuple[str, int], int] = {}
        self.side_output: list[Event] = []

    def process(self, ev: Event) -> None:
        # Late check FIRST: if this event predates the watermark, it's late.
        if ev.event_time < self.watermark:
            if self.policy is LatePolicy.SIDE_OUTPUT:
                self.side_output.append(ev)
            # DROP: silently discard
            return
        ws = window_start(ev.event_time, self.size)
        self._buffers[(ev.key, ws)] = self._buffers.get((ev.key, ws), 0) + ev.value
        self._max_seen = max(self._max_seen, ev.event_time)
        self._advance_watermark()

    def _advance_watermark(self) -> None:
        self.watermark = self._max_seen - self.allowed_lateness
        # Fire every buffered window whose end has been passed by the watermark.
        for (key, ws) in sorted(self._buffers):
            if ws + self.size <= self.watermark and (key, ws) not in self.fired:
                self.fired[(key, ws)] = self._buffers[(key, ws)]


# --- Exactly-once via checkpoint/restore (Flink, day 05) --------------------

@dataclass
class Checkpoint:
    offset: int
    state: dict[str, int]


class CheckpointedCounter:
    """Sums values per key from an input log. A checkpoint snapshots BOTH the
    accumulated state and the input offset consumed so far. On restore we
    replay from the checkpointed offset — records already folded into the
    checkpoint are not re-applied, so the result is exactly-once."""

    def __init__(self) -> None:
        self.state: dict[str, int] = {}
        self.offset = 0

    def consume(self, log: list[Event], upto: int) -> None:
        while self.offset < upto:
            ev = log[self.offset]
            self.state[ev.key] = self.state.get(ev.key, 0) + ev.value
            self.offset += 1

    def checkpoint(self) -> Checkpoint:
        return Checkpoint(self.offset, dict(self.state))

    def restore(self, ckpt: Checkpoint) -> None:
        self.offset = ckpt.offset
        self.state = dict(ckpt.state)


# --- Stream-table join + changelog state (Kafka Streams, day 07) ------------

class KTable:
    """A changelog interpreted as the latest value per key. Every put appends
    to a CHANGELOG; the materialized state can be dropped and rebuilt purely by
    replaying that changelog — which is how Kafka Streams restores state stores
    after a rebalance/crash."""

    def __init__(self) -> None:
        self.state: dict[str, int] = {}
        self.changelog: list[tuple[str, int]] = []

    def put(self, key: str, value: int) -> None:
        self.state[key] = value
        self.changelog.append((key, value))

    def get(self, key: str) -> int | None:
        return self.state.get(key)

    @classmethod
    def from_changelog(cls, changelog: list[tuple[str, int]]) -> "KTable":
        t = cls()
        for key, value in changelog:
            t.state[key] = value  # replay: last write per key wins
        t.changelog = list(changelog)
        return t


def stream_table_join(clicks: list[Event], users: KTable) -> list[tuple[str, int]]:
    """KStream (clicks) enriched by KTable (users) — a lookup join. Each click
    is enriched with the user's current tier from the table."""
    out = []
    for c in clicks:
        tier = users.get(c.key)
        if tier is not None:  # inner join: unmatched clicks are dropped
            out.append((c.key, c.value * tier))
    return out


def ktable_aggregate(events: list[Event]) -> KTable:
    """Aggregate a stream into a KTable (running sum per key), emitting every
    update to the changelog."""
    t = KTable()
    running: dict[str, int] = {}
    for ev in events:
        running[ev.key] = running.get(ev.key, 0) + ev.value
        t.put(ev.key, running[ev.key])
    return t


# --- Shuffle boundary defines stages (Spark, day 06) ------------------------

@dataclass
class Transform:
    name: str
    wide: bool  # a wide dependency forces a shuffle -> new stage


def count_stages(plan: list[Transform]) -> int:
    """Spark splits the DAG into stages at every shuffle boundary. Narrow ops
    (map/filter/flatMap) pipeline within a stage; a wide op (reduceByKey,
    groupBy, join) starts a new stage. Stages = 1 + number of shuffles."""
    shuffles = sum(1 for t in plan if t.wide)
    return 1 + shuffles


def word_count_plan() -> list[Transform]:
    return [
        Transform("flatMap(split)", wide=False),
        Transform("map(w -> (w,1))", wide=False),
        Transform("reduceByKey(+)", wide=True),   # the shuffle
    ]


def filter_only_plan() -> list[Transform]:
    return [
        Transform("map(parse)", wide=False),
        Transform("filter(valid)", wide=False),
    ]


# --- Demos ------------------------------------------------------------------

def demo_windowing_and_watermark() -> None:
    print("Demo 1: keyed tumbling windows fire when the watermark passes them")
    w = KeyedTumblingWindows(size=10, allowed_lateness=2, policy=LatePolicy.DROP)
    # Window [0,10) for key 'a': events at t=1,3,9 sum to 6.
    for t in (1, 3, 9):
        w.process(Event("a", 2, t))
    assert w.fired == {}, "window not complete yet (watermark hasn't passed 10)"
    # An event at t=15 pushes max_seen=15 -> watermark=13 >= window end 10 -> fire.
    w.process(Event("a", 5, 15))
    assert w.fired == {("a", 0): 6}, w.fired
    print(f"  window [0,10) for 'a' fired with sum=6 once watermark reached "
          f"{w.watermark}")


def demo_late_event_policies() -> None:
    print("Demo 2: a late event is DROPPED or SIDE-OUTPUT depending on policy")
    for policy in (LatePolicy.DROP, LatePolicy.SIDE_OUTPUT):
        w = KeyedTumblingWindows(size=10, allowed_lateness=2, policy=policy)
        for t in (1, 9, 15):  # drives watermark to 13
            w.process(Event("a", 1, t))
        assert w.watermark == 13
        late = Event("a", 99, 5)  # event_time 5 < watermark 13 -> late
        w.process(late)
        # Late event never contaminates the already-fired window [0,10)=2.
        assert w.fired[("a", 0)] == 2, w.fired
        if policy is LatePolicy.DROP:
            assert w.side_output == [], "DROP discards the late event"
            print("  DROP: late event discarded; window result unchanged (2)")
        else:
            assert w.side_output == [late], w.side_output
            print("  SIDE_OUTPUT: late event diverted to side channel; window unchanged (2)")


def demo_exactly_once_checkpoint_restore() -> None:
    print("Demo 3: checkpoint + restore -> exactly-once despite a mid-stream crash")
    log = [Event("x", 1, t) for t in range(6)]  # 6 events, each +1 -> total 6

    # Reference: no-crash run.
    clean = CheckpointedCounter()
    clean.consume(log, upto=6)
    assert clean.state == {"x": 6}

    # Crash run: consume 3, checkpoint, consume 2 more, then CRASH (state lost).
    c = CheckpointedCounter()
    c.consume(log, upto=3)
    ckpt = c.checkpoint()          # offset=3, state={x:3}
    c.consume(log, upto=5)         # in-flight work, not yet checkpointed
    assert c.state == {"x": 5}
    # ...crash... restore from the last durable checkpoint and replay.
    c.restore(ckpt)
    assert c.offset == 3 and c.state == {"x": 3}, "restored to checkpoint"
    c.consume(log, upto=6)         # replay from offset 3, not 0
    assert c.state == clean.state == {"x": 6}, c.state
    print(f"  crashed after offset 3, restored, replayed from 3 -> {c.state} "
          f"(no double counting)")


def demo_stream_table_join_and_changelog() -> None:
    print("Demo 4: KStream-KTable join, and a state store rebuilt from changelog")
    users = KTable()
    users.put("alice", 3)   # tier 3
    users.put("bob", 1)     # tier 1
    users.put("alice", 5)   # alice upgraded -> latest wins
    clicks = [Event("alice", 10, 0), Event("bob", 10, 0), Event("carol", 10, 0)]
    enriched = stream_table_join(clicks, users)
    # alice: 10*5=50, bob: 10*1=10, carol: no table entry -> dropped (inner join)
    assert enriched == [("alice", 50), ("bob", 10)], enriched
    print(f"  join enriched clicks by latest tier: {enriched} (carol unmatched, dropped)")

    # Rebuild the KTable's state store purely from its changelog.
    rebuilt = KTable.from_changelog(users.changelog)
    assert rebuilt.state == users.state == {"alice": 5, "bob": 1}, rebuilt.state
    print(f"  state store rebuilt from changelog: {rebuilt.state}")

    # KTable aggregation emits every update to the changelog.
    agg = ktable_aggregate([Event("a", 1, 0), Event("a", 2, 1), Event("b", 5, 2)])
    assert agg.state == {"a": 3, "b": 5}
    assert agg.changelog == [("a", 1), ("a", 3), ("b", 5)], agg.changelog
    print(f"  aggregation changelog (every running-sum update): {agg.changelog}")


def demo_shuffle_changes_stage_count() -> None:
    print("Demo 5: a shuffle boundary (wide dependency) adds a Spark stage")
    wc = count_stages(word_count_plan())
    fo = count_stages(filter_only_plan())
    assert wc == 2, "flatMap->map | shuffle | reduceByKey = 2 stages"
    assert fo == 1, "map->filter fuse into 1 stage (no shuffle)"
    print(f"  word count (has reduceByKey shuffle): {wc} stages")
    print(f"  map+filter only (narrow): {fo} stage")


def main() -> None:
    demo_windowing_and_watermark()
    print()
    demo_late_event_policies()
    print()
    demo_exactly_once_checkpoint_restore()
    print()
    demo_stream_table_join_and_changelog()
    print()
    demo_shuffle_changes_stage_count()
    print("\nCapstone passed: event-time windows + watermark, late-data policies, "
          "exactly-once checkpoint/restore, stream-table join + changelog rebuild, "
          "and shuffle-driven staging all proven.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Event-time windows fire on the WATERMARK (max_event_time - allowed_lateness),
#   not on wall clock or arrival order — that's what makes results reproducible.
# - A late event (event_time < watermark) never mutates an already-fired window;
#   you either DROP it or route it to a side output for reconciliation.
# - Exactly-once = checkpoint operator state AND the input offset together; on
#   restore you replay from that offset, so pre-checkpoint records aren't re-applied.
# - A KTable is its changelog: the state store can be dropped and rebuilt by
#   replaying the changelog (last write per key wins) — the basis of fast recovery.
# - Spark stages are cut at shuffle (wide-dependency) boundaries; narrow ops fuse
#   into one stage, so stages = 1 + number of shuffles.
# =============================================================================
