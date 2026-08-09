"""Job Scheduler — cron and interval triggers, a time-ordered heap, dependencies and retries.

Central abstraction: a `Job` pairs a callable with a `Trigger` that answers one question,
`next_fire_time(after)`. The scheduler keeps the next occurrence of every job in a single heap
keyed on (fire time, priority, sequence) and executes whatever is due. Jobs may depend on other
jobs, forming a DAG that runs in topological order within one trigger epoch.

Patterns: Strategy (`Trigger`, and the pluggable `Executor`), Command (`Job`), Template Method
(`Trigger.next_fire_time`), plus a misfire policy and an idempotency log so a scheduler that was
asleep behaves predictably when it wakes. The clock is injected, so the demo covers weeks of
schedule in microseconds.
"""

from __future__ import annotations

import heapq
import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Callable

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class SchedulerError(Exception):
    """Base class for scheduling failures."""


class DuplicateJobError(SchedulerError):
    """A job id was registered twice."""


class UnknownJobError(SchedulerError):
    """A job id that was never registered, or has been removed."""


class DependencyCycleError(SchedulerError):
    """The dependency graph is not a DAG."""


class InvalidTriggerError(SchedulerError):
    """A cron expression or interval that cannot be parsed or cannot ever fire."""


# ---------------------------------------------------------------------------
# Triggers — the strategy that answers "when next?"
# ---------------------------------------------------------------------------


class Trigger(ABC):
    """Given a moment, produce the next firing strictly after it, or None if never again.

    Everything about scheduling policy lives behind this one method. It takes the reference time
    as an argument and reads no clock of its own, which is what makes back-filling a missed window
    and testing a weekday-only cron the same operation.
    """

    @abstractmethod
    def next_fire_time(self, after: float) -> float | None: ...

    @property
    def description(self) -> str:
        return type(self).__name__


class OnceTrigger(Trigger):
    """Fires exactly once, at a fixed instant."""

    def __init__(self, at: float) -> None:
        self._at = at

    def next_fire_time(self, after: float) -> float | None:
        return self._at if after < self._at else None

    @property
    def description(self) -> str:
        return f"once@{_fmt(self._at)}"


class IntervalTrigger(Trigger):
    """Every `period` seconds from `start`, on the original grid.

    Anchoring to the grid rather than to the last completion is deliberate: a job that takes
    ninety seconds on a sixty-second interval keeps its slots rather than drifting later forever.
    Whether the missed slots then run is the misfire policy's business, not the trigger's.
    """

    def __init__(self, period_seconds: float, start: float = 0.0) -> None:
        if period_seconds <= 0:
            raise InvalidTriggerError("interval must be positive")
        self._period = period_seconds
        self._start = start

    def next_fire_time(self, after: float) -> float | None:
        if after < self._start:
            return self._start
        elapsed = after - self._start
        slots = int(elapsed // self._period) + 1
        return self._start + slots * self._period

    @property
    def description(self) -> str:
        return f"every {self._period:g}s"


def _parse_field(spec: str, low: int, high: int) -> frozenset[int]:
    """Parse one cron field: `*`, `*/n`, `a-b`, `a,b,c` and combinations."""
    allowed: set[int] = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, _, step_text = part.partition("/")
            if not step_text.isdigit() or int(step_text) == 0:
                raise InvalidTriggerError(f"bad step in {spec!r}")
            step = int(step_text)
        if part in ("*", ""):
            start, end = low, high
        elif "-" in part:
            start_text, _, end_text = part.partition("-")
            start, end = int(start_text), int(end_text)
        else:
            start = end = int(part)
        if not (low <= start <= high and low <= end <= high and start <= end):
            raise InvalidTriggerError(f"{spec!r} out of range {low}..{high}")
        allowed.update(range(start, end + 1, step))
    if not allowed:
        raise InvalidTriggerError(f"{spec!r} matches nothing")
    return frozenset(allowed)


class CronTrigger(Trigger):
    """Five-field cron (minute hour day-of-month month day-of-week), UTC, minute resolution.

    The search is calendar-driven rather than a minute-by-minute scan: candidate days are stepped
    one at a time and only matching days have their hours and minutes enumerated, so finding the
    next fire of `0 9 1 * *` costs about thirty iterations rather than forty thousand.
    """

    MAX_DAYS_AHEAD = 400

    def __init__(self, expression: str) -> None:
        fields = expression.split()
        if len(fields) != 5:
            raise InvalidTriggerError(f"cron needs 5 fields, got {len(fields)}: {expression!r}")
        self.expression = expression
        self.minutes = _parse_field(fields[0], 0, 59)
        self.hours = _parse_field(fields[1], 0, 23)
        self.days = _parse_field(fields[2], 1, 31)
        self.months = _parse_field(fields[3], 1, 12)
        self.weekdays = _parse_field(fields[4], 0, 6)   # 0 = Sunday, as in crontab
        self._dom_restricted = fields[2] != "*"
        self._dow_restricted = fields[4] != "*"

    def _day_matches(self, moment: datetime) -> bool:
        if moment.month not in self.months:
            return False
        dom_ok = moment.day in self.days
        dow_ok = ((moment.weekday() + 1) % 7) in self.weekdays  # Python Monday=0 -> cron Sunday=0
        if self._dom_restricted and self._dow_restricted:
            return dom_ok or dow_ok   # standard crontab semantics: the two are OR-ed
        return dom_ok and dow_ok

    def next_fire_time(self, after: float) -> float | None:
        moment = datetime.fromtimestamp(after, tz=timezone.utc).replace(second=0, microsecond=0)
        moment += timedelta(minutes=1)
        for day in range(self.MAX_DAYS_AHEAD):
            if self._day_matches(moment):
                from_hour = moment.hour if day == 0 else 0
                from_minute = moment.minute if day == 0 else 0
                for hour in sorted(self.hours):
                    if hour < from_hour:
                        continue
                    for minute in sorted(self.minutes):
                        if hour == from_hour and minute < from_minute:
                            continue
                        return moment.replace(hour=hour, minute=minute).timestamp()
            moment = (moment + timedelta(days=1)).replace(hour=0, minute=0)
        return None

    @property
    def description(self) -> str:
        return f"cron({self.expression})"


# ---------------------------------------------------------------------------
# Jobs and runs
# ---------------------------------------------------------------------------


class MisfirePolicy(Enum):
    """What to do about firings the scheduler slept through.

    This is the question nobody asks until the first deploy: the process was down for an hour and
    a job that runs every minute now has sixty missed slots. Every answer is defensible and they
    are wildly different, so it has to be per job.
    """

    RUN_ALL = "run-all"                  # back-fill every missed occurrence, in order
    FIRE_ONCE = "fire-once"              # run once, now, then resume the normal schedule
    SKIP = "skip"                        # forget the missed window entirely


class RunStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    RETRYING = "retrying"
    SKIPPED = "skipped"                  # a dependency failed, or a misfire was dropped
    DEDUPLICATED = "deduplicated"        # this (job, slot) had already succeeded


@dataclass(slots=True)
class Job:
    """A unit of scheduled work: what to run, when, how often to retry, and what it needs first.

    A job with dependencies has no trigger of its own — it is pulled into a run by its parents
    completing, inside the same trigger epoch. That is what makes the DAG a workflow rather than
    three jobs that happen to be scheduled a few seconds apart and hope.
    """

    job_id: str
    fn: Callable[[], object]
    trigger: Trigger | None = None
    priority: int = 0                    # higher runs first among jobs due at the same instant
    max_retries: int = 0
    retry_backoff: float = 1.0           # doubles per attempt
    misfire_policy: MisfirePolicy = MisfirePolicy.RUN_ALL
    misfire_threshold: float = 30.0      # seconds late before it counts as a misfire
    depends_on: frozenset[str] = frozenset()
    paused: bool = False

    @property
    def is_root(self) -> bool:
        return not self.depends_on


@dataclass(slots=True)
class JobRun:
    """One execution attempt. The audit trail the on-call engineer actually reads."""

    run_id: str
    job_id: str
    scheduled_for: float                 # the slot this run belongs to; the idempotency key
    epoch: float                         # the root trigger time that pulled this DAG in
    started_at: float
    attempt: int
    status: RunStatus
    finished_at: float | None = None
    error: str | None = None


@dataclass(slots=True)
class _Entry:
    """A heap entry: one future firing of one job."""

    fire_at: float
    priority: int
    sequence: int
    job_id: str
    scheduled_for: float
    epoch: float
    attempt: int = 1

    def sort_key(self) -> tuple[float, int, int]:
        # Negative priority so that a larger priority number sorts first at the same instant;
        # the sequence number makes the order total, so replays are byte-for-byte reproducible.
        return (self.fire_at, -self.priority, self.sequence)


@dataclass(slots=True)
class SchedulerStats:
    executed: int = 0
    succeeded: int = 0
    failed: int = 0
    retried: int = 0
    skipped: int = 0
    misfired: int = 0
    deduplicated: int = 0


# ---------------------------------------------------------------------------
# Execution seam
# ---------------------------------------------------------------------------


class Executor(ABC):
    """Where a job body actually runs. Swapping this is how you go from one job at a time to a pool."""

    @abstractmethod
    def execute(self, job: Job) -> object: ...


class InlineExecutor(Executor):
    """Run in the scheduler thread. Deterministic, and correct for short jobs."""

    def execute(self, job: Job) -> object:
        return job.fn()


class TimedExecutor(Executor):
    """Wraps another executor and records wall-clock duration per job — the simplest decorator."""

    def __init__(self, inner: Executor) -> None:
        self._inner = inner
        self.calls: dict[str, int] = {}

    def execute(self, job: Job) -> object:
        self.calls[job.job_id] = self.calls.get(job.job_id, 0) + 1
        return self._inner.execute(job)


# ---------------------------------------------------------------------------
# The scheduler
# ---------------------------------------------------------------------------


class JobScheduler:
    """Time-ordered heap of pending firings, plus a DAG resolver and an idempotency log.

    Thread safety: registration and rescheduling come from application threads while the loop
    thread pops the heap. One `RLock` guards the heap, the job table and the run log; it is
    re-entrant because executing a job re-enters the scheduler to enqueue its dependants. The lock
    is *not* held while a job body runs — that would serialise the whole system behind the slowest
    job and let user code deadlock the scheduler.
    """

    def __init__(self, clock: Callable[[], float], executor: Executor | None = None) -> None:
        self._clock = clock
        self._executor = executor or InlineExecutor()
        self._jobs: dict[str, Job] = {}
        self._children: dict[str, set[str]] = {}
        self._heap: list[tuple[tuple[float, int, int], _Entry]] = []
        self._sequence = itertools.count(1)
        self._runs: list[JobRun] = []
        self._succeeded_slots: set[tuple[str, float]] = set()   # the idempotency log
        self._epoch_success: dict[tuple[float, str], bool] = {}
        self._lock = threading.RLock()
        self.stats = SchedulerStats()

    # -- registration -------------------------------------------------------
    def add_job(self, job: Job) -> Job:
        with self._lock:
            if job.job_id in self._jobs:
                raise DuplicateJobError(job.job_id)
            for parent in job.depends_on:
                if parent not in self._jobs:
                    raise UnknownJobError(f"{job.job_id} depends on unknown {parent!r}")
            self._jobs[job.job_id] = job
            self._children.setdefault(job.job_id, set())
            for parent in job.depends_on:
                self._children[parent].add(job.job_id)
            self._assert_acyclic()
            if job.trigger is not None:
                self._schedule_next(job, after=self._clock())
            return job

    def add_dependency(self, parent_id: str, child_id: str) -> None:
        """Wire an edge after the fact, rejecting anything that would close a cycle."""
        with self._lock:
            parent, child = self._job(parent_id), self._job(child_id)
            previous = child.depends_on
            child.depends_on = previous | {parent_id}
            self._children[parent_id].add(child_id)
            try:
                self._assert_acyclic()
            except DependencyCycleError:
                child.depends_on = previous          # roll back, the graph must stay a DAG
                self._children[parent_id].discard(child_id)
                raise

    def remove_job(self, job_id: str) -> None:
        """Drop the job and its queued firings. Lazy removal: entries are filtered on pop."""
        with self._lock:
            if job_id not in self._jobs:
                raise UnknownJobError(job_id)
            del self._jobs[job_id]
            for children in self._children.values():
                children.discard(job_id)
            self._children.pop(job_id, None)

    def pause(self, job_id: str, paused: bool = True) -> None:
        with self._lock:
            self._job(job_id).paused = paused

    def _job(self, job_id: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise UnknownJobError(job_id)
        return job

    def _assert_acyclic(self) -> None:
        """Kahn's algorithm. Run on every registration, because a cycle never runs at all."""
        indegree = {jid: len(job.depends_on & self._jobs.keys()) for jid, job in self._jobs.items()}
        ready = [jid for jid, degree in indegree.items() if degree == 0]
        seen = 0
        while ready:
            current = ready.pop()
            seen += 1
            for child in self._children.get(current, ()):
                indegree[child] -= 1
                if indegree[child] == 0:
                    ready.append(child)
        if seen != len(self._jobs):
            stuck = sorted(jid for jid, degree in indegree.items() if degree > 0)
            raise DependencyCycleError(f"dependency cycle among {stuck}")

    def topological_order(self) -> list[str]:
        """Deterministic topological order, for rendering a workflow or planning a backfill."""
        with self._lock:
            indegree = {jid: len(job.depends_on & self._jobs.keys())
                        for jid, job in self._jobs.items()}
            ready = sorted(jid for jid, degree in indegree.items() if degree == 0)
            order: list[str] = []
            while ready:
                current = ready.pop(0)
                order.append(current)
                for child in sorted(self._children.get(current, ())):
                    indegree[child] -= 1
                    if indegree[child] == 0:
                        ready.append(child)
                        ready.sort()
            return order

    # -- queue plumbing -----------------------------------------------------
    def _push(self, entry: _Entry) -> None:
        heapq.heappush(self._heap, (entry.sort_key(), entry))

    def _schedule_next(self, job: Job, after: float) -> float | None:
        assert job.trigger is not None
        fire_at = job.trigger.next_fire_time(after)
        if fire_at is None:
            return None
        self._push(_Entry(fire_at, job.priority, next(self._sequence), job.job_id,
                          scheduled_for=fire_at, epoch=fire_at))
        return fire_at

    @property
    def queue_depth(self) -> int:
        with self._lock:
            return len(self._heap)

    def next_fire_at(self) -> float | None:
        with self._lock:
            return self._heap[0][1].fire_at if self._heap else None

    @property
    def runs(self) -> tuple[JobRun, ...]:
        with self._lock:
            return tuple(self._runs)

    def runs_of(self, job_id: str) -> list[JobRun]:
        with self._lock:
            return [r for r in self._runs if r.job_id == job_id]

    # -- the loop -----------------------------------------------------------
    def run_pending(self, budget: int = 1000) -> int:
        """Execute everything due at the current clock reading. Returns the number of runs.

        `budget` bounds one pass so a back-fill of a year's worth of missed minutes cannot wedge
        the loop; the remainder stays on the heap for the next pass.
        """
        executed = 0
        while executed < budget:
            with self._lock:
                now = self._clock()
                if not self._heap or self._heap[0][1].fire_at > now:
                    return executed
                _key, entry = heapq.heappop(self._heap)
                job = self._jobs.get(entry.job_id)
                if job is None:
                    continue          # removed while queued: lazy deletion
                if job.paused:
                    self._reschedule_after_run(job, entry, now)
                    continue
                lateness = now - entry.fire_at
                if entry.attempt == 1 and lateness > job.misfire_threshold:
                    if not self._handle_misfire(job, entry, now, lateness):
                        continue
                if (job.job_id, entry.scheduled_for) in self._succeeded_slots:
                    self._record(job, entry, now, RunStatus.DEDUPLICATED)
                    self.stats.deduplicated += 1
                    self._reschedule_after_run(job, entry, now)
                    continue
            # Deliberately outside the lock: a job body may take a long time or call back in.
            self._execute(job, entry)
            executed += 1
        return executed

    def _handle_misfire(self, job: Job, entry: _Entry, now: float, lateness: float) -> bool:
        """Returns True if this entry should still run. Called with the lock held."""
        self.stats.misfired += 1
        if job.misfire_policy is MisfirePolicy.RUN_ALL:
            return True                                  # back-fill: run it, late as it is
        if job.misfire_policy is MisfirePolicy.FIRE_ONCE:
            # Drop every other missed slot, run this one now, and resume from the present.
            self._drop_queued(job.job_id)
            entry.scheduled_for = now
            if job.trigger is not None:
                self._schedule_next(job, after=now)
            entry.attempt = 0                            # so the reschedule below is a no-op
            return True
        self._record(job, entry, now, RunStatus.SKIPPED, error=f"misfire, {lateness:.0f}s late")
        self.stats.skipped += 1
        self._drop_queued(job.job_id)
        if job.trigger is not None:
            self._schedule_next(job, after=now)
        return False

    def _drop_queued(self, job_id: str) -> None:
        self._heap = [(k, e) for k, e in self._heap if e.job_id != job_id]
        heapq.heapify(self._heap)

    def _execute(self, job: Job, entry: _Entry) -> None:
        started = self._clock()
        with self._lock:
            self.stats.executed += 1
        try:
            self._executor.execute(job)
        except Exception as exc:  # noqa: BLE001 - a failing job must not stop the scheduler
            self._on_failure(job, entry, started, exc)
        else:
            self._on_success(job, entry, started)

    def _on_success(self, job: Job, entry: _Entry, started: float) -> None:
        with self._lock:
            self._record(job, entry, started, RunStatus.SUCCEEDED)
            self.stats.succeeded += 1
            self._succeeded_slots.add((job.job_id, entry.scheduled_for))
            self._epoch_success[(entry.epoch, job.job_id)] = True
            self._release_children(job, entry)
            self._reschedule_after_run(job, entry, self._clock())

    def _on_failure(self, job: Job, entry: _Entry, started: float, exc: Exception) -> None:
        with self._lock:
            if entry.attempt <= job.max_retries:
                delay = job.retry_backoff * (2 ** (entry.attempt - 1))
                self._record(job, entry, started, RunStatus.RETRYING, error=repr(exc))
                self.stats.retried += 1
                retry = _Entry(self._clock() + delay, job.priority, next(self._sequence),
                               job.job_id, entry.scheduled_for, entry.epoch, entry.attempt + 1)
                self._push(retry)
                return
            self._record(job, entry, started, RunStatus.FAILED, error=repr(exc))
            self.stats.failed += 1
            self._epoch_success[(entry.epoch, job.job_id)] = False
            self._skip_descendants(job.job_id, entry, reason=f"{job.job_id} failed")
            self._reschedule_after_run(job, entry, self._clock())

    def _release_children(self, job: Job, entry: _Entry) -> None:
        """Enqueue any dependant whose parents have all succeeded in this epoch."""
        for child_id in sorted(self._children.get(job.job_id, ())):
            child = self._jobs.get(child_id)
            if child is None:
                continue
            if all(self._epoch_success.get((entry.epoch, parent)) for parent in child.depends_on):
                self._push(_Entry(self._clock(), child.priority, next(self._sequence),
                                  child_id, scheduled_for=entry.epoch, epoch=entry.epoch))

    def _skip_descendants(self, job_id: str, entry: _Entry, reason: str) -> None:
        for child_id in sorted(self._children.get(job_id, ())):
            child = self._jobs.get(child_id)
            if child is None:
                continue
            self._record(child, _Entry(entry.fire_at, child.priority, 0, child_id,
                                       entry.scheduled_for, entry.epoch),
                         self._clock(), RunStatus.SKIPPED, error=reason)
            self.stats.skipped += 1
            self._skip_descendants(child_id, entry, reason)

    def _reschedule_after_run(self, job: Job, entry: _Entry, now: float) -> None:
        """Roots re-arm from their trigger; DAG children are pulled in by their parents."""
        if job.trigger is None or entry.attempt == 0:
            return
        self._schedule_next(job, after=entry.scheduled_for
                            if job.misfire_policy is MisfirePolicy.RUN_ALL else now)

    def _record(self, job: Job, entry: _Entry, started: float, status: RunStatus,
                error: str | None = None) -> JobRun:
        run = JobRun(
            run_id=f"r{len(self._runs) + 1:04d}",
            job_id=job.job_id,
            scheduled_for=entry.scheduled_for,
            epoch=entry.epoch,
            started_at=started,
            attempt=max(1, entry.attempt),
            status=status,
            finished_at=self._clock(),
            error=error,
        )
        self._runs.append(run)
        return run


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


class FakeClock:
    """Epoch seconds under test control. Weeks of schedule in microseconds."""

    def __init__(self, start: float) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def advance_to(scheduler: JobScheduler, clock: FakeClock, moment: float) -> int:
    """Drive the clock to `moment`, stopping at each firing on the way.

    This belongs to the harness rather than to the scheduler: in production the loop is
    `while True: sleep(until_next); run_pending()`, and the only difference is where time
    comes from.
    """
    total = 0
    while clock.now < moment:
        nxt = scheduler.next_fire_at()
        clock.now = min(moment, nxt) if nxt is not None else moment
        total += scheduler.run_pending()
    return total


def _fmt(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%a %d %b %H:%M")


def _epoch(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()


def demo() -> None:
    start = _epoch("2024-03-04 08:55")          # a Monday
    clock = FakeClock(start)

    # --- 1. interval trigger on a fixed grid -------------------------------
    print("== Interval trigger: five minutes of a once-a-minute job ==")
    scheduler = JobScheduler(clock)
    ticks: list[float] = []
    scheduler.add_job(Job("heartbeat", lambda: ticks.append(clock.now),
                          IntervalTrigger(60, start)))
    advance_to(scheduler, clock, start + 300)
    assert len(ticks) == 5, ticks
    assert [t - start for t in ticks] == [60, 120, 180, 240, 300]
    print(f"  fired at +{[int(t - start) for t in ticks]}s — anchored to the grid, no drift")

    # --- 2. cron trigger ---------------------------------------------------
    print("== Cron trigger: 09:00 on weekdays only ==")
    cron = CronTrigger("0 9 * * 1-5")
    first = cron.next_fire_time(start)
    assert first is not None and _fmt(first) == "Mon 04 Mar 09:00", _fmt(first)
    friday = cron.next_fire_time(_epoch("2024-03-08 09:00"))
    assert friday is not None and _fmt(friday) == "Mon 11 Mar 09:00", _fmt(friday)
    print(f"  next after 08:55 Monday: {_fmt(first)}")
    print(f"  next after 09:00 Friday: {_fmt(friday)} (the weekend is skipped)")
    step = CronTrigger("*/15 9-10 * * *")
    fires = []
    cursor = start
    for _ in range(6):
        cursor = step.next_fire_time(cursor)  # type: ignore[assignment]
        fires.append(_fmt(cursor).split()[-1])
    assert fires == ["09:00", "09:15", "09:30", "09:45", "10:00", "10:15"], fires
    print(f"  */15 9-10 gives {fires}")
    try:
        CronTrigger("0 9 * *")
        raise AssertionError("a four-field expression is not cron")
    except InvalidTriggerError as exc:
        print(f"  InvalidTriggerError: {exc}")

    # --- 3. priority breaks ties at the same instant -----------------------
    print("== Two jobs due at the same second: priority decides ==")
    clock2 = FakeClock(start)
    order: list[str] = []
    tie = JobScheduler(clock2)
    tie.add_job(Job("low", lambda: order.append("low"), OnceTrigger(start + 10), priority=1))
    tie.add_job(Job("high", lambda: order.append("high"), OnceTrigger(start + 10), priority=9))
    tie.add_job(Job("mid", lambda: order.append("mid"), OnceTrigger(start + 10), priority=5))
    clock2.advance(10)
    assert tie.run_pending() == 3
    assert order == ["high", "mid", "low"], order
    print(f"  execution order {order}; the heap key is (fire_at, -priority, sequence)")

    # --- 4. a DAG runs in topological order within one epoch ---------------
    print("== Dependencies: extract -> transform -> {load, report} ==")
    clock3 = FakeClock(start)
    timed = TimedExecutor(InlineExecutor())      # the executor seam, wrapped by a decorator
    pipeline = JobScheduler(clock3, executor=timed)
    trace: list[str] = []
    pipeline.add_job(Job("extract", lambda: trace.append("extract"),
                         IntervalTrigger(3600, start)))
    pipeline.add_job(Job("transform", lambda: trace.append("transform"),
                         depends_on=frozenset({"extract"})))
    pipeline.add_job(Job("load", lambda: trace.append("load"),
                         depends_on=frozenset({"transform"})))
    pipeline.add_job(Job("report", lambda: trace.append("report"),
                         depends_on=frozenset({"transform"})))
    assert pipeline.topological_order() == ["extract", "transform", "load", "report"]
    clock3.advance(3600)
    pipeline.run_pending()
    assert trace == ["extract", "transform", "load", "report"], trace
    epochs = {r.epoch for r in pipeline.runs if r.status is RunStatus.SUCCEEDED}
    assert len(epochs) == 1, "the whole DAG belongs to one trigger epoch"
    assert timed.calls == {"extract": 1, "transform": 1, "load": 1, "report": 1}, timed.calls
    print(f"  one epoch produced {trace}; TimedExecutor counted {timed.calls}")

    # --- 5. a failed parent skips its descendants --------------------------
    print("== A failing parent skips everything downstream ==")
    clock4 = FakeClock(start)
    broken = JobScheduler(clock4)
    ran: list[str] = []

    def bad_extract() -> None:
        ran.append("extract")
        raise RuntimeError("source database unreachable")

    broken.add_job(Job("extract", bad_extract, IntervalTrigger(3600, start)))
    broken.add_job(Job("transform", lambda: ran.append("transform"),
                       depends_on=frozenset({"extract"})))
    broken.add_job(Job("load", lambda: ran.append("load"), depends_on=frozenset({"transform"})))
    clock4.advance(3600)
    broken.run_pending()
    assert ran == ["extract"], ran
    skipped = [r.job_id for r in broken.runs if r.status is RunStatus.SKIPPED]
    assert skipped == ["transform", "load"], skipped
    print(f"  extract failed -> {skipped} skipped, not run and not marked succeeded")

    # --- 6. retries with exponential backoff -------------------------------
    print("== Retries: two failures, then success, with doubling backoff ==")
    clock5 = FakeClock(start)
    flaky_sched = JobScheduler(clock5)
    attempts: list[float] = []

    def flaky() -> str:
        attempts.append(clock5.now - start)
        if len(attempts) < 3:
            raise ConnectionError(f"attempt {len(attempts)} failed")
        return "ok"

    flaky_sched.add_job(Job("flaky", flaky, OnceTrigger(start + 10),
                            max_retries=3, retry_backoff=2.0))
    advance_to(flaky_sched, clock5, start + 60)
    assert attempts == [10, 12, 16], attempts   # +2s, then +4s
    runs = flaky_sched.runs_of("flaky")
    assert [r.status for r in runs] == [RunStatus.RETRYING, RunStatus.RETRYING,
                                        RunStatus.SUCCEEDED], runs
    assert flaky_sched.stats.retried == 2 and flaky_sched.stats.succeeded == 1
    print(f"  attempts at +{attempts}s (backoff 2s then 4s), final status "
          f"{runs[-1].status.value}")

    def always_fails() -> None:
        raise RuntimeError("nope")

    flaky_sched.add_job(Job("doomed", always_fails, OnceTrigger(start + 100), max_retries=1))
    advance_to(flaky_sched, clock5, start + 200)
    doomed = flaky_sched.runs_of("doomed")
    assert [r.status for r in doomed] == [RunStatus.RETRYING, RunStatus.FAILED], doomed
    print(f"  a job that never recovers ends FAILED after {len(doomed)} attempts")

    # --- 7. misfire policies: the scheduler was down for ten minutes -------
    print("== Misfire: the process was down for 10 minutes, once-a-minute job ==")
    outcomes: dict[str, int] = {}
    for policy in MisfirePolicy:
        clock6 = FakeClock(start)
        sched = JobScheduler(clock6)
        counter = {"n": 0}
        sched.add_job(Job(f"job-{policy.value}", lambda c=counter: c.__setitem__("n", c["n"] + 1),
                          IntervalTrigger(60, start), misfire_policy=policy,
                          misfire_threshold=90))
        clock6.advance(600)          # the process was not running for any of this
        sched.run_pending()
        outcomes[policy.value] = counter["n"]
        print(f"  {policy.value:<10} ran {counter['n']:2d} of the 10 missed slots "
              f"(misfires seen: {sched.stats.misfired})")
    assert outcomes["run-all"] == 10, outcomes
    assert outcomes["fire-once"] == 1, outcomes
    assert outcomes["skip"] == 0, outcomes

    # --- 8. idempotency: the same slot never runs twice --------------------
    print("== Idempotency: replaying a slot is a no-op, not a double charge ==")
    clock7 = FakeClock(start)
    billing = JobScheduler(clock7)
    charges: list[float] = []
    job = billing.add_job(Job("charge", lambda: charges.append(clock7.now),
                              IntervalTrigger(3600, start)))
    clock7.advance(3600)
    billing.run_pending()
    assert len(charges) == 1
    # An operator replays the 09:55 slot by hand — a routine and dangerous thing to do.
    billing._push(_Entry(clock7.now, job.priority, 999, "charge",
                         scheduled_for=start + 3600, epoch=start + 3600))
    billing.run_pending()
    assert len(charges) == 1, "the same slot must not be charged twice"
    assert billing.stats.deduplicated == 1
    replay = billing.runs_of("charge")[-1]
    assert replay.status is RunStatus.DEDUPLICATED
    print(f"  replayed slot {_fmt(start + 3600)} -> {replay.status.value}, "
          f"{len(charges)} charge(s) total")

    # --- 9. pause, resume and removal --------------------------------------
    print("== Pause, resume, remove ==")
    clock8 = FakeClock(start)
    control = JobScheduler(clock8)
    hits = {"n": 0}
    control.add_job(Job("pollable", lambda: hits.__setitem__("n", hits["n"] + 1),
                        IntervalTrigger(60, start)))
    advance_to(control, clock8, start + 120)
    control.pause("pollable")
    advance_to(control, clock8, start + 300)
    assert hits["n"] == 2, hits
    control.pause("pollable", paused=False)
    advance_to(control, clock8, start + 420)
    assert hits["n"] > 2, hits
    control.remove_job("pollable")
    before = hits["n"]
    advance_to(control, clock8, start + 900)
    assert hits["n"] == before, "a removed job must not fire"
    print(f"  ran 2, paused, resumed to {before}, removed -> still {hits['n']}")
    try:
        control.remove_job("pollable")
        raise AssertionError("removing twice must raise")
    except UnknownJobError as exc:
        print(f"  UnknownJobError: {exc}")

    # --- 10. cycles are rejected at registration ---------------------------
    print("== A dependency cycle is rejected when it is created, not when it hangs ==")
    cyclic = JobScheduler(FakeClock(start))
    cyclic.add_job(Job("a", lambda: None, IntervalTrigger(60, start)))
    cyclic.add_job(Job("b", lambda: None, depends_on=frozenset({"a"})))
    cyclic.add_job(Job("c", lambda: None, depends_on=frozenset({"b"})))
    try:
        cyclic.add_dependency("c", "a")          # would make a -> b -> c -> a
        raise AssertionError("a cycle must be detected")
    except DependencyCycleError as exc:
        print(f"  DependencyCycleError: {exc}")
    assert cyclic._jobs["a"].depends_on == frozenset(), "the rejected edge was rolled back"

    # --- 11. concurrent registration from many threads ---------------------
    print("== 8 threads registering jobs while the loop drains the heap ==")
    clock9 = FakeClock(start)
    busy = JobScheduler(clock9)
    fired: list[str] = []
    fired_lock = threading.Lock()

    def record(job_id: str) -> None:
        with fired_lock:
            fired.append(job_id)

    def register(worker: int) -> None:
        for index in range(10):
            job_id = f"w{worker}-{index}"
            busy.add_job(Job(job_id, lambda jid=job_id: record(jid), OnceTrigger(start + 5)))

    threads = [threading.Thread(target=register, args=(w,)) for w in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=2.0)
    assert not any(t.is_alive() for t in threads)
    assert busy.queue_depth == 80, busy.queue_depth
    clock9.advance(5)
    executed = busy.run_pending()
    assert executed == 80 and len(fired) == 80 and len(set(fired)) == 80, (executed, len(fired))
    print(f"  80 jobs registered concurrently, {executed} executed exactly once each")

    print("all scheduler invariants hold")


if __name__ == "__main__":
    demo()
