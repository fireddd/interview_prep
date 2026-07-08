"""
=============================================================================
Day 66 (Machine Coding Round): JOB / TASK SCHEDULER
=============================================================================
Asked at: Flipkart, Meesho, Uber, Google.

You have 90 minutes. Build a runnable, in-memory, clean-OOP job scheduler.
No real sleep, no threads required, no external libraries. Determinism is
graded: a *virtual clock* is injected and `tick(now)` advances it, so every
test run produces the same result.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Design an in-memory scheduler that accepts jobs, works out which jobs are due
and eligible to run at a given point in time, and executes them in priority
order when the caller "ticks" the clock forward. Jobs may recur on a fixed
interval, may depend on other jobs (forming a DAG), and may fail and be
retried up to a cap.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Submit a job with: an id, a `run_at` virtual time, an optional recurring
   `interval` (fire again every `interval` ticks after each run — a simple
   cron-like cadence), a `priority`, an optional retry policy, and a callable
   payload that returns True (success) or raises / returns False (failure).
2. Dependencies: a job may declare prerequisite job ids. A job becomes READY
   only after ALL its prerequisites have reached SUCCESS at least once. The
   dependency graph is a DAG — submitting an edge that would create a cycle is
   rejected.
3. Priority ordering: among all jobs that are due (run_at <= now) and eligible
   (dependencies satisfied), run the highest priority first; break ties by
   `run_at`, then by insertion sequence (FIFO). Use a heap.
4. `tick(now)` advances virtual time to `now` and runs every job that became
   due at or before `now`, honoring priority order. It returns the ids that
   ran this tick, in execution order.
5. Job states: PENDING -> READY -> RUNNING -> SUCCESS | FAILED. A recurring
   job that succeeds is re-armed to PENDING with run_at += interval.
6. Retry on failure with a cap: a failed job is re-queued (after an optional
   backoff) until its attempt count exceeds the policy's max; then it is
   terminally FAILED.
7. Status hooks (Observer): callers can subscribe to state transitions for
   logging / metrics without the scheduler knowing who is listening.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only. Python 3, standard library only (heapq, enum, abc, dataclasses).
- No input(). No real time / no sleep — time is the injected virtual clock.
- Deterministic: identical inputs => identical execution order and outcomes.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these in the room)
-----------------------------------------------------------------------------
- Is time virtual and monotonic, or wall-clock? (We assume injected virtual.)
- Higher number = higher priority, or lower? (We assume higher number wins.)
- Do dependencies need to succeed once, or on every recurrence? (Once.)
- Should a job whose prereq FAILED terminally ever run? (No — it starves;
  that is acceptable and we surface it via state.)
- Single-threaded tick, or concurrent workers? (Single-threaded here;
  concurrency is a live extension.)

-----------------------------------------------------------------------------
OUT OF SCOPE
-----------------------------------------------------------------------------
Persistence, distribution across nodes, real cron expressions, wall-clock
timers, network, authz. Mention them; do not build them.

-----------------------------------------------------------------------------
LIVE EXTENSIONS (interviewer adds one mid-round)
-----------------------------------------------------------------------------
- Max concurrency: cap how many jobs run per tick (enabled by draining the
  ready-heap through a limiter — see `tick(max_concurrency=...)`).
- Backoff strategy swap: exponential vs fixed (enabled by the Strategy for
  retry — add a class, no scheduler change).
- Cancel a job / whole subtree (enabled by the id-indexed registry).

-----------------------------------------------------------------------------
EVALUATION RUBRIC
-----------------------------------------------------------------------------
- Working demo:            main() runs, asserts pass, deterministic.
- Class design & SRP:      Clock, Job, DependencyGraph, RetryPolicy, Scheduler
                           each own one thing.
- Extensibility & OCP:     new retry/backoff = new Strategy class; new listener
                           = new Observer; no edits to Scheduler core.
- Correctness & edges:     cycle rejection, retry cap, recurrence re-arm,
                           priority tie-breaking, starved-on-failed-dep.
- Cleanliness:             no dead code, clear names, small methods.

-----------------------------------------------------------------------------
DESIGN
-----------------------------------------------------------------------------
Entities:
  VirtualClock       - injected monotonic time source (SRP: time).
  JobState (enum)     - the lifecycle.
  RetryPolicy (ABC)   - Strategy: should_retry() + backoff(). Fixed / Exponential.
  JobStatusListener   - Observer: on_transition(job, old, new).
  Job                 - id, run_at, interval, priority, payload, deps, attempts.
  DependencyGraph     - stores edges, rejects cycles (DFS), reports readiness.
  Scheduler           - Facade + engine: registry, ready-heap, tick().

Patterns & why:
  Strategy (RetryPolicy) - swap retry/backoff without touching the engine (OCP).
  Observer (listeners)   - decouple metrics/logging from scheduling (SRP/DIP).
  Priority queue (heapq) - O(log n) selection of the next job to run.
  Facade (Scheduler)     - one clean surface: submit / tick / status.
  Dependency injection   - the clock is passed in, making tests deterministic.

Why a heap keyed by (-priority, run_at, seq): heapq is a min-heap, so we negate
priority to pop the *highest* first, then earliest run_at, then FIFO insertion
order — a total, stable, deterministic ordering.

-----------------------------------------------------------------------------
TIME BUDGET (90 min)
-----------------------------------------------------------------------------
  0-10  Clarify + sketch entities on the board.
 10-25  Enums, Job, VirtualClock, RetryPolicy strategies.
 25-45  DependencyGraph with cycle detection + readiness.
 45-70  Scheduler.submit / tick with heap + state machine + retry.
 70-85  Observer wiring + main() happy path & edge asserts.
 85-90  Live extension (max concurrency) + takeaways.
=============================================================================
"""

from __future__ import annotations

import heapq
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional


# --------------------------------------------------------------------------
# Time: injected virtual clock (deterministic; no wall-clock, no sleep).
# --------------------------------------------------------------------------
class VirtualClock:
    """Monotonic virtual time. The scheduler never reads the wall clock."""

    def __init__(self, start: int = 0):
        self._now = start

    @property
    def now(self) -> int:
        return self._now

    def advance_to(self, t: int) -> None:
        if t < self._now:
            raise ValueError(f"clock cannot go backwards: {t} < {self._now}")
        self._now = t


# --------------------------------------------------------------------------
# Job lifecycle.
# --------------------------------------------------------------------------
class JobState(Enum):
    PENDING = auto()   # waiting for run_at and/or dependencies
    READY = auto()     # due and eligible, sitting in the run heap
    RUNNING = auto()   # currently executing this tick
    SUCCESS = auto()   # completed OK (terminal for one-shot; re-armed if recurring)
    FAILED = auto()    # exhausted retries; terminal


# --------------------------------------------------------------------------
# Strategy: retry / backoff policy. Swap without touching the scheduler.
# --------------------------------------------------------------------------
class RetryPolicy(ABC):
    @abstractmethod
    def should_retry(self, attempts: int) -> bool:
        """attempts = number of failed attempts so far."""

    @abstractmethod
    def backoff(self, attempts: int) -> int:
        """Virtual-time delay before the next attempt."""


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


class ExponentialRetry(RetryPolicy):
    def __init__(self, max_attempts: int, base: int = 1):
        self._max = max_attempts
        self._base = base

    def should_retry(self, attempts: int) -> bool:
        return attempts < self._max

    def backoff(self, attempts: int) -> int:
        # 1st retry: base*1, 2nd: base*2, 3rd: base*4, ...
        return self._base * (2 ** (attempts - 1))


# --------------------------------------------------------------------------
# Observer: status hooks. The scheduler broadcasts; it never knows the listeners.
# --------------------------------------------------------------------------
class JobStatusListener(ABC):
    @abstractmethod
    def on_transition(self, job_id: str, old: JobState, new: JobState, now: int) -> None:
        ...


class TransitionLog(JobStatusListener):
    """Records every transition; handy for asserting behavior in tests."""

    def __init__(self):
        self.events: list[tuple[int, str, JobState, JobState]] = []

    def on_transition(self, job_id, old, new, now):
        self.events.append((now, job_id, old, new))

    def states_of(self, job_id: str) -> list[JobState]:
        return [new for (_, jid, _old, new) in self.events if jid == job_id]


# --------------------------------------------------------------------------
# Job: pure data + a state setter that fans out to observers via the scheduler.
# --------------------------------------------------------------------------
@dataclass
class Job:
    job_id: str
    run_at: int
    payload: Callable[[], bool]
    priority: int = 0
    interval: Optional[int] = None            # recurring cadence, or None for one-shot
    deps: frozenset[str] = field(default_factory=frozenset)
    retry_policy: RetryPolicy = field(default_factory=NoRetry)
    state: JobState = JobState.PENDING
    attempts: int = 0                         # failed attempts so far
    runs: int = 0                             # successful completions
    seq: int = 0                              # insertion order, for FIFO tie-break

    @property
    def recurring(self) -> bool:
        return self.interval is not None


# --------------------------------------------------------------------------
# DependencyGraph: owns edges, rejects cycles, answers "are deps satisfied?".
# --------------------------------------------------------------------------
class DependencyGraph:
    def __init__(self):
        self._prereqs: dict[str, set[str]] = {}

    def add(self, job_id: str, deps: frozenset[str]) -> None:
        self._prereqs.setdefault(job_id, set())
        for d in deps:
            self._prereqs[job_id].add(d)
            self._prereqs.setdefault(d, set())
        if self._creates_cycle():
            # roll back the just-added node to keep the graph a valid DAG
            self._prereqs.pop(job_id, None)
            raise ValueError(f"dependencies for '{job_id}' would create a cycle")

    def _creates_cycle(self) -> bool:
        WHITE, GRAY, BLACK = 0, 1, 2
        color = {n: WHITE for n in self._prereqs}

        def dfs(node: str) -> bool:
            color[node] = GRAY
            for nxt in self._prereqs.get(node, ()):
                if color[nxt] == GRAY:       # back-edge => cycle
                    return True
                if color[nxt] == WHITE and dfs(nxt):
                    return True
            color[node] = BLACK
            return False

        return any(color[n] == WHITE and dfs(n) for n in list(self._prereqs))

    def satisfied(self, job_id: str, succeeded: set[str]) -> bool:
        return self._prereqs.get(job_id, set()) <= succeeded


# --------------------------------------------------------------------------
# Scheduler: Facade + engine. Holds the registry, the ready-heap, drives ticks.
# --------------------------------------------------------------------------
class Scheduler:
    def __init__(self, clock: VirtualClock):
        self._clock = clock
        self._jobs: dict[str, Job] = {}
        self._graph = DependencyGraph()
        self._succeeded: set[str] = set()          # job ids that reached SUCCESS >=1
        self._listeners: list[JobStatusListener] = []
        self._seq = 0
        # Min-heap of (-priority, run_at, seq, job_id) over PENDING jobs whose
        # run_at may have arrived. Eligibility (deps) is re-checked on pop.
        self._heap: list[tuple[int, int, int, str]] = []

    # ---- wiring ----
    def add_listener(self, listener: JobStatusListener) -> None:
        self._listeners.append(listener)

    def _transition(self, job: Job, new: JobState) -> None:
        old = job.state
        job.state = new
        for l in self._listeners:
            l.on_transition(job.job_id, old, new, self._clock.now)

    # ---- submission ----
    def submit(self, job: Job) -> None:
        if job.job_id in self._jobs:
            raise ValueError(f"duplicate job id: {job.job_id}")
        # Validate the DAG first; if it cycles, nothing else mutates.
        self._graph.add(job.job_id, job.deps)
        self._seq += 1
        job.seq = self._seq
        self._jobs[job.job_id] = job
        self._push(job)

    def _push(self, job: Job) -> None:
        heapq.heappush(
            self._heap, (-job.priority, job.run_at, job.seq, job.job_id)
        )

    # ---- the engine ----
    def tick(self, now: int, max_concurrency: Optional[int] = None) -> list[str]:
        """Advance virtual time to `now`, run all due & eligible jobs in a
        priority-respecting topological order. Returns the ids that ran, in
        execution order. `max_concurrency` (live extension) caps runs per tick.

        Each iteration picks the single highest-priority job that is due AND has
        its dependencies satisfied. Running it may satisfy a blocked dependent,
        so we loop until nothing else is runnable — a fixed-point relaxation."""
        self._clock.advance_to(now)
        ran: list[str] = []
        while max_concurrency is None or len(ran) < max_concurrency:
            job = self._pop_next_runnable()
            if job is None:
                break
            ran.append(self._run(job))
        return ran

    def _pop_next_runnable(self) -> Optional[Job]:
        """Pop heap entries in (priority, run_at, seq) order and return the first
        that is due, current, and dependency-satisfied. Future / blocked entries
        are buffered and pushed back so they remain for later iterations/ticks."""
        buffer: list[tuple[int, int, int, str]] = []
        chosen: Optional[Job] = None
        while self._heap:
            neg_prio, run_at, seq, job_id = heapq.heappop(self._heap)
            job = self._jobs[job_id]
            # Drop stale entries: job already re-armed (new run_at/seq) or not PENDING.
            if job.state is not JobState.PENDING or run_at != job.run_at or seq != job.seq:
                continue
            if run_at > self._clock.now:
                buffer.append((neg_prio, run_at, seq, job_id))   # not due yet
                continue
            if not self._graph.satisfied(job_id, self._succeeded):
                buffer.append((neg_prio, run_at, seq, job_id))   # blocked by a dep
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
            self._on_success(job)
        else:
            self._on_failure(job)
        return job.job_id

    def _on_success(self, job: Job) -> None:
        job.runs += 1
        job.attempts = 0
        self._succeeded.add(job.job_id)
        self._transition(job, JobState.SUCCESS)
        if job.recurring:
            # Re-arm: schedule the next occurrence and go back to PENDING.
            job.run_at = self._clock.now + job.interval
            self._transition(job, JobState.PENDING)
            self._push(job)

    def _on_failure(self, job: Job) -> None:
        if job.retry_policy.should_retry(job.attempts):
            delay = job.retry_policy.backoff(job.attempts)
            job.run_at = self._clock.now + delay
            self._transition(job, JobState.PENDING)
            self._push(job)
        else:
            self._transition(job, JobState.FAILED)

    # ---- introspection ----
    def state_of(self, job_id: str) -> JobState:
        return self._jobs[job_id].state

    def runs_of(self, job_id: str) -> int:
        return self._jobs[job_id].runs


# --------------------------------------------------------------------------
# Demo: happy path + edge cases + one live extension, all with asserts.
# --------------------------------------------------------------------------
def main() -> None:
    print("=== Day 66: Job / Task Scheduler ===\n")

    clock = VirtualClock(start=0)
    scheduler = Scheduler(clock)
    log = TransitionLog()
    scheduler.add_listener(log)

    order: list[str] = []

    def make(name: str, ok: bool = True):
        def payload() -> bool:
            order.append(name)
            return ok
        return payload

    # --- Happy path: priority ordering among due jobs at the same run_at ---
    scheduler.submit(Job("low", run_at=5, payload=make("low"), priority=1))
    scheduler.submit(Job("high", run_at=5, payload=make("high"), priority=9))
    scheduler.submit(Job("mid", run_at=5, payload=make("mid"), priority=5))
    # A job in the future must not run yet.
    scheduler.submit(Job("future", run_at=100, payload=make("future")))

    ran = scheduler.tick(now=5)
    print(f"tick(5) ran: {ran}")
    assert ran == ["high", "mid", "low"], ran            # priority order
    assert order == ["high", "mid", "low"], order
    assert scheduler.state_of("future") is JobState.PENDING
    assert scheduler.state_of("high") is JobState.SUCCESS

    # --- Dependencies: DAG readiness (build -> test -> deploy) ---
    scheduler.submit(Job("build", run_at=10, payload=make("build")))
    scheduler.submit(Job("test", run_at=10, payload=make("test"),
                         deps=frozenset({"build"})))
    scheduler.submit(Job("deploy", run_at=10, payload=make("deploy"),
                         deps=frozenset({"test"}), priority=3))
    order.clear()
    ran = scheduler.tick(now=10)
    print(f"tick(10) ran: {ran}")
    # Even though deploy has higher priority, it can only run after its chain.
    assert ran == ["build", "test", "deploy"], ran
    assert scheduler.state_of("deploy") is JobState.SUCCESS

    # --- Cycle rejection ---
    cyc = Scheduler(VirtualClock())
    cyc.submit(Job("a", run_at=0, payload=make("a"), deps=frozenset({"b"})))
    try:
        cyc.submit(Job("b", run_at=0, payload=make("b"), deps=frozenset({"a"})))
        assert False, "cycle should have been rejected"
    except ValueError as e:
        print(f"cycle rejected: {e}")

    # --- Retry with a cap: fail twice then a terminal FAILED ---
    attempts_seen: list[int] = []

    def flaky() -> bool:
        attempts_seen.append(1)
        return False  # always fails

    scheduler.submit(Job("flaky", run_at=20, payload=flaky,
                         retry_policy=FixedRetry(max_attempts=3, delay=2)))
    scheduler.tick(now=20)                    # attempt 1, backoff -> run_at 22
    assert scheduler.state_of("flaky") is JobState.PENDING
    scheduler.tick(now=22)                    # attempt 2 -> run_at 24
    scheduler.tick(now=24)                    # attempt 3 -> cap reached
    print(f"flaky attempts: {len(attempts_seen)}, state: {scheduler.state_of('flaky').name}")
    assert len(attempts_seen) == 3, attempts_seen
    assert scheduler.state_of("flaky") is JobState.FAILED

    # --- Recurrence: a job re-arms itself every `interval` ---
    beats: list[int] = []
    scheduler.submit(Job("heartbeat", run_at=30, interval=10,
                         payload=lambda: (beats.append(clock.now) or True)))
    scheduler.tick(now=30)     # fires at 30, re-armed for 40
    scheduler.tick(now=45)     # fires at 40 (due), re-armed for 55
    scheduler.tick(now=60)     # fires at 55, re-armed for 70
    print(f"heartbeat fired at: {beats}")
    assert beats == [30, 45, 60], beats
    assert scheduler.runs_of("heartbeat") == 3

    # --- LIVE EXTENSION: max concurrency (cap runs per tick) ---
    lim = Scheduler(VirtualClock())
    fired: list[str] = []
    for i in range(5):
        lim.submit(Job(f"batch{i}", run_at=0, priority=10 - i,
                       payload=(lambda n: (lambda: (fired.append(n) or True)))(f"batch{i}")))
    first = lim.tick(now=0, max_concurrency=2)
    print(f"max_concurrency tick 1 ran: {first}")
    assert first == ["batch0", "batch1"], first     # top 2 by priority only
    rest = lim.tick(now=0, max_concurrency=2)
    assert rest == ["batch2", "batch3"], rest
    final = lim.tick(now=0)
    assert final == ["batch4"], final

    print("\nAll assertions passed.")

    # -----------------------------------------------------------------------
    # KEY TAKEAWAYS
    # -----------------------------------------------------------------------
    # 1. Inject the clock. A VirtualClock + tick(now) makes time an argument,
    #    so scheduling is deterministic and unit-testable — no sleep, no flake.
    # 2. A heap keyed by (-priority, run_at, seq) gives a total, stable order:
    #    priority first, then earliest, then FIFO. Negate for heapq's min-heap.
    # 3. Model the lifecycle as an explicit state machine; recurrence is just
    #    "re-arm to PENDING with run_at += interval" on success.
    # 4. Strategy (RetryPolicy) and Observer (listeners) keep the engine closed
    #    for modification: new backoff or new metric = new class, no core edits.
    # 5. Reject cycles at submit time with a DFS coloring; keep the graph a
    #    valid DAG as an invariant, not a runtime surprise.


if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: sched module — the stdlib event scheduler — the exact
#   abstraction you're rebuilding —
#   https://docs.python.org/3/library/sched.html
# - Python docs: heapq module — the min-heap that yields the next-to-run job
#   in O(log n) —
#   https://docs.python.org/3/library/heapq.html
# =============================================================================
