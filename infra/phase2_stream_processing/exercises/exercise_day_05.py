"""
Exercise — Day 05: Apache Flink (event time, watermarks, windows, exactly-once)

Read content/day_05_flink.py first, then do this without peeking at the reference.

=============================================================================
QUIZ (answer out loud before coding)
=============================================================================
Q1. Event time vs processing time: which gives reproducible window results over
    out-of-order data, and what does it need in order to know a window is done?
Q2. Define a watermark. With BoundedOutOfOrderness(bound=b) and max seen event
    time = 20, what is the watermark, and which tumbling windows [0,5)[5,10)...
    may now fire?
Q3. A record arrives with event time BELOW the current watermark. What are the
    three things Flink can do with it, and which is the default?
Q4. How do checkpoint barriers + a replayable source + a transactional sink add
    up to end-to-end exactly-once? What does barrier ALIGNMENT guarantee?
Q5. (NOT / MONITOR) When would you NOT choose Flink, and what would you use
    instead? Name the top 3 signals you'd put on the dashboard/alerts.

--- ANSWERS ---
A1. EVENT time gives reproducible results (each record carries when it happened),
    so out-of-order arrival doesn't change the buckets. It needs WATERMARKS to
    decide when no more data for a window will arrive so the window can fire.
A2. watermark = max_event_time - bound = 20 - b. Every tumbling window whose END
    is <= (20 - b) may fire (its data is considered complete). E.g. b=2 ->
    watermark 18 -> windows ending at 5,10,15 fire; [15,20) does not (end 20>18).
A3. Late data can be (i) DROPPED — the default once the window's allowed-lateness
    horizon has passed; (ii) used to RE-FIRE the window if it's still within
    allowedLateness; (iii) routed to a SIDE OUTPUT for separate handling. Default
    with no allowedLateness and no side output is: dropped.
A4. Barriers cut a globally consistent snapshot of ALL operator state (alignment
    = an operator waits for the barrier on every input channel before snapshotting
    so no record is counted on both sides of the cut). A replayable source stores
    its offset IN the checkpoint; a transactional sink commits only on checkpoint
    completion. On failure: restore the snapshot, replay from the stored offset —
    no lost or duplicated effects.
A5. NOT Flink for: bounded BATCH throughput (use Spark), stateless/simple
    transforms (Kafka Streams), or tiny data (a cron + SQL). Dashboard/alerts:
    checkpoint duration & failures, backpressure, watermark lag/skew (also
    consumer lag, state size, restarts).

=============================================================================
HANDS-ON TASK — extend the simulation
=============================================================================
Implement a keyed, event-time TUMBLING-window SUM operator driven by a
bounded-out-of-orderness watermark, WITH a side output for late events.

Fill in the stubs marked TODO(you). Requirements:
  * tumbling_window_start(ts, size): start of the window containing ts.
  * BoundedWatermark(bound): watermark() = max_seen - bound, or None if empty.
  * KeyedWindowSum(size, bound): process(key, event_time, value):
      - accumulate value into per-(key, window) state,
      - advance the watermark, fire any window whose end <= watermark exactly
        once (append (key, window_start, sum) to .results),
      - a record whose window has ALREADY fired is LATE -> append the raw
        (key, event_time, value) to .side_output_late and do NOT change results.
Keep it deterministic. Then run this file: tests() must pass and it must exit 0.
"""

from __future__ import annotations

from typing import Optional


def tumbling_window_start(event_time: int, size: int) -> int:
    # TODO(you): return the start of the window [start, start+size) holding ts.
    raise NotImplementedError


class BoundedWatermark:
    def __init__(self, bound: int):
        # TODO(you): store bound and the max event time seen (start empty).
        raise NotImplementedError

    def observe(self, event_time: int) -> None:
        # TODO(you): track the max event time seen.
        raise NotImplementedError

    def watermark(self) -> Optional[int]:
        # TODO(you): return max_seen - bound, or None if nothing seen yet.
        raise NotImplementedError


class KeyedWindowSum:
    def __init__(self, size: int, bound: int):
        # TODO(you): size, watermark generator, per-(key,window) state,
        #            fired-window set, results list, side_output_late list.
        raise NotImplementedError

    def process(self, key: str, event_time: int, value: int) -> None:
        # TODO(you): accumulate, advance watermark, fire ready windows once,
        #            route already-fired windows' late events to side output.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# =============================================================================

def _ref_window_start(event_time: int, size: int) -> int:
    if size <= 0:
        raise ValueError("size must be positive")
    return (event_time // size) * size


class _RefWatermark:
    def __init__(self, bound: int):
        self.bound = bound
        self._max: Optional[int] = None

    def observe(self, event_time: int) -> None:
        if self._max is None or event_time > self._max:
            self._max = event_time

    def watermark(self) -> Optional[int]:
        return None if self._max is None else self._max - self.bound


class _RefKeyedWindowSum:
    def __init__(self, size: int, bound: int):
        self.size = size
        self._wm = _RefWatermark(bound)
        self._state: dict[tuple[str, int], int] = {}
        self._fired: set[tuple[str, int]] = set()
        self.results: list[tuple[str, int, int]] = []
        self.side_output_late: list[tuple[str, int, int]] = []

    def process(self, key: str, event_time: int, value: int) -> None:
        w_start = _ref_window_start(event_time, self.size)
        skey = (key, w_start)
        if skey in self._fired:
            # Window already produced a result -> this record is late.
            self.side_output_late.append((key, event_time, value))
            return
        self._state[skey] = self._state.get(skey, 0) + value
        self._wm.observe(event_time)
        self._fire_ready()

    def _fire_ready(self) -> None:
        wm = self._wm.watermark()
        if wm is None:
            return
        for (key, w_start) in sorted(self._state):
            if (key, w_start) in self._fired:
                continue
            if w_start + self.size <= wm:
                self.results.append((key, w_start, self._state[(key, w_start)]))
                self._fired.add((key, w_start))


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # window assignment
    assert _ref_window_start(0, 5) == 0
    assert _ref_window_start(4, 5) == 0
    assert _ref_window_start(5, 5) == 5
    assert _ref_window_start(13, 5) == 10

    # watermark = max - bound
    wm = _RefWatermark(2)
    assert wm.watermark() is None
    for ts in [10, 12, 11, 9, 20]:
        wm.observe(ts)
    assert wm.watermark() == 18

    # keyed tumbling sum fires by watermark
    op = _RefKeyedWindowSum(size=5, bound=1)
    for (k, t, v) in [("a", 1, 1), ("a", 3, 2), ("b", 2, 100), ("a", 4, 3),
                      ("a", 9, 10)]:       # ts=9 -> wm=8 >= 5 -> fires [0,5)
        op.process(k, t, v)
    fired = {(k, ws): s for (k, ws, s) in op.results}
    assert fired[("a", 0)] == 6, fired      # 1+2+3
    assert fired[("b", 0)] == 100, fired
    assert ("a", 5) not in fired            # [5,10) not fired yet (wm=8 < 10)

    # late event (window already fired) -> side output, results unchanged
    n_before = len(op.results)
    op.process("a", 2, 999)                 # window [0,5) already fired
    assert op.side_output_late == [("a", 2, 999)]
    assert len(op.results) == n_before      # no re-fire, no change

    # If the learner implemented the public stubs, exercise them too.
    try:
        learner = KeyedWindowSum(size=5, bound=1)
        learner.process("a", 1, 1)
        learner.process("a", 9, 10)
        got = {(k, ws): s for (k, ws, s) in learner.results}
        assert got.get(("a", 0)) == 1
    except NotImplementedError:
        pass                                # stubs not filled in yet — that's ok


if __name__ == "__main__":
    tests()
    print("All tests passed.")
