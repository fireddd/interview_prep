"""
=============================================================================
Day 05 — Apache Flink: Stateful Stream Processing, Event Time & Exactly-Once
=============================================================================

Probed at: Uber, Netflix, Databricks, Stripe, DoorDash, Confluent.

Flink is the reference answer for "stateful, low-latency, event-time stream
processing with exactly-once." This file SIMULATES its core mechanisms IN ONE
PROCESS — there is no real JobManager, no RocksDB, no network shuffle. The
watermark logic, keyed windowing, late-event handling, and checkpoint/restore
are modeled with plain objects so the behavior is deterministic and testable.
Python cannot run the real engine; it can run the *mechanism* so you can reason
about it in an interview.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
Flink runs a DATAFLOW GRAPH of operators. Records flow one-at-a-time (true
streaming, not micro-batch). The four pillars:

  a) STATEFUL OPERATORS + KEYED STATE. keyBy(k) partitions the stream by key;
     each key's state (a counter, a window buffer, a ValueState) lives on
     exactly one parallel subtask. State is local (RocksDB or heap) for speed.

        stream --keyBy(user)--> [ keyed operator ]
                                  state[user] = accumulator

  b) EVENT TIME + WATERMARKS. Every record carries an EVENT TIME (when it
     happened), not processing time (when it arrived). Because events arrive
     out of order, Flink tracks progress with WATERMARKS: a watermark W(t)
     asserts "no more events with event_time <= t will arrive." A window can
     only fire once a watermark passes its end.

        events (ts): 10  12  11   9  15  ...        (out of order!)
        BoundedOutOfOrderness(b=2) watermark = max_seen_ts - b
        after ts=15 -> watermark = 13 -> any window ending <= 13 may fire

  c) INGESTION TIME — a third time notion, between the two above. The
     timestamp is stamped once, when the record ENTERS the Flink source (not
     when it happened, not when each downstream operator processes it). It
     is more STABLE than processing time: because the timestamp is fixed at
     the source, replaying the job doesn't change a downstream operator's
     windowed result. But it still can't reorder events that were already
     late arriving at the source — an event delayed before Flink ever saw it
     gets stamped with its late arrival time, not its true event time, so
     ingestion time is NOT event-time-correct. Reach for it when you don't
     control the producer's clock (so event time isn't trustworthy) and mild
     reordering/staleness is tolerable — a middle ground, not a substitute
     for event time when correctness over out-of-order data actually matters.

  d) WINDOWING. Group events into finite buckets to aggregate:
        TUMBLING  : fixed, non-overlapping [0,5) [5,10) [10,15)
        SLIDING   : fixed size, step < size -> overlapping windows
        SESSION   : dynamic, closed after a gap of inactivity
     A window fires when watermark >= window_end (+ allowed_lateness).

  e) CHECKPOINTS + EXACTLY-ONCE via BARRIERS. Periodically the JobManager
     injects a CHECKPOINT BARRIER into the source. The barrier flows with the
     records; when an operator has received the barrier on ALL input channels
     (BARRIER ALIGNMENT), it snapshots its state to durable storage. Combined
     with replayable sources (Kafka offsets) and transactional sinks (two-phase
     commit), this gives EXACTLY-ONCE: on failure, restore the last complete
     checkpoint and replay the source from the checkpointed offset. A SAVEPOINT
     is a user-triggered checkpoint used for upgrades/rescaling.

        source --[bar]--> opA --[bar]--> opB --> sink
                 barrier alignment: opB waits for [bar] on every input,
                 then snapshots -> globally consistent cut of all state.

  f) BACKPRESSURE. Operators exchange data over bounded buffers with
     credit-based flow control. If a sink is slow, its input buffers fill, it
     stops granting credits, the upstream operator blocks, and the pressure
     propagates back to the source, which slows down. Backpressure is normal
     flow control — but SUSTAINED backpressure means a bottleneck.

-----------------------------------------------------------------------------
2. WATERMARK PROPAGATION ACROSS PARALLELISM
-----------------------------------------------------------------------------
Section 1's watermark formula (max_seen - out_of_orderness) is for a SINGLE
stream. A real Flink source is parallel: many subtasks each read one or more
Kafka partitions, and the watermark propagates through that fan-in as a MIN,
at every level of the topology:

  - Each Kafka PARTITION gets its OWN watermark:
        wm(partition) = max_event_ts_seen_in_that_partition - out_of_orderness
  - A source SUBTASK usually reads several partitions. It emits the MINIMUM
    of its partitions' watermarks, never the max:
        wm(subtask) = min(wm(p) for p in partitions_owned_by(subtask))
    Without per-partition tracking, one FAST partition would drag the whole
    subtask's watermark ahead and Flink would wrongly declare records on a
    SLOWER partition of that same subtask "too late."
  - A downstream operator with several input channels (one per upstream
    subtask) tracks the watermark PER CHANNEL, and its own watermark is the
    MINIMUM across all channels:
        wm(operator) = min(wm(channel) for channel in operator.input_channels)

So the effective GLOBAL watermark a window sees is a MIN-OF-MINS: the
slowest partition, on the slowest subtask, on the slowest channel, sets the
pace for the entire job. Windows fire only once that minimum passes their end.

Worked example (out_of_orderness=5): subtask 0 reads p0, p1; subtask 1 reads
p2, p3.
  p0 sees max ts 70, p1 sees 85    -> wm(subtask0) = min(70, 85) - 5 = 65
  p2 sees max ts 100, p3 is EMPTY  -> wm(p3) = -inf -> wm(subtask1) = -inf
  global = min(65, -inf) = -inf                        -> NOTHING fires
Once p3 finally sees ts=75:
  wm(subtask1) = min(75, 100) - 5 = 70
  global = min(65, 70) = 65                             -> windows up to 65 fire
See PartitionedWatermarkTracker / demo_watermark_is_min_of_mins below.

-----------------------------------------------------------------------------
3. THE IDLE-SOURCE PROBLEM
-----------------------------------------------------------------------------
The min-of-mins above has a sharp edge: a partition with NO traffic keeps
contributing -infinity (or, once it has seen data, a FROZEN watermark)
forever. The global minimum never advances, so NO WINDOW EVER FIRES anywhere
in the job — not just for that partition's keys, for ALL of it — while
consumer lag sits at zero and the job looks perfectly healthy. This is one of
the most common Flink production incidents: results silently stop, no error,
no restart, no obvious alert.

Three fixes, in order of how often they're reached for:
  (a) withIdleness(Duration) — after a configurable quiet period, mark the
      source/partition IDLE so it is EXCLUDED from the min entirely. The
      correctness cost: if the partition later wakes up with buffered
      records carrying OLD timestamps, those records are now late against a
      watermark that has already moved past them.
  (b) Keep partitions non-idle by design — better key distribution so
      traffic doesn't concentrate and no partition starves, or have
      producers emit periodic heartbeat/keep-alive records with advancing
      timestamps even when there's no real data.
  (c) Match source parallelism to partition count so no subtask is stuck
      owning a partition nobody writes to.

See PartitionedWatermarkTracker.mark_idle / demo_idle_partition_stalls_then_idleness_unblocks below.

-----------------------------------------------------------------------------
4. WHEN TO USE IT
-----------------------------------------------------------------------------
- Low-latency (sub-second) stateful stream processing: fraud detection,
  real-time features/ML, dynamic pricing, live dashboards, CEP/pattern match.
- Correct EVENT-TIME analytics over out-of-order data — windowed aggregations
  where "which 5-minute bucket did this belong to?" must be right.
- Large keyed state (GBs–TBs) with exactly-once guarantees end to end.
- Streaming ETL and stream-to-stream joins that must survive restarts without
  losing or double-counting.

-----------------------------------------------------------------------------
5. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- Pure high-throughput BATCH over bounded data (nightly reports, big joins,
  ML training on historical data). Reach for SPARK — its micro-batch/DAG model
  and mature SQL/optimizer win on throughput and ecosystem (see day_06).
- Simple per-record transforms with NO state and NO windows. A Kafka Streams
  app or even a plain Kafka consumer is far less operational overhead than a
  Flink cluster (see day_07).
- Tiny data / low volume where a cron job + database query is enough. A Flink
  cluster (JobManager, TaskManagers, checkpoint storage, ZK/K8s HA) is heavy.
- Request/response or transactional OLTP — that's a database, not a stream
  processor.
- If you don't need event-time correctness and only want simple SQL over
  streams, ksqlDB/Kafka Streams is lighter (day_07).

-----------------------------------------------------------------------------
6. WHAT TO MONITOR
-----------------------------------------------------------------------------
The 3am pager, roughly in priority order:

- CHECKPOINT DURATION & FAILURES (lastCheckpointDuration, numFailedCheckpoints).
  Rising duration or failing checkpoints means you can't recover cleanly and
  state is growing unbounded. This is usually the first thing that pages you.
- BACKPRESSURE (busyTimeMsPerSecond, backPressuredTimeMsPerSecond, and the web
  UI's backpressure indicator). Sustained backpressure = a bottleneck operator;
  latency and lag climb behind it.
- WATERMARK LAG / SKEW (currentWatermark vs wall clock; skew across subtasks,
  computed as MAX(subtask watermark) - MIN(subtask watermark)). A stalled or
  lagging watermark means windows never fire (results stop) — often one idle
  or stuck source partition holding the whole min-of-mins back (Section 2/3).
  The signature to grep for is "currentWatermark stuck at Long.MIN_VALUE" (or
  simply not advancing) on one subtask while its Kafka lag is ~0 — that
  combination is almost always an idle partition, not a slow one.
- KAFKA CONSUMER LAG (records-lag-max on the source). The end-to-end "are we
  keeping up?" signal.
- STATE SIZE / checkpoint size and RocksDB metrics. Unbounded state growth
  (missing TTL, a huge session window) eventually OOMs or slows checkpoints.
- JOB RESTARTS / numRestarts and full restart loops (a crash-looping job never
  makes progress). Also heap usage & GC pause time on TaskManagers.

-----------------------------------------------------------------------------
7. ENGINE COMPARISON MATRIX  (Flink vs Spark Structured Streaming vs
   Kafka Streams)  — the "which stream processor?" grid
-----------------------------------------------------------------------------
Legend: WM = watermark; chlog = changelog topic; JM/TM = JobManager/TaskManager.

  AXIS          FLINK            SPARK STRUCT.SS  KAFKA STREAMS
  ------------  ---------------  ---------------  --------------
  MODEL         true per-record  micro-batch      per-record lib
  STATE         keyed, RocksDB   HDFS/S3 store    RocksDB+chlog
  LATENCY       ms (sub-sec)     ~100ms-secs      ms (sub-sec)
  WINDOW/WM     rich event-time  event-time WM    event-time WM
  EXACTLY-1     yes (barriers)   yes (WAL+ckpt)   yes (Kafka tx)
  OPS           cluster (JM/TM)  Spark cluster    just a JVM app
  BEST-FIT      real-time state  batch+stream     Kafka-native app

Read it as: FLINK when you need the lowest latency, large keyed state, and
rich event-time correctness (a real cluster is the price). SPARK STRUCTURED
STREAMING when you already run Spark and want one engine for batch + stream
with sub-second-to-seconds latency (micro-batch, not true streaming). KAFKA
STREAMS when the data lives in Kafka and you want a LIBRARY inside your own
service (no cluster to operate) — see Day 07.

-----------------------------------------------------------------------------
8. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Event time vs processing time — why do I care?"
   Processing time is wall-clock at the operator: simple, but results depend on
   arrival timing and are non-reproducible. Event time is when the event
   happened: correct and deterministic under out-of-order/delayed data, at the
   cost of needing watermarks to decide when a window is complete.

Q: "What is a watermark and what happens to late data?"
   A watermark W(t) is Flink's assertion that no event with timestamp <= t will
   arrive. Windows fire when the watermark passes their end. Events arriving
   after that are LATE: by default dropped, but allowedLateness keeps the window
   state around to re-fire on late updates, and a side output can capture the
   rest so nothing is silently lost.

Q: "How does Flink give exactly-once?"
   Checkpoint barriers cut a globally consistent snapshot of all operator state;
   a replayable source (Kafka offsets stored IN the checkpoint) plus a
   transactional/idempotent sink (two-phase commit) mean that on failure you
   restore the last checkpoint and replay — no lost or duplicated effects.
   Note: exactly-once is on STATE; the sink must be transactional for
   end-to-end exactly-once, otherwise it's at-least-once at the sink.

Q: "Checkpoint vs savepoint?"
   Same mechanism. Checkpoints are automatic, owned by Flink, tuned for fast
   recovery, and garbage-collected. Savepoints are user-triggered, portable, and
   kept for planned upgrades, code changes, and rescaling.

Q: "Backpressure — good or bad?"
   It's flow control, so brief backpressure is fine. SUSTAINED backpressure
   means an operator is the bottleneck; you scale it out, optimize it, or fix
   skew. Watch it alongside watermark lag and consumer lag.

Q: "When would you NOT pick Flink?"  (they love this one)
   Bounded batch throughput -> Spark. Stateless/simple transforms -> Kafka
   Streams. Tiny data -> a cron + SQL. Flink's power (event time, large keyed
   state, exactly-once) is overkill and heavy if you don't need it.

Q: "Your windows stopped firing but the job is healthy and consuming. What
   happened?"
   The global watermark is a min-of-mins across every partition/subtask/
   channel; an idle or empty partition contributes -inf (or a frozen value)
   forever, pinning that minimum and stalling EVERY window in the job, not
   just that partition's keys. Consumer lag stays near zero because there's
   nothing to lag behind, so the job looks fine on the dashboards that check
   throughput. Fix with withIdleness() to exclude the quiet partition from
   the min, or eliminate the idleness at the source (better key distribution,
   heartbeat records, or matching parallelism to partition count).

Q: "Why compute a watermark per PARTITION instead of just one per subtask?"
   Because a single subtask commonly reads several partitions that progress
   at different rates. If the subtask tracked only one running max across all
   of them, a fast partition would pull that max ahead, and Flink would
   wrongly mark still-arriving records on a slower partition of that same
   subtask as late. Tracking a watermark per partition and taking the MIN
   across them is what lets the subtask's watermark reflect its slowest
   partition instead of its fastest.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a keyed TUMBLING-window aggregator driven by WATERMARKS with bounded
out-of-orderness, allowed lateness (re-fires on a late event) and a side output
for too-late events; a partitioned-watermark tracker showing propagation as a
min-of-mins and the idle-source stall/unblock; plus a checkpoint/restore that
demonstrates exactly-once under replay, a barrier-alignment model, and a
backpressure model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


# -----------------------------------------------------------------------------
# Importable helper: which tumbling window does an event time belong to?
# -----------------------------------------------------------------------------
def tumbling_window_start(event_time: int, size: int) -> int:
    """Start of the tumbling window [start, start+size) containing event_time.

    Pure and deterministic — the same assignment Flink's TumblingEventTimeWindows
    uses (aligned to the epoch). Unit-testable in isolation.
    """
    if size <= 0:
        raise ValueError("window size must be positive")
    return (event_time // size) * size


@dataclass
class Event:
    key: str
    event_time: int          # when it happened (event time), not arrival time
    value: int


# -----------------------------------------------------------------------------
# Watermark generator: bounded out-of-orderness
# -----------------------------------------------------------------------------
class BoundedOutOfOrdernessWatermark:
    """watermark = max_event_time_seen - bound.

    Real Flink emits (maxTimestamp - outOfOrderness - 1); we drop the -1 for
    readability but keep the identical semantics: an event with time <= watermark
    is considered "complete" and its window may fire.
    """

    def __init__(self, bound: int):
        self.bound = bound
        self._max_ts: Optional[int] = None

    def observe(self, event_time: int) -> None:
        if self._max_ts is None or event_time > self._max_ts:
            self._max_ts = event_time

    def watermark(self) -> Optional[int]:
        if self._max_ts is None:
            return None            # -infinity: nothing seen yet
        return self._max_ts - self.bound


# -----------------------------------------------------------------------------
# Watermark propagation across parallelism: per-partition -> per-subtask (min)
# -> per-operator-channel (min) = a global min-of-mins. Idle partitions can be
# excluded from the min instead of stalling the whole job (see demos below).
# -----------------------------------------------------------------------------
class PartitionedWatermarkTracker:
    """Models how a watermark propagates through a PARALLEL Flink source.

    BoundedOutOfOrdernessWatermark above is the single-stream formula. A real
    source maps many Kafka partitions onto fewer subtasks:
      - each PARTITION tracks its own max event time and its own watermark
        (max_seen_in_partition - out_of_orderness);
      - a SUBTASK emits the MINIMUM of the watermarks of the partitions it
        owns (never the max — that would let a fast partition make records
        on a slower partition of the same subtask look late);
      - a downstream operator's watermark is the MINIMUM across its input
        channels (one per upstream subtask).
    So the effective global watermark is a MIN-OF-MINS. A partition that has
    not produced any event yet contributes NO_EVENTS (-infinity) until its
    first event; mark_idle() lets it be EXCLUDED from the min instead — the
    withIdleness() mechanism (see the idle-source demo).
    """

    NO_EVENTS = float("-inf")

    def __init__(self, out_of_orderness: int, partition_to_subtask: dict[str, int]):
        self.out_of_orderness = out_of_orderness
        self.partition_to_subtask = partition_to_subtask
        self._max_ts: dict[str, int] = {}
        self._idle: set[str] = set()

    def on_event(self, partition: str, ts: int) -> None:
        self._idle.discard(partition)          # traffic resumed -> no longer idle
        self._max_ts[partition] = max(self._max_ts.get(partition, ts), ts)

    def mark_idle(self, partition: str) -> None:
        """withIdleness(): exclude a quiet partition from every min computed
        above it, instead of letting its -inf/frozen watermark stall the job."""
        self._idle.add(partition)

    def partition_watermark(self, partition: str) -> Optional[float]:
        """None means EXCLUDED (idle) — not a value, so it never enters a min."""
        if partition in self._idle:
            return None
        if partition not in self._max_ts:
            return self.NO_EVENTS
        return self._max_ts[partition] - self.out_of_orderness

    def subtask_watermark(self, subtask: int) -> float:
        """A subtask emits the MINIMUM of its (non-excluded) partitions."""
        owned = [p for p, s in self.partition_to_subtask.items() if s == subtask]
        active = [wm for p in owned
                  if (wm := self.partition_watermark(p)) is not None]
        if not active:
            return self.NO_EVENTS
        return min(active)

    def global_watermark(self) -> float:
        """A downstream operator's watermark is the MIN across all channels —
        here, one channel per subtask. Min-of-mins all the way down."""
        subtasks = set(self.partition_to_subtask.values())
        if not subtasks:
            return self.NO_EVENTS
        return min(self.subtask_watermark(s) for s in subtasks)


@dataclass
class WindowResult:
    key: str
    window_start: int
    window_end: int
    value: int
    firing: int                    # 1 = first fire, 2+ = re-fire on late update


# -----------------------------------------------------------------------------
# Keyed tumbling-window aggregator driven by watermarks
# -----------------------------------------------------------------------------
class KeyedTumblingWindowAggregator:
    """Models Flink's keyBy(...).window(Tumbling).aggregate(...) with event time.

    Keyed state = one accumulator per (key, window_start). Windows fire when the
    watermark passes their end. allowed_lateness keeps window state alive after
    firing so a late event re-fires an updated result; once the watermark passes
    (window_end + allowed_lateness) the state is purged and further late events
    are routed to the SIDE OUTPUT (nothing is silently dropped).
    """

    def __init__(self, window_size: int, out_of_orderness: int,
                 allowed_lateness: int = 0,
                 agg: Callable[[int, int], int] = lambda acc, v: acc + v,
                 identity: int = 0):
        self.window_size = window_size
        self.allowed_lateness = allowed_lateness
        self._agg = agg
        self._identity = identity
        self._wm = BoundedOutOfOrdernessWatermark(out_of_orderness)
        # keyed state: (key, window_start) -> accumulator
        self._state: dict[tuple[str, int], int] = {}
        self._fired: set[tuple[str, int]] = set()
        self.results: list[WindowResult] = []       # main output (fired windows)
        self.side_output_late: list[Event] = []      # too-late events

    # -- the operator's per-record entry point --------------------------------
    def process(self, event: Event) -> None:
        wm_before = self._wm.watermark()
        w_start = tumbling_window_start(event.event_time, self.window_size)
        w_end = w_start + self.window_size
        skey = (event.key, w_start)

        # Too late: watermark already passed window_end + allowed_lateness and
        # we have purged the state -> route to the side output.
        if wm_before is not None and wm_before >= w_end + self.allowed_lateness \
                and skey not in self._state:
            self.side_output_late.append(event)
            return

        # Accumulate into keyed window state.
        acc = self._state.get(skey, self._identity)
        self._state[skey] = self._agg(acc, event.value)

        # Advance the watermark, then fire everything the new watermark unlocks.
        self._wm.observe(event.event_time)
        self._fire_ready()

        # If this event landed in an already-fired window (late but within
        # allowed lateness), re-fire it with the updated aggregate.
        if skey in self._fired and skey in self._state:
            self._emit(event.key, w_start, w_end, refire=True)

    def _fire_ready(self) -> None:
        wm = self._wm.watermark()
        if wm is None:
            return
        for (key, w_start) in sorted(self._state):
            w_end = w_start + self.window_size
            skey = (key, w_start)
            if wm >= w_end and skey not in self._fired:
                self._emit(key, w_start, w_end, refire=False)
            # Purge state once we are past the allowed-lateness horizon.
            if wm >= w_end + self.allowed_lateness:
                self._state.pop(skey, None)

    def _emit(self, key: str, w_start: int, w_end: int, refire: bool) -> None:
        skey = (key, w_start)
        firing = 2 if refire else 1
        self.results.append(WindowResult(key, w_start, w_end,
                                          self._state[skey], firing))
        self._fired.add(skey)

    # -- checkpoint / restore (exactly-once building block) -------------------
    def snapshot(self) -> dict:
        """A consistent snapshot of keyed state (what a checkpoint persists)."""
        return {
            "state": dict(self._state),
            "fired": set(self._fired),
            "max_ts": self._wm._max_ts,
        }

    def restore(self, snap: dict) -> None:
        self._state = dict(snap["state"])
        self._fired = set(snap["fired"])
        self._wm._max_ts = snap["max_ts"]

    def current_watermark(self) -> Optional[int]:
        return self._wm.watermark()


# -----------------------------------------------------------------------------
# Barrier alignment: a globally consistent snapshot across two input channels
# -----------------------------------------------------------------------------
class BarrierAligner:
    """Models checkpoint barrier ALIGNMENT at an operator with N input channels.

    An operator snapshots its state only after it has seen the barrier for
    checkpoint C on EVERY input channel. Records after the barrier on an already-
    aligned channel are buffered so they belong to the NEXT checkpoint — this is
    what makes the snapshot a consistent cut.
    """

    def __init__(self, num_channels: int):
        self.num_channels = num_channels
        self._seen: set[int] = set()
        self.aligned = False

    def receive_barrier(self, channel: int) -> bool:
        self._seen.add(channel)
        self.aligned = len(self._seen) == self.num_channels
        return self.aligned


# -----------------------------------------------------------------------------
# Backpressure: bounded buffer + credit-based flow control
# -----------------------------------------------------------------------------
@dataclass
class BackpressureModel:
    """A slow sink fills a bounded buffer; the source is throttled (blocked).

    Counts how many source ticks were BLOCKED because the downstream buffer had
    no free credits — the essence of Flink's credit-based backpressure.
    """
    capacity: int
    sink_rate: int                              # items the sink drains per tick
    buffer: int = 0
    produced: int = 0
    consumed: int = 0
    blocked_ticks: int = 0

    def tick(self, want_to_produce: int) -> int:
        # Sink drains first (grants credits back upstream).
        drained = min(self.sink_rate, self.buffer)
        self.buffer -= drained
        self.consumed += drained
        # Source may only produce into free buffer space (available credits).
        free = self.capacity - self.buffer
        produced = min(want_to_produce, free)
        if produced < want_to_produce:
            self.blocked_ticks += 1             # backpressured this tick
        self.buffer += produced
        self.produced += produced
        return produced


# =============================================================================
# DEMOS
# =============================================================================

def demo_watermark_progress() -> None:
    """Out-of-order events; watermark = max_seen - bound trails the max."""
    wm = BoundedOutOfOrdernessWatermark(bound=2)
    assert wm.watermark() is None                    # nothing seen yet
    for ts in [10, 12, 11, 9, 15]:                   # note: out of order
        wm.observe(ts)
    # max seen is 15, bound 2 -> watermark 13; the out-of-order 9 & 11 did not
    # move it backwards.
    assert wm.watermark() == 13
    print("[ok] watermark trails max event time by the out-of-orderness bound")


def demo_watermark_is_min_of_mins() -> None:
    """Per-partition watermarks propagate as a MIN-OF-MINS: subtask, then
    operator. Numbers match the worked example in the module docstring."""
    mapping = {"p0": 0, "p1": 0, "p2": 1, "p3": 1}   # subtask0: p0,p1  subtask1: p2,p3
    wm = PartitionedWatermarkTracker(out_of_orderness=5, partition_to_subtask=mapping)

    wm.on_event("p0", 70)
    wm.on_event("p1", 85)
    assert wm.subtask_watermark(0) == 65                      # min(70, 85) - 5

    wm.on_event("p2", 100)
    # p3 has seen NOTHING yet -> its watermark is -inf -> subtask1 is -inf too.
    assert wm.subtask_watermark(1) == float("-inf")
    assert wm.global_watermark() == float("-inf")             # min(65, -inf)
    print("[ok] empty partition p3 pins subtask1 AND the global watermark at -inf")

    wm.on_event("p3", 75)
    assert wm.subtask_watermark(1) == 70                      # min(75, 100) - 5
    assert wm.global_watermark() == 65                        # min(65, 70)
    print("[ok] once p3 has data, global watermark = min-of-mins = 65 "
          "-> windows ending <= 65 may fire")


def demo_idle_partition_stalls_then_idleness_unblocks() -> None:
    """An idle partition stalls the global watermark forever; withIdleness()
    (mark_idle) excludes it and lets progress resume."""
    mapping = {"p0": 0, "p1": 0}
    wm = PartitionedWatermarkTracker(out_of_orderness=5, partition_to_subtask=mapping)
    wm.on_event("p0", 100)
    # p1 gets no traffic at all -> stuck at -inf -> stalls the WHOLE subtask,
    # even though p0 is happily advancing.
    assert wm.subtask_watermark(0) == float("-inf")
    assert wm.global_watermark() == float("-inf")
    print("[ok] idle partition p1 stalls the global watermark even though p0 has data")

    wm.mark_idle("p1")                                        # withIdleness() fires
    assert wm.global_watermark() == 95                        # only p0 counts: 100-5
    print("[ok] marking p1 idle excludes it from the min -> watermark unstuck at 95")


def demo_tumbling_window_fires_on_watermark() -> None:
    """Keyed sum over 5-wide tumbling windows, fired by the watermark."""
    op = KeyedTumblingWindowAggregator(window_size=5, out_of_orderness=2)
    # Window [0,5) for user 'a': 1 + 2 + 3 = 6. Window [5,10): 10.
    stream = [
        Event("a", 1, 1), Event("a", 3, 2), Event("b", 2, 100),
        Event("a", 4, 3),
        Event("a", 7, 10),          # opens [5,10) for a
        Event("a", 12, 999),        # ts=12 -> watermark 10 -> fires up to end 10
    ]
    for e in stream:
        op.process(e)
    fired = {(r.key, r.window_start): r.value for r in op.results}
    assert fired[("a", 0)] == 6, fired          # 1+2+3
    assert fired[("b", 0)] == 100, fired
    # watermark 10 >= window_end 10, so [5,10) for 'a' fires too, summing to 10.
    assert fired[("a", 5)] == 10, fired
    # window [10,15) has NOT fired: watermark 10 < its end 15.
    assert ("a", 10) not in fired
    print(f"[ok] tumbling windows fired by watermark: {fired}")


def demo_late_event_refires_then_side_output() -> None:
    """One late event within allowed lateness RE-FIRES; a too-late one is a
    side output — the exact behavior interviewers probe."""
    op = KeyedTumblingWindowAggregator(window_size=5, out_of_orderness=1,
                                       allowed_lateness=5)
    # Build window [0,5) for 'a' = 5, then push the watermark to fire it.
    op.process(Event("a", 1, 5))
    op.process(Event("a", 9, 0))     # max_ts=9, wm=8 >= 5 -> fires [0,5) = 5
    first = [r for r in op.results if r.key == "a" and r.window_start == 0]
    assert len(first) == 1 and first[0].value == 5 and first[0].firing == 1

    # LATE event for window [0,5): event_time 2, arrives now. wm=8, window_end=5,
    # allowed_lateness=5 -> horizon 10, still within -> state alive -> RE-FIRE.
    op.process(Event("a", 2, 7))
    refires = [r for r in op.results
               if r.key == "a" and r.window_start == 0 and r.firing == 2]
    assert len(refires) == 1 and refires[0].value == 12    # 5 + 7
    assert op.side_output_late == []                       # not dropped
    print("[ok] late event within allowed lateness re-fired window: 5 -> 12")

    # Push watermark past the horizon, then a TOO-LATE event -> side output.
    op.process(Event("a", 20, 0))    # wm=19 -> purges [0,5) state
    op.process(Event("a", 3, 100))   # too late now
    assert len(op.side_output_late) == 1
    assert op.side_output_late[0].value == 100
    print("[ok] too-late event routed to side output (not silently lost)")


def demo_checkpoint_restore_exactly_once() -> None:
    """Checkpoint, 'crash', restore, and REPLAY the source -> no double count.

    This is the exactly-once contract: state snapshot + replayable source means
    reprocessing the same events after restore yields the identical result.
    """
    op = KeyedTumblingWindowAggregator(window_size=5, out_of_orderness=1)
    prefix = [Event("a", 1, 1), Event("a", 2, 2)]     # -> state[(a,0)] = 3
    for e in prefix:
        op.process(e)
    snap = op.snapshot()                              # checkpoint at offset 2
    assert snap["state"][("a", 0)] == 3

    # Process more, then simulate a crash BEFORE the next checkpoint.
    op.process(Event("a", 3, 4))                      # state now 7 (uncommitted)

    # Recovery: restore the last checkpoint and replay the source from offset 2.
    recovered = KeyedTumblingWindowAggregator(window_size=5, out_of_orderness=1)
    recovered.restore(snap)                           # state back to 3
    assert recovered.snapshot()["state"][("a", 0)] == 3
    recovered.process(Event("a", 3, 4))               # replay the one event
    assert recovered.snapshot()["state"][("a", 0)] == 7   # 3 + 4, counted ONCE
    print("[ok] checkpoint + replay = exactly-once (a:0 aggregate == 7, no dup)")


def demo_barrier_alignment() -> None:
    """Snapshot only after the barrier arrives on every input channel."""
    aligner = BarrierAligner(num_channels=2)
    assert aligner.receive_barrier(0) is False        # one channel aligned
    assert aligner.aligned is False                   # cannot snapshot yet
    assert aligner.receive_barrier(1) is True         # both aligned
    assert aligner.aligned is True                    # NOW snapshot -> consistent
    print("[ok] barrier alignment: snapshot taken only after all inputs aligned")


def demo_backpressure() -> None:
    """A slow sink backpressures a fast source; count the blocked ticks."""
    bp = BackpressureModel(capacity=4, sink_rate=2)
    for _ in range(6):
        bp.tick(want_to_produce=4)     # source wants 4/tick, sink drains 2/tick
    # The buffer saturates and the source is repeatedly blocked (backpressure).
    assert bp.blocked_ticks >= 4, bp
    # Steady state: throughput is capped at the sink rate, not the source rate.
    assert bp.consumed <= bp.produced
    print(f"[ok] backpressure: source blocked {bp.blocked_ticks}/6 ticks "
          f"(throughput capped by slow sink)")


def demo_how_real_flink_differs() -> None:
    """One honest print about the gap between this model and production Flink."""
    print(
        "[note] How the real system differs: real Flink runs a distributed "
        "JobManager+TaskManagers, keeps large keyed state in RocksDB, streams "
        "checkpoints to durable storage (S3/HDFS) with async/incremental "
        "snapshots and unaligned checkpoints under backpressure, and reaches "
        "end-to-end exactly-once only with a replayable source AND a "
        "transactional sink. This file models the mechanisms, not the cluster."
    )


def main() -> None:
    demo_watermark_progress()
    demo_watermark_is_min_of_mins()
    demo_idle_partition_stalls_then_idleness_unblocks()
    demo_tumbling_window_fires_on_watermark()
    demo_late_event_refires_then_side_output()
    demo_checkpoint_restore_exactly_once()
    demo_barrier_alignment()
    demo_backpressure()
    demo_how_real_flink_differs()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Flink is TRUE streaming (record-at-a-time) and STATEFUL: keyBy partitions the
#   stream so each key's state lives on one subtask. That local keyed state is
#   what makes windowed aggregations and stream joins fast.
# - EVENT TIME + WATERMARKS are the heart of correctness. A watermark
#   (max_seen - out_of_orderness) says "no earlier events coming"; windows fire
#   when it passes window_end. Late data is dropped by default, re-fires within
#   allowedLateness, and can be captured via a side output — never silently lost.
# - EXACTLY-ONCE = checkpoint barriers (a consistent global snapshot via barrier
#   ALIGNMENT) + a replayable source (Kafka offsets in the checkpoint) + a
#   transactional sink. Restore the last checkpoint and replay: no loss, no dup.
#   Savepoints are the same mechanism, user-triggered for upgrades/rescaling.
# - INGESTION TIME sits between event and processing time: stamped once at the
#   source, so it's stable across replay, but it can't fix events that were
#   already late arriving — it's a middle ground, not event-time correctness.
# - The GLOBAL watermark is a MIN-OF-MINS: per-partition -> per-subtask (min)
#   -> per-operator-channel (min). An idle/empty partition contributes -inf and
#   pins EVERY window in the job, not just its own keys — fix with
#   withIdleness(), heartbeat records, better key distribution, or matching
#   source parallelism to partition count.
# - BACKPRESSURE is credit-based flow control: a slow sink fills bounded buffers
#   and throttles the source. Brief is fine; SUSTAINED backpressure = a
#   bottleneck, and it drags watermark lag and consumer lag up with it.
# - Monitor checkpoint duration/failures, backpressure, watermark lag/skew, state
#   size, consumer lag, and restarts. Don't reach for Flink for bounded batch
#   (Spark) or stateless transforms (Kafka Streams) — it's heavy for those.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Akidau et al., "The Dataflow Model" (2015, PVLDB 8(12)) — the paper
#   behind event time, watermarks, and windowing (what/where/when/how) —
#   https://www.vldb.org/pvldb/vol8/p1792-Akidau.pdf
# - Carbone, Fóra, Ewen, Haridi, Tzoumas, "Lightweight Asynchronous
#   Snapshots for Distributed Dataflows" (2015) — the Chandy-Lamport-style
#   barrier checkpoint that gives Flink exactly-once —
#   https://arxiv.org/pdf/1506.08603
# - Flink docs, "Timely Stream Processing" — event vs processing time,
#   watermarks, and out-of-order/late-event handling —
#   https://nightlies.apache.org/flink/flink-docs-stable/docs/concepts/time/
# - Flink docs, "Stateful Stream Processing" — keyed state and how
#   checkpoints/barriers restore it exactly-once after failure —
#   https://nightlies.apache.org/flink/flink-docs-stable/docs/concepts/stateful-stream-processing/
# - Flink docs, "Generating Watermarks" — per-partition watermarking, the
#   min-of-mins propagation across subtasks/channels, and withIdleness() —
#   https://nightlies.apache.org/flink/flink-docs-stable/docs/dev/datastream/event-time/generating_watermarks/
# =============================================================================
