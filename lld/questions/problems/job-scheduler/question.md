# Job Scheduler

> Cron and interval triggers, one heap ordered by time and priority, a DAG, retries, and an answer
> for the hour the process was down.

**Archetype:** Resource Allocation & Scheduling · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/job-scheduler)

## Problem


You are building the thing that runs background work on a schedule: nightly reports, a
five-minute health check, an hourly billing sweep, an ETL pipeline whose three stages must run in
order. Users register a job with a schedule — "every sixty seconds", "09:00 on weekdays" — and the
scheduler is responsible for running it at the right times, in the right order, exactly as often
as it should.

The naive version is a loop, a list of jobs and a comparison against the current time, and it is
wrong in four specific ways that an interviewer will walk you through. It scans every job on every
tick instead of keeping the next firing in a heap. It has no answer for a job that fails, so
failure means "nothing happened and nobody knows". It has no answer for jobs that must run in
sequence, so people encode dependencies by scheduling stage two five minutes after stage one and
hoping. And it has no answer for the case that defines a real scheduler: the process was down for
an hour, sixty firings were missed, and *what should happen now* is a policy decision that
different jobs answer differently — back-fill all sixty, run once, or forget them.

The shape that falls out is: a `Trigger` interface with one method, `next_fire_time(after)`, so
cron and interval and one-shot are interchangeable and testable; a heap keyed on
`(fire time, priority, sequence)` so the loop sleeps until the next firing rather than polling; a
dependency graph resolved at completion time so a workflow is one epoch rather than three hopeful
schedules; and an execution log keyed by `(job, slot)` so replaying a slot is a no-op rather than a
second invoice. And, throughout, an injected clock — because a scheduler you can only test in real
time is a scheduler you cannot test.

## Requirements


### Functional

1. Register jobs with interval, cron or one-shot triggers, all behind one interface.
2. Parse five-field cron expressions with `*`, `*/n`, ranges and lists, at minute resolution, and
   compute the next firing after any instant.
3. Keep pending firings in a time-ordered priority queue; among jobs due at the same instant, run
   higher priority first, with a total, reproducible order.
4. Express dependencies as a DAG: a job with parents runs only after all of them succeed, inside
   the same trigger epoch, and cycles are rejected when the edge is created.
5. Skip every descendant of a job that fails, and record the skip rather than losing it.
6. Retry failed jobs up to a configured count with exponential backoff, recording each attempt.
7. Apply a per-job misfire policy — back-fill everything, fire once, or skip — for firings missed
   while the scheduler was not running.
8. Execute each `(job, slot)` pair at most once, so a manual replay or a duplicated queue entry
   does not double-charge anybody.
9. Pause, resume and remove jobs, and expose a run history with status, attempt and error.

### Non-functional

Picking the next job must be O(log n), not O(jobs), because the loop runs constantly and most jobs
are not due. Determinism is a hard requirement: identical registrations and an identical clock
produce an identical run log, which is what makes a scheduling bug reproducible. Jobs run outside
the scheduler's lock, so a slow job delays its own schedule and nothing else's. A back-fill of a
long outage must be bounded per pass so the loop cannot be wedged by one job's history. The whole
demo runs in milliseconds while covering days of schedule, which is the practical test of whether
the clock is really injected.

### Out of scope

Distributed scheduling with leader election, which is the real problem behind "exactly once" across
a fleet — here the idempotency log is in memory and single-process. Persistence, so nothing
survives a restart; a production scheduler stores the job table and the execution log. Time zones
and daylight saving, which is where cron implementations actually get hard (an 02:30 job on the
spring-forward night runs zero times or twice). Job execution isolation, resource limits and
per-task timeouts. Calendars and business-day arithmetic. Streaming or event-driven triggers,
though `Trigger` is the seam where they would go.

## Client contract


Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

`JobScheduler` is the object you drive. `Job`, `JobRun`, the trigger you attach and the two policy
enums cross the boundary as values. The heap, the child index and the idempotency log are behind
the line.

### `add_job(job: Job) -> Job`
Register and arm.

- **Caller must** supply a unique id, and either a trigger or at least one dependency — a job with
  neither can never fire, and that is rejected rather than accepted and silently ignored.
- **Guarantees** a job with a trigger has its first firing on the queue before this returns, and
  that registration is safe from many threads at once.
- **Raises** `DuplicateJobError` on a repeated id; `UnknownJobError` if `depends_on` names a job
  that does not exist; `DependencyCycleError` if the new edges close a cycle. On any of these the
  job is **not** registered and the queue is untouched.
- Cycles are rejected **here**, at registration, not at fire time. A cyclic pipeline never runs at
  all, so discovering it at 03:00 in a run log is discovering it too late.

### `add_dependency(parent_id, child_id) -> None`
Wire an edge after the fact. **Raises** `UnknownJobError`, `DependencyCycleError`. The edge is
rolled back if it would close a cycle.

### `remove_job(job_id) -> None` / `pause(job_id, paused=True) -> None`
- **Guarantees** a removed or paused job does not execute again. It does **not** guarantee its
  queued firings are gone from memory: removal is lazy, entries are filtered when they pop, so a
  removed job's future entries occupy space until their time arrives.
- **Guarantees nothing about a run already in flight.** Job bodies execute outside the lock, so a
  job can be removed while it is running; the completion path re-checks the table rather than
  trusting what it captured.
- `pause` is a toggle, not a counter. Two pauses and one resume leaves the job running.

### `run_pending(budget=1000) -> int`
Execute everything due at the current clock reading. Returns the number of runs.

- **Caller must** own the loop and the clock. This is a pump, not a daemon: nothing fires unless
  you call it.
- **Guarantees** ordering among firings due at the same instant is total and reproducible —
  earliest time, then higher priority, then registration sequence. Identical registrations against
  an identical clock produce an identical run log.
- **Guarantees at-most-once per `(job, slot)` within this process.** A slot that already succeeded
  is recorded as `DEDUPLICATED` and not re-executed, so a manual replay or a duplicated queue entry
  does not send a second invoice. Across two scheduler processes this guarantee does not hold and
  cannot, because the log is in memory.
- **Guarantees** `budget` bounds one pass. A back-fill of a month's missed minutes leaves its
  remainder on the heap for the next call rather than wedging this one. It does **not** bound the
  total: a job down for a month still owes forty thousand runs.
- **Guarantees** job bodies run **outside** the scheduler's lock, so a slow job delays only its own
  schedule. The consequence you must accept: state can change under a running job.
- **Never raises on a failing job.** A job body that throws is recorded as `FAILED`, retried up to
  its budget with backoff, and every descendant in that epoch is recorded as `SKIPPED`. Failure is
  data in the run log, not an exception at the pump.

### Misfire behaviour
For a firing more than `misfire_threshold` late, the job's own policy decides, and the three
answers are genuinely different: `RUN_ALL` back-fills every missed slot, `FIRE_ONCE` drops the
other missed slots and resumes from the present, `SKIP` records the miss and runs nothing. Misfire
handling applies to **first attempts only** — a retry that arrives late is a retry, not a misfire.

### Dependency semantics
- **Guarantees** a job with parents runs only after **all** of them succeed **within the same
  trigger epoch**. Every `JobRun` in one pipeline pass carries the same `epoch`, which is what lets
  you answer "did the 09:00 pipeline complete?".
- A dependent job has no schedule of its own. It is pulled in by its parents, and that is a
  deliberate constraint, not an omission.

### Read-only views
`next_fire_at()`, `queue_depth`, `runs`, `runs_of(job_id)`, `topological_order()`, `stats`. All
snapshots. `topological_order` is deterministic — sorted at every choice point — so it is safe to
assert on in a test.

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
