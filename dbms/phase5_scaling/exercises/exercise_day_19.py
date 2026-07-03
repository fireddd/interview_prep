"""
Exercise — Day 19: Replication (lag, stale reads, read-your-writes)

Design/simulation exercise (mirrors the machine-coding style): no real network,
a FakeClock for deterministic lag. Fill in the stubs, then check against the
reference solution and run tests().

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Model a leader with ONE asynchronous follower connected by a link with a fixed
`lag` (seconds). Writes commit on the leader immediately and become visible on
the follower only once `clock.now()` has advanced past the write's delivery
time. Implement:
  - Leader.write(key, value) -> lsn        (commit locally + enqueue to follower)
  - Leader.read(key)                        (always fresh)
  - Follower.read(key)                      (apply due entries first, then read)
  - replication_lag(leader, follower) -> int   (LSNs the follower is behind)
Then implement read_your_writes(leader, follower, key, write_lsn): return the
follower's value if it has applied >= write_lsn, else fall back to the leader.

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1. Why does an ASYNCHRONOUS follower let you read stale data, while a
    synchronous one does not?
Q2. What exactly is "replication lag" and how would you measure it in numbers?
Q3. A user edits their profile and instantly reloads to the OLD value. Which
    consistency guarantee broke, and name two fixes.
Q4. Why can async replication cause DATA LOSS on failover, and how does
    semi-synchronous replication bound it?
Q5. Why must replicas apply the log in LSN ORDER rather than as entries arrive?

--- ANSWERS ---
A1. Async commits on the leader BEFORE the follower has the change, so there is
    a window where the follower serves an older value. Sync makes the leader
    wait for the follower's ack, so the follower is current the moment the write
    returns — no stale window (you pay latency for it instead).
A2. The gap between what the leader has committed and what the follower has
    applied. In LSNs: leader.lsn - follower.applied_lsn (0 = caught up). In time:
    how long ago the newest un-applied write committed. You alert on it.
A3. Read-your-writes (read-after-write) consistency broke: their read hit a
    lagging follower. Fixes: (1) route reads to the leader for a window after a
    write; (2) gate follower reads on applied_lsn >= the write's lsn; (3) sticky/
    monotonic routing so a client never moves backward in time.
A4. Async acks the client before shipping the tail of the log; if the leader
    dies and a follower missing those entries is promoted, the acked writes are
    gone. Semi-sync waits for >=1 follower to ack before commit, so at least one
    survivor has the write — bounding loss to the async replicas.
A5. The log is a total order of mutations; applying out of order can leave a
    replica in a state the leader never had (e.g. apply a delete before the
    insert it depends on). In-order replay guarantees the same final state.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Optional


class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


@dataclass(frozen=True)
class LogEntry:
    lsn: int
    key: str
    value: Any
    deliver_at: float


class Leader:
    def __init__(self, clock: FakeClock):
        # TODO(you): store clock, an in-memory dict, an lsn counter, follower ref
        raise NotImplementedError

    def attach(self, follower: "Follower") -> None:
        # TODO(you): remember the follower to replicate to
        raise NotImplementedError

    def write(self, key: str, value: Any) -> int:
        # TODO(you): bump lsn, store locally, enqueue LogEntry(deliver_at=now+lag)
        raise NotImplementedError

    def read(self, key: str) -> Optional[Any]:
        # TODO(you): always-fresh read from the leader
        raise NotImplementedError

    @property
    def lsn(self) -> int:
        raise NotImplementedError


class Follower:
    def __init__(self, clock: FakeClock, lag: float):
        # TODO(you): clock, lag, in-memory dict, in-flight deque, applied_lsn
        raise NotImplementedError

    def enqueue(self, entry: LogEntry) -> None:
        raise NotImplementedError

    def _catch_up(self) -> None:
        # TODO(you): apply all in-flight entries whose deliver_at <= now, in order
        raise NotImplementedError

    def read(self, key: str) -> Optional[Any]:
        # TODO(you): catch up, then read
        raise NotImplementedError

    @property
    def applied_lsn(self) -> int:
        raise NotImplementedError


def replication_lag(leader: Leader, follower: Follower) -> int:
    # TODO(you): catch the follower up, return leader.lsn - follower.applied_lsn
    raise NotImplementedError


def read_your_writes(leader: Leader, follower: Follower, key: str,
                     write_lsn: int) -> Optional[Any]:
    # TODO(you): if follower has applied >= write_lsn read the follower, else leader
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefLeader:
    def __init__(self, clock: FakeClock):
        self._clock = clock
        self._data: dict[str, Any] = {}
        self._lsn = 0
        self._follower: Optional["_RefFollower"] = None

    def attach(self, follower: "_RefFollower") -> None:
        self._follower = follower

    def write(self, key: str, value: Any) -> int:
        self._lsn += 1
        self._data[key] = value
        if self._follower is not None:
            self._follower.enqueue(
                LogEntry(self._lsn, key, value,
                         deliver_at=self._clock.now() + self._follower.lag)
            )
        return self._lsn

    def read(self, key: str) -> Optional[Any]:
        return self._data.get(key)

    @property
    def lsn(self) -> int:
        return self._lsn


class _RefFollower:
    def __init__(self, clock: FakeClock, lag: float):
        self._clock = clock
        self.lag = lag
        self._data: dict[str, Any] = {}
        self._link: deque[LogEntry] = deque()
        self._applied_lsn = 0

    def enqueue(self, entry: LogEntry) -> None:
        self._link.append(entry)

    def _catch_up(self) -> None:
        now = self._clock.now()
        while self._link and self._link[0].deliver_at <= now:
            e = self._link.popleft()
            self._data[e.key] = e.value
            self._applied_lsn = e.lsn

    def read(self, key: str) -> Optional[Any]:
        self._catch_up()
        return self._data.get(key)

    @property
    def applied_lsn(self) -> int:
        self._catch_up()
        return self._applied_lsn


def _ref_replication_lag(leader: _RefLeader, follower: _RefFollower) -> int:
    return leader.lsn - follower.applied_lsn


def _ref_read_your_writes(leader: _RefLeader, follower: _RefFollower,
                          key: str, write_lsn: int) -> Optional[Any]:
    if follower.applied_lsn >= write_lsn:
        return follower.read(key)
    return leader.read(key)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    clock = FakeClock(1000.0)
    leader = _RefLeader(clock)
    follower = _RefFollower(clock, lag=2.0)
    leader.attach(follower)

    # write commits on leader; follower is stale until lag elapses
    lsn = leader.write("k", "v1")
    assert lsn == 1
    assert leader.read("k") == "v1"
    assert follower.read("k") is None                  # stale
    assert _ref_replication_lag(leader, follower) == 1

    clock.advance(2.0)
    assert follower.read("k") == "v1"                  # caught up
    assert _ref_replication_lag(leader, follower) == 0

    # read-your-writes: fresh write, follower behind -> serve from leader
    w = leader.write("k", "v2")
    assert _ref_read_your_writes(leader, follower, "k", w) == "v2"   # leader path
    clock.advance(2.0)
    assert _ref_read_your_writes(leader, follower, "k", w) == "v2"   # follower path
    assert follower.read("k") == "v2"

    # ordering: two writes then advance -> both applied in order
    leader.write("a", 1)
    leader.write("a", 2)
    clock.advance(2.0)
    assert follower.read("a") == 2
    assert _ref_replication_lag(leader, follower) == 0


if __name__ == "__main__":
    tests()
    print("All tests passed.")
