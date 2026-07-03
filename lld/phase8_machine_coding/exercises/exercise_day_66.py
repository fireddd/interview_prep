"""
Machine Coding Exercise — Day 66: Job / Task Scheduler
Time limit: 90 minutes

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build an in-memory job scheduler driven by an injected virtual clock. Jobs are
submitted with a `run_at` time and run when the caller `tick(now)`s the clock
forward. No real sleep, no wall-clock — the tests must be deterministic.

REQUIREMENTS
  1. submit(job): id, run_at, priority, optional recurring interval, optional
     prerequisite job ids, optional retry policy, and a callable payload that
     returns True (success) or False/raises (failure).
  2. Dependencies form a DAG; a job runs only after every prerequisite has
     SUCCEEDED at least once. Reject a submission that would create a cycle.
  3. tick(now): advance virtual time to `now`, run every due & eligible job in
     priority order (higher priority first; ties by run_at then insertion seq),
     and return the ids that ran in execution order.
  4. Retry on failure up to a cap (Strategy); recurring jobs re-arm on success
     with run_at += interval.

CONSTRAINTS
  In-memory, Python 3, stdlib only (heapq/enum/abc/dataclasses). No input().
  No real time. Deterministic: same inputs => same order & outcomes.

EXTENSION (attempt if time remains)
  Add a `max_concurrency` argument to tick(now) that caps how many jobs run in
  a single tick; the rest wait for the next tick.

RUBRIC
  Working demo / class design & SRP / extensibility (Strategy+Observer) &
  OCP / correctness (cycles, retry cap, recurrence, priority) / cleanliness.

-----------------------------------------------------------------------------
QUIZ (answer before coding)
-----------------------------------------------------------------------------
Q1: Why inject a virtual clock instead of calling time.time()/sleep()?
Q2: heapq is a MIN-heap. What key makes it pop the HIGHEST priority job first,
    breaking ties by earliest run_at then FIFO insertion order?
Q3: Which pattern lets you swap fixed vs exponential backoff without editing the
    scheduler, and which pattern lets a logger observe state changes without the
    scheduler knowing about it?
Q4: How do you detect that a new dependency edge would create a cycle in the DAG?
Q5: When a recurring job succeeds, what two things must happen so it fires again?

ANSWERS
A1: Determinism and testability — time becomes an argument, so a tick(now) run
    is reproducible with no flakiness and no waiting on real seconds.
A2: (-priority, run_at, seq). Negating priority turns "largest priority" into
    "smallest key"; run_at then seq are natural min tie-breakers.
A3: Strategy (RetryPolicy) for backoff; Observer (status listeners) for logging.
A4: DFS coloring (WHITE/GRAY/BLACK): a GRAY-to-GRAY back-edge is a cycle. Add the
    edge, run the check, roll the edge back if it cycles.
A5: Its run_at is bumped by `interval` and its state returns to PENDING and it is
    re-pushed onto the ready heap.
"""

from __future__ import annotations

import heapq
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional


class VirtualClock:
    def __init__(self, start: int = 0):
        self._now = start

    @property
    def now(self) -> int:
        return self._now

    def advance_to(self, t: int) -> None:
        if t < self._now:
            raise ValueError("clock cannot go backwards")
        self._now = t


class JobState(Enum):
    PENDING = auto()
    READY = auto()
    RUNNING = auto()
    SUCCESS = auto()
    FAILED = auto()


class RetryPolicy(ABC):
    @abstractmethod
    def should_retry(self, attempts: int) -> bool: ...
    @abstractmethod
    def backoff(self, attempts: int) -> int: ...


class NoRetry(RetryPolicy):
    def should_retry(self, attempts: int) -> bool:
        return False

    def backoff(self, attempts: int) -> int:
        return 0


class FixedRetry(RetryPolicy):
    def __init__(self, max_attempts: int, delay: int = 1):
        self._max = max_attempts
        self._delay = delay

    def should_retry(self, attempts: int) -> bool:
        return attempts < self._max

    def backoff(self, attempts: int) -> int:
        return self._delay


class JobStatusListener(ABC):
    @abstractmethod
    def on_transition(self, job_id: str, old: JobState, new: JobState, now: int) -> None: ...


@dataclass
class Job:
    job_id: str
    run_at: int
    payload: Callable[[], bool]
    priority: int = 0
    interval: Optional[int] = None
    deps: frozenset[str] = field(default_factory=frozenset)
    retry_policy: RetryPolicy = field(default_factory=NoRetry)
    state: JobState = JobState.PENDING
    attempts: int = 0
    runs: int = 0
    seq: int = 0

    @property
    def recurring(self) -> bool:
        return self.interval is not None


# ===========================================================================
# YOUR TASK: fill in the two stubbed classes below.
# ===========================================================================
class DependencyGraph:
    def __init__(self):
        self._prereqs: dict[str, set[str]] = {}

    def add(self, job_id: str, deps: frozenset[str]) -> None:
        # TODO(you): record prereqs, then reject (raise ValueError) if the graph
        # now contains a cycle. Roll back the added node on rejection.
        raise NotImplementedError

    def satisfied(self, job_id: str, succeeded: set[str]) -> bool:
        # TODO(you): True iff every prereq of job_id is in `succeeded`.
        raise NotImplementedError


class Scheduler:
    def __init__(self, clock: VirtualClock):
        self._clock = clock
        self._jobs: dict[str, Job] = {}
        self._graph = DependencyGraph()
        self._succeeded: set[str] = set()
        self._listeners: list[JobStatusListener] = []
        self._seq = 0
        self._heap: list[tuple[int, int, int, str]] = []

    def add_listener(self, listener: JobStatusListener) -> None:
        self._listeners.append(listener)

    def submit(self, job: Job) -> None:
        # TODO(you): reject duplicate ids; validate DAG; assign seq; register;
        # push onto the heap keyed by (-priority, run_at, seq, job_id).
        raise NotImplementedError

    def tick(self, now: int, max_concurrency: Optional[int] = None) -> list[str]:
        # TODO(you): advance clock; repeatedly run the highest-priority job that
        # is due and dependency-satisfied until none remain (or the cap is hit).
        raise NotImplementedError

    def state_of(self, job_id: str) -> JobState:
        return self._jobs[job_id].state

    def runs_of(self, job_id: str) -> int:
        return self._jobs[job_id].runs


# ===========================================================================
# REFERENCE SOLUTION (don't peek until you've tried)
# ===========================================================================
class _RefDependencyGraph:
    def __init__(self):
        self._prereqs: dict[str, set[str]] = {}

    def add(self, job_id: str, deps: frozenset[str]) -> None:
        self._prereqs.setdefault(job_id, set())
        for d in deps:
            self._prereqs[job_id].add(d)
            self._prereqs.setdefault(d, set())
        if self._creates_cycle():
            self._prereqs.pop(job_id, None)
            raise ValueError(f"dependencies for '{job_id}' would create a cycle")

    def _creates_cycle(self) -> bool:
        WHITE, GRAY, BLACK = 0, 1, 2
        color = {n: WHITE for n in self._prereqs}

        def dfs(node: str) -> bool:
            color[node] = GRAY
            for nxt in self._prereqs.get(node, ()):
                if color[nxt] == GRAY:
                    return True
                if color[nxt] == WHITE and dfs(nxt):
                    return True
            color[node] = BLACK
            return False

        return any(color[n] == WHITE and dfs(n) for n in list(self._prereqs))

    def satisfied(self, job_id: str, succeeded: set[str]) -> bool:
        return self._prereqs.get(job_id, set()) <= succeeded


class _RefScheduler:
    def __init__(self, clock: VirtualClock):
        self._clock = clock
        self._jobs: dict[str, Job] = {}
        self._graph = _RefDependencyGraph()
        self._succeeded: set[str] = set()
        self._listeners: list[JobStatusListener] = []
        self._seq = 0
        self._heap: list[tuple[int, int, int, str]] = []

    def add_listener(self, listener):
        self._listeners.append(listener)

    def _transition(self, job: Job, new: JobState) -> None:
        old = job.state
        job.state = new
        for l in self._listeners:
            l.on_transition(job.job_id, old, new, self._clock.now)

    def submit(self, job: Job) -> None:
        if job.job_id in self._jobs:
            raise ValueError(f"duplicate job id: {job.job_id}")
        self._graph.add(job.job_id, job.deps)
        self._seq += 1
        job.seq = self._seq
        self._jobs[job.job_id] = job
        self._push(job)

    def _push(self, job: Job) -> None:
        heapq.heappush(self._heap, (-job.priority, job.run_at, job.seq, job.job_id))

    def tick(self, now: int, max_concurrency: Optional[int] = None) -> list[str]:
        self._clock.advance_to(now)
        ran: list[str] = []
        while max_concurrency is None or len(ran) < max_concurrency:
            job = self._pop_next_runnable()
            if job is None:
                break
            ran.append(self._run(job))
        return ran

    def _pop_next_runnable(self) -> Optional[Job]:
        buffer: list[tuple[int, int, int, str]] = []
        chosen: Optional[Job] = None
        while self._heap:
            neg, run_at, seq, jid = heapq.heappop(self._heap)
            job = self._jobs[jid]
            if job.state is not JobState.PENDING or run_at != job.run_at or seq != job.seq:
                continue
            if run_at > self._clock.now:
                buffer.append((neg, run_at, seq, jid))
                continue
            if not self._graph.satisfied(jid, self._succeeded):
                buffer.append((neg, run_at, seq, jid))
                continue
            chosen = job
            break
        for entry in buffer:
            heapq.heappush(self._heap, entry)
        return chosen

    def _run(self, job: Job) -> str:
        self._transition(job, JobState.READY)
        self._transition(job, JobState.RUNNING)
        job.attempts += 1
        try:
            ok = job.payload()
        except Exception:
            ok = False
        if ok:
            job.runs += 1
            job.attempts = 0
            self._succeeded.add(job.job_id)
            self._transition(job, JobState.SUCCESS)
            if job.recurring:
                job.run_at = self._clock.now + job.interval
                self._transition(job, JobState.PENDING)
                self._push(job)
        else:
            if job.retry_policy.should_retry(job.attempts):
                job.run_at = self._clock.now + job.retry_policy.backoff(job.attempts)
                self._transition(job, JobState.PENDING)
                self._push(job)
            else:
                self._transition(job, JobState.FAILED)
        return job.job_id

    def state_of(self, job_id: str) -> JobState:
        return self._jobs[job_id].state

    def runs_of(self, job_id: str) -> int:
        return self._jobs[job_id].runs


# ===========================================================================
# TESTS — run green against the reference; swap _Ref* for your classes to grade.
# ===========================================================================
def tests() -> None:
    # Priority ordering + future jobs held back.
    s = _RefScheduler(VirtualClock())
    order: list[str] = []

    def make(name, ok=True):
        return lambda: (order.append(name) or ok)

    s.submit(Job("low", 5, make("low"), priority=1))
    s.submit(Job("high", 5, make("high"), priority=9))
    s.submit(Job("mid", 5, make("mid"), priority=5))
    s.submit(Job("future", 100, make("future")))
    assert s.tick(5) == ["high", "mid", "low"]
    assert s.state_of("future") is JobState.PENDING

    # Dependencies override priority: deploy waits for build->test.
    s.submit(Job("build", 10, make("build")))
    s.submit(Job("test", 10, make("test"), deps=frozenset({"build"})))
    s.submit(Job("deploy", 10, make("deploy"), deps=frozenset({"test"}), priority=99))
    assert s.tick(10) == ["build", "test", "deploy"]

    # Cycle rejection.
    c = _RefScheduler(VirtualClock())
    c.submit(Job("a", 0, make("a"), deps=frozenset({"b"})))
    try:
        c.submit(Job("b", 0, make("b"), deps=frozenset({"a"})))
        assert False, "cycle not rejected"
    except ValueError:
        pass

    # Retry cap: 3 attempts then FAILED.
    hits = []
    s.submit(Job("flaky", 20, lambda: (hits.append(1) and False) or False,
                 retry_policy=FixedRetry(3, delay=2)))
    s.tick(20); s.tick(22); s.tick(24)
    assert len(hits) == 3
    assert s.state_of("flaky") is JobState.FAILED

    # Recurrence re-arms every interval.
    beats = []
    clk = s._clock
    s.submit(Job("hb", 30, lambda: (beats.append(clk.now) or True), interval=10))
    s.tick(30); s.tick(45); s.tick(60)
    assert beats == [30, 45, 60]
    assert s.runs_of("hb") == 3

    # Extension: max_concurrency caps runs per tick.
    lim = _RefScheduler(VirtualClock())
    for i in range(5):
        lim.submit(Job(f"b{i}", 0, lambda: True, priority=10 - i))
    assert lim.tick(0, max_concurrency=2) == ["b0", "b1"]
    assert lim.tick(0, max_concurrency=2) == ["b2", "b3"]
    assert lim.tick(0) == ["b4"]


if __name__ == "__main__":
    tests()
    print("All tests passed.")
