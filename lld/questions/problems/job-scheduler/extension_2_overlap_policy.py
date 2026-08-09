"""Extension 2 (Senior) — Self-overlap: arm at dispatch, then decide what to do.

The core scheduler cannot overlap a job with itself, and that is not a feature: a root job is
re-armed in `_reschedule_after_run`, i.e. **after its body returns**. So a sync job that takes
150s on a 60s interval never has two runs in flight — instead the missed slots reappear all at
once the moment it finishes, as a burst of back-to-back catch-up runs (or, past the misfire
threshold, as misfires). The scheduler cannot express "skip the slot, the previous one is still
going", which is the first thing operations asks for.

This extension moves the arming **to dispatch time**, before the body runs. That single ordering
change keeps the schedule on the trigger's grid, and it immediately creates the problem the core
did not have: the next firing can come due while the previous one is still executing. There is no
right default, so it becomes a per-job policy:

* `SKIP`   — drop the overlapping slot, record it as SKIPPED. Right for a cache refresh: a fresher
             run is starting anyway, and sixty queued refreshes help nobody.
* `QUEUE`  — hold the slot and release it when the in-flight run finishes. Right for a billing
             sweep: no slot may be lost, and latency is the acceptable cost.
* `ALLOW`  — run it concurrently. Right only for a body that is genuinely re-entrant.

The ordering that makes it work: **arm first, decide second.** If the policy check ran before the
arming, a skipped slot would break the chain and the job would never fire again — that is the bug
this file is really about, and `test_skip_does_not_kill_the_schedule` asserts against it.

Implemented as a subclass, not a decorator, and deliberately: the decision point is between
popping an entry and running it, which is `JobScheduler._execute`, a private method with no seam
in front of it. Two methods are overridden (`_execute`, `_reschedule_after_run`) and no core file
is touched. If you find yourself editing `run_pending`, note that the base class already calls
`_execute` outside the lock for you — that is the property the in-flight set has to survive.

Overlap is produced here by re-entering `run_pending()` from inside a job body, which is
deterministic and single-threaded. With a pool-backed `Executor` the overlap arrives on another
thread instead; the policy code is identical, because the in-flight table is guarded by the
scheduler's own lock either way.

Client contract delta: for a job with an overlap policy, the guarantee "a root job is re-armed
after it completes" becomes "a root job is re-armed when it is dispatched". Consequences the
caller must accept: a long body no longer pushes its own schedule later, `queue_depth` can now
include a firing of a job that is currently running, and an overlapping slot may be recorded as
SKIPPED without ever executing. `run_pending`'s at-most-once-per-(job, slot) guarantee is
unchanged — QUEUE re-pushes the *same* slot, so the idempotency log still owns that question.

    python3 problems/job-scheduler/extension_2_overlap_policy.py
"""
from __future__ import annotations

from enum import Enum

from solution import (
    FakeClock,
    IntervalTrigger,
    Job,
    JobScheduler,
    JobRun,
    RunStatus,
    _epoch,
    advance_to,
)


class OverlapPolicy(Enum):
    """What a firing does when the previous run of the same job is still in flight."""

    SKIP = "skip"        # drop this slot; a run is already happening
    QUEUE = "queue"      # keep the slot, release it when the in-flight run finishes
    ALLOW = "allow"      # run it anyway, concurrently


class OverlapAwareScheduler(JobScheduler):
    """A scheduler that arms the next firing at dispatch and applies a per-job overlap policy."""

    def __init__(self, clock, executor=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(clock, executor)
        self._policies: dict[str, OverlapPolicy] = {}
        self._in_flight: dict[str, int] = {}          # job_id -> concurrent runs right now
        self._deferred: dict[str, list] = {}          # job_id -> entries held by QUEUE
        self._armed_from: set[tuple[str, float]] = set()   # slots whose successor is on the heap
        self.peak_in_flight: dict[str, int] = {}
        self.overlaps_skipped = 0
        self.overlaps_queued = 0

    # -- registration -------------------------------------------------------
    def set_overlap_policy(self, job_id: str, policy: OverlapPolicy) -> None:
        with self._lock:
            self._job(job_id)                        # raises UnknownJobError, same as the core
            self._policies[job_id] = policy

    def in_flight(self, job_id: str) -> int:
        with self._lock:
            return self._in_flight.get(job_id, 0)

    # -- the two overridden seams ------------------------------------------
    def _execute(self, job: Job, entry) -> None:      # type: ignore[no-untyped-def]
        policy = self._policies.get(job.job_id)
        if policy is None:
            super()._execute(job, entry)             # unmanaged job: core behaviour, untouched
            return

        with self._lock:
            # Arm FIRST. A slot that is about to be skipped must still hand the schedule on,
            # or a single overlap silently retires the job forever.
            self._arm_successor(job, entry)
            running = self._in_flight.get(job.job_id, 0)
            if running and policy is OverlapPolicy.SKIP:
                self._record(job, entry, self._clock(), RunStatus.SKIPPED,
                             error=f"overlaps {running} in-flight run(s)")
                self.stats.skipped += 1
                self.overlaps_skipped += 1
                return
            if running and policy is OverlapPolicy.QUEUE:
                self._deferred.setdefault(job.job_id, []).append(entry)
                self.overlaps_queued += 1
                return
            depth = running + 1
            self._in_flight[job.job_id] = depth
            self.peak_in_flight[job.job_id] = max(self.peak_in_flight.get(job.job_id, 0), depth)

        try:
            super()._execute(job, entry)             # outside the lock, as the core promises
        finally:
            with self._lock:
                remaining = self._in_flight.get(job.job_id, 1) - 1
                if remaining:
                    self._in_flight[job.job_id] = remaining
                else:
                    self._in_flight.pop(job.job_id, None)
                    self._release_deferred(job.job_id)

    def _reschedule_after_run(self, job: Job, entry, now: float) -> None:  # type: ignore[no-untyped-def]
        # Already armed at dispatch? Then completion must not arm it a second time. The paused
        # and DEDUPLICATED paths in `run_pending` never reach `_execute`, so they fall through
        # to the core and keep re-arming exactly as documented.
        if (job.job_id, entry.scheduled_for) in self._armed_from:
            return
        super()._reschedule_after_run(job, entry, now)

    # -- helpers ------------------------------------------------------------
    def _arm_successor(self, job: Job, entry) -> None:  # type: ignore[no-untyped-def]
        key = (job.job_id, entry.scheduled_for)
        if key in self._armed_from or job.trigger is None:
            return
        self._armed_from.add(key)                    # keyed on the slot, so a QUEUE-deferred
        self._schedule_next(job, after=entry.scheduled_for)   # entry cannot arm twice

    def _release_deferred(self, job_id: str) -> None:
        held = self._deferred.pop(job_id, [])
        for entry in held:                           # oldest slot first: order is preserved
            entry.fire_at = self._clock()
            self._push(entry)


def _slots(runs: tuple[JobRun, ...], origin: float) -> list[tuple[int, int, str]]:
    """(slot, when it actually started, status) in seconds relative to the demo's origin."""
    return [(int(r.scheduled_for - origin), int(r.started_at - origin), r.status.value)
            for r in runs]


def build(policy: OverlapPolicy | None, origin: float, slow_for: float = 150.0):
    """One 60s-interval job whose first run takes `slow_for` seconds and pumps the loop meanwhile."""
    # A second before the grid, so the first firing lands exactly on `origin` and the printed
    # slot numbers are the grid itself.
    clock = FakeClock(origin - 1)
    scheduler = OverlapAwareScheduler(clock)
    started: list[int] = []

    def body() -> None:
        started.append(int(clock.now - origin))
        if len(started) == 1:                        # only the first run is slow
            clock.advance(slow_for)
            scheduler.run_pending()                  # the loop keeps ticking while we are inside

    scheduler.add_job(Job("sync", body, IntervalTrigger(60, start=origin),
                          misfire_threshold=10 ** 9))   # keep this demo about overlap, not misfire
    if policy is not None:
        scheduler.set_overlap_policy("sync", policy)
    return clock, scheduler, started


def main() -> None:
    origin = _epoch("2024-05-01 00:00")

    print("== Baseline: the core cannot overlap, so the slots arrive in a burst afterwards ==")
    clock, scheduler, started = build(None, origin)
    advance_to(scheduler, clock, origin + 400)
    # Armed only on completion: slot 60 is pushed at t=150 already late, and 60/120 then run
    # back to back the instant the slow run returns. Nothing was skipped and nothing overlapped.
    assert started == [0, 150, 150, 180, 240, 300, 360], started
    assert scheduler.peak_in_flight == {}, "no policy, so nothing is tracked"
    print(f"  started at {started}  (slots 60 and 120 both run at t=150)")

    print("== SKIP: the overlapping slots are dropped, on purpose and on the record ==")
    clock, scheduler, started = build(OverlapPolicy.SKIP, origin)
    advance_to(scheduler, clock, origin + 400)
    assert started == [0, 180, 240, 300, 360], started
    assert scheduler.overlaps_skipped == 2, scheduler.overlaps_skipped
    skipped = [r for r in scheduler.runs if r.status is RunStatus.SKIPPED]
    assert [int(r.scheduled_for - origin) for r in skipped] == [60, 120]
    assert skipped[0].error == "overlaps 1 in-flight run(s)", skipped[0].error
    assert scheduler.peak_in_flight["sync"] == 1, "SKIP must never let two runs overlap"
    print(f"  started at {started}, skipped slots "
          f"{[int(r.scheduled_for - origin) for r in skipped]}")

    # test_skip_does_not_kill_the_schedule: arming happens *before* the policy check, so the two
    # dropped slots still handed the chain on. Decide-then-arm would leave started == [0].
    assert started[1:] == [180, 240, 300, 360], "a skipped slot must still arm its successor"
    assert started[1] == 180, "and the schedule stays on the 60s grid, not 150+60"

    print("== QUEUE: no slot is lost; they run late, still labelled with their own slot ==")
    clock, scheduler, started = build(OverlapPolicy.QUEUE, origin)
    advance_to(scheduler, clock, origin + 400)
    assert started == [0, 150, 150, 180, 240, 300, 360], started
    assert scheduler.overlaps_queued == 2, scheduler.overlaps_queued
    ran = _slots(tuple(r for r in scheduler.runs if r.status is RunStatus.SUCCEEDED), origin)
    assert ran == [(0, 0, "succeeded"), (60, 150, "succeeded"), (120, 150, "succeeded"),
                   (180, 180, "succeeded"), (240, 240, "succeeded"),
                   (300, 300, "succeeded"), (360, 360, "succeeded")], ran
    assert scheduler.peak_in_flight["sync"] == 1, "QUEUE defers, it does not overlap"
    assert scheduler.stats.skipped == 0
    print(f"  (slot, started, status) = {ran[:3]} ...")

    print("== ALLOW: the runs genuinely overlap, and the peak proves it ==")
    clock, scheduler, started = build(OverlapPolicy.ALLOW, origin)
    advance_to(scheduler, clock, origin + 400)
    assert started == [0, 150, 150, 180, 240, 300, 360], started
    # Slots 60 and 120 ran *inside* the still-running slot-0 body: two frames deep, which is what
    # a pool-backed executor produces on two threads. SKIP and QUEUE both capped this at 1.
    assert scheduler.peak_in_flight["sync"] == 2, scheduler.peak_in_flight
    assert scheduler.in_flight("sync") == 0, "the in-flight table must drain, even on failure"
    print(f"  peak concurrent runs of 'sync' = {scheduler.peak_in_flight['sync']}")

    print("== The in-flight table drains through a raising body, or the job wedges forever ==")
    clock = FakeClock(origin)
    scheduler = OverlapAwareScheduler(clock)
    def boom() -> None:
        raise RuntimeError("job body exploded")
    scheduler.add_job(Job("flaky", boom, IntervalTrigger(60, start=origin), max_retries=0))
    scheduler.set_overlap_policy("flaky", OverlapPolicy.SKIP)
    advance_to(scheduler, clock, origin + 130)
    assert scheduler.in_flight("flaky") == 0, "a throwing body must still clear the in-flight mark"
    assert scheduler.stats.failed == 2, scheduler.stats.failed
    assert scheduler.overlaps_skipped == 0, "sequential failures are not overlaps"
    print(f"  2 failures, in-flight back to {scheduler.in_flight('flaky')}, "
          f"next firing still armed at t+{int(scheduler.next_fire_at() - origin)}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
