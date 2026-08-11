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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Trigger` | The one-method interface: `next_fire_time(after) -> float \| None`. |
| `OnceTrigger` | Fires at a single instant, then never again. |
| `IntervalTrigger` | Every N seconds anchored to the original grid, so a slow job does not drift. |
| `CronTrigger` | Five-field cron at minute resolution with a calendar-driven next-fire search. |
| `MisfirePolicy` | Run-all, fire-once or skip, for firings missed while the scheduler was down. |
| `RunStatus` | Pending, running, succeeded, failed, retrying, skipped, deduplicated. |
| `Job` | Callable plus trigger, priority, retry policy, misfire policy and dependencies. |
| `JobRun` | One attempt: slot, epoch, attempt number, status and error — the audit trail. |
| `_Entry` | A heap entry: one future firing of one job, with its sort key. |
| `SchedulerStats` | Executed, succeeded, failed, retried, skipped, misfired, deduplicated. |
| `Executor` | Where the job body runs; the seam between inline and a thread pool. |
| `InlineExecutor` | Runs in the scheduler thread — deterministic, correct for short jobs. |
| `TimedExecutor` | Decorator over another executor that counts invocations per job. |
| `JobScheduler` | The heap, the job table, the DAG resolver, the idempotency log, the loop. |
| `FakeClock` | Epoch seconds under test control. |
| `advance_to` | Harness helper that drives the clock from firing to firing. |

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

## Design evolution

Start naive and let each version break under real pressure.

### V1 — a thread per job that sleeps

Each job gets a thread running `while True: sleep(period); fn()`. No scheduler at all, and for six
background jobs it works.

**What breaks.** Drift: a 60-second job whose body takes four seconds fires every 64 seconds, so by
noon it has lost five firings. Two jobs due at 09:00 run in whatever order the OS wakes them, and
"what runs next?" has no answer — the schedule exists only as sleeping threads.

### V2 — one heap, one trigger interface

Every future firing is an `_Entry` on a heap keyed by `fire_at`, and
`Trigger.next_fire_time(after)` is the whole seam — so `IntervalTrigger` anchors to the original
grid rather than the last finish, and `CronTrigger` is a pure function testable alone.

**What breaks.** Ties. Three jobs due at the same minute pop in heap-comparison order, so priority
is decoration and two identical replays produce two different run logs. A scheduling bug you cannot
reproduce is one you cannot fix.

### V3 — a total sort key, and failure as data

`sort_key` becomes `(fire_at, -priority, sequence)`. Priority is deliberately only a tie-break: a
priority-9 job cannot pull ahead of its own `fire_at`, so a low-priority job never starves, it just
loses at 09:00. A raising job is re-pushed with `attempt + 1` after `backoff * 2**(attempt-1)`.

**What breaks.** Pipelines. With no dependency edge you write "extract at 09:00, report at 09:05",
and the offset is wrong both ways — too small and the report reads a half-written table, too large
and you are slow by construction. A failed extract still fires the report on yesterday's data.

### V4 — an epoch-scoped DAG over the heap

Shipped. `add_dependency` runs Kahn's on every edge, so a cycle is refused at wiring time.
`_release_children` enqueues a child only once every parent has succeeded *in the same `epoch`*,
making "did the 09:00 pipeline complete?" answerable; a failure calls `_skip_descendants`, recording
`SKIPPED` runs rather than quietly producing nothing. `_succeeded_slots`, keyed on
`(job_id, scheduled_for)`, turns a duplicate entry into `DEDUPLICATED` instead of a second
charge.

**What it costs.** A DAG child cannot own a trigger. `remove_job` deletes lazily, so a removed
job's entries hold memory until their time comes. The idempotency log is at-most-once *in one
process*: a second scheduler needs that set in shared storage behind an atomic insert, which is a
different problem.

## Design patterns

**Strategy** appears twice, and the second one is easy to miss. `Trigger` is the obvious axis: one
abstract method, three implementations, and the scheduler never asks what kind of trigger a job
has. `Executor` is the second: `InlineExecutor` runs the job in the loop thread, and swapping in a
thread-pool implementation is how you stop a slow job from delaying the schedule — without the
scheduler knowing anything changed.

**Decorator** is `TimedExecutor`, which wraps another `Executor` and counts calls. It is three
lines and it makes the point that cross-cutting concerns around execution — metrics, tracing,
per-job timeouts, a circuit breaker — compose at that seam rather than being if-statements inside
the loop.

**Command** is `Job`: the callable, its schedule, its failure policy and its dependencies bundled
into one object that the heap can carry and the executor can run. Because the job is an object
rather than a closure the scheduler happens to hold, the run log can name it, the DAG can reference
it, and the idempotency key can be built from it.

**Template method**, in the small: `Trigger.next_fire_time(after)` takes the reference time as a
parameter rather than reading a clock. That signature is what lets the same method answer "when
does this fire next?" during normal operation and "what did we miss?" during a back-fill — one
implementation, two uses, no branching.

**Memento-ish idempotency log**: `_succeeded_slots` records `(job_id, scheduled_for)` for every
successful run, and the loop checks it before executing. It is what makes the scheduler safe to
replay, and it is why the misfire policies can be aggressive without being dangerous.

## Key decisions and trade-offs

I chose `next_fire_time(after)` as the entire trigger interface, rather than a richer contract with
`is_due(now)` or an iterator of firings. One pure function means a cron expression can be tested
without a scheduler, a back-fill is a loop over the same call, and adding a new schedule type — a
business-day trigger, a "last Friday of the month" trigger — cannot break anything else. The cost
is that a trigger cannot express state ("only if the previous run succeeded"); that is deliberately
the scheduler's job, and mixing the two is how trigger implementations become untestable.

I chose one global heap over a timer or thread per job. A thread per job is the implementation
everyone writes first, and it costs a thread stack per job, gives no ordering guarantee between
jobs due at the same instant, and makes "what runs next?" unanswerable. One heap makes the loop
`sleep(next_fire_at - now)`, makes priority meaningful, and makes the whole schedule inspectable.
The cost is that the heap does not support cheap removal, which is why `remove_job` deletes from
the job table and lets stale entries be filtered when they pop — lazy deletion, with the honest
consequence that a removed job's entries occupy memory until their time comes.

I chose to make dependencies resolve at completion time within an epoch, rather than scheduling
children at a fixed offset after their parents. Offsets are what people do when the scheduler has
no DAG, and they are wrong in both directions: too small and stage two starts before stage one
finished, too large and the pipeline is slow by construction. Epoch-scoped resolution means a run
of the pipeline is one identifiable thing — every `JobRun` in it carries the same `epoch` — which
is what you need to answer "did the 09:00 pipeline complete?". The cost is that a child cannot have
its own schedule, which is the right constraint but does surprise people who want a job that is
both scheduled and triggered.

I chose three misfire policies rather than a single "catch up" flag. The three answers correspond
to three real kinds of job: a billing sweep must back-fill every missed slot because each one
represents money; a cache refresh should fire once and forget the rest, because ten refreshes in a
row are nine wasted; a health check should skip entirely, because a check for a moment that has
passed tells you nothing. Any single default is wrong for two of the three. The cost is one more
knob and a subtle interaction with retries, which is why misfire handling only applies to first
attempts.

I chose to key idempotency on `(job_id, scheduled_for)` rather than on a caller-supplied token. The
slot is the natural identity of a scheduled execution and it requires nothing of the job author,
so the protection is on by default rather than opt-in. The limit is honest and worth stating: this
makes execution at-most-once *within one process*, and the moment there are two schedulers the log
has to move into shared storage with an atomic insert, at which point it is a distributed lock and
a much bigger conversation.

I chose to run job bodies outside the scheduler lock. Holding it would serialise everything behind
the slowest job and would let user code deadlock the scheduler by calling back into it. The
consequence is that state can change while a job runs — the job may be removed or paused mid-flight
— so the completion path re-checks the job table rather than trusting the reference it captured.

## Concurrency and failure modes

The shared mutable state is the heap, the job table, the child index and the run log. Application
threads register and remove jobs while the loop thread pops and executes, so one `RLock` guards all
four. It is re-entrant because a successful run re-enters the scheduler to release its dependants,
which is a legitimate nested acquisition rather than an accident. The lock is explicitly *not* held
across `Executor.execute`, which is the single most important line in the concurrency story: a job
that takes ten seconds must not stop anything else from being scheduled during those ten seconds.

The demo proves the registration path rather than asserting it: eight threads register eighty jobs
concurrently, the heap ends up with exactly eighty entries, and draining it executes each exactly
once.

What still breaks. A job body that never returns occupies the loop thread forever with
`InlineExecutor`; that is what the `Executor` seam is for, and the pool version has its own
starvation story. The idempotency log grows without bound — it holds a tuple per successful slot
forever — so a real implementation prunes it by retention window, and that pruning window is
exactly how long a replay is safe. The clock is trusted: a large backwards step makes the heap look
entirely in the future and the scheduler goes quiet until real time catches up, which is why
production schedulers run on a monotonic clock and translate to wall time only for cron evaluation.
Cron is evaluated in UTC, so daylight saving is dodged rather than solved. And back-filling is
bounded per pass by `budget` but not in total: a job that has been down for a month still owes
forty thousand runs, and the honest answer for that case is `FIRE_ONCE` plus an alert, not patience.

## Expectations by level

Target level: **Senior / Staff**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** The process was down for an hour. Sixty interval firings and one cron slot
> were missed, and three of those slots were already run by hand during the outage. On restart the
> hourly billing job must back-fill the slots it genuinely owes, must *not* re-charge the three
> that already succeeded, and must not spend the whole pass doing it — while the cache-refresh job
> sitting beside it should run once and forget the other fifty-nine.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Jobs with interval and cron schedules fire at the right times against an injected clock.
- The schedule lives behind a trigger object rather than an if-chain on a job "type" string.

### Senior — expected
- The next firing is a heap pop keyed on `(time, priority, sequence)`, not a scan over every job,
  and the tie-break makes the order total so a run log is reproducible.
- Dependencies are a DAG resolved at completion time inside one epoch; a failing parent marks its
  descendants skipped rather than leaving them pending forever.
- Missed firings are a per-job policy with more than one answer, because a billing sweep and a
  health check disagree about what an hour of downtime means.
- Job bodies run outside the scheduler's lock, and the completion path re-reads the job table
  instead of trusting the reference it captured before the call.

### Staff — differentiators
- Keys idempotency on `(job, slot)` and then states the limit out loud: at-most-once *in this
  process*, and a second scheduler turns the log into a distributed lock problem.
- Names lazy heap deletion as the price of one global heap, and says what it costs — a removed
  job's entries hold memory until their fire time.
- Says cron is evaluated in UTC because daylight saving is dodged rather than solved, and can
  describe what an 02:30 job does on the spring-forward night.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×2 | | |
| 4 | Complexity | ×2 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×2 | | |
| 8 | Judgment | ×2 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Scanning every job every tick. It works at ten jobs, it is O(jobs) per tick, and it makes the
"what is due next?" question — the one the loop needs to sleep correctly — unanswerable without a
full pass.

Rescheduling from completion time instead of from the scheduled slot. A job that takes ninety
seconds on a sixty-second interval slowly drifts until "every minute" means "every two and a half
minutes", and nobody notices for a quarter.

Having no misfire policy. The first restart after an outage either runs nothing (and the billing
gap is discovered by a customer) or runs six hundred queued executions at once (and takes down the
database it was reading from).

Letting a job's exception escape into the loop. The scheduler thread dies and every job stops,
which is the same failure as a thread pool losing its workers, with a longer time to detection.

Expressing dependencies as time offsets. "Stage two at 03:15 because stage one starts at 03:00 and
takes ten minutes" is a race that fails on the day the data is big.

Forgetting that retries and schedules interact. If a retry is queued as an ordinary firing, a job
retrying every two seconds can collide with its own next scheduled slot; keeping the slot on the
retry entry — as `scheduled_for` does here — is what keeps the accounting straight.

Assuming a scheduled execution runs once. Without a `(job, slot)` log, a replay, a duplicated
entry, or two scheduler processes each produce a second execution, and for anything that moves
money that is the bug that matters.

Reading the wall clock inside the trigger. Then testing a weekday cron requires waiting for a
weekday.

## Follow-up questions

1. **How would you run this on three machines without duplicating work?** Move the heap and the
   execution log into shared storage and make "claim the next due firing" an atomic
   compare-and-set on the `(job, slot)` row. Leader election is the simpler alternative: one active
   scheduler, the others waiting, which trades throughput for a much smaller correctness surface.
2. **How do you stop a long job from delaying the schedule?** Swap `InlineExecutor` for a
   pool-backed one. The new question it raises is what to do when the previous run of the same job
   is still going — skip, queue, or run concurrently — which is a per-job policy in every real
   scheduler.
3. **How would you support "run at 02:30 daily" across a daylight-saving change?** Evaluate cron in
   the job's own time zone with a real calendar, and decide explicitly what happens when the local
   time does not exist (spring forward) or happens twice (autumn back). Storing the schedule in UTC
   is what makes the job silently move by an hour twice a year.
4. **How do you make retries safe?** The job body has to be idempotent, because at-least-once is
   all a retry can offer. The scheduler's contribution is the slot key and the attempt number; the
   job's contribution is doing nothing the second time.
5. **What if a job needs to know why it was run — scheduled, retried, or backfilled?** Pass the
   `JobRun` into the callable. That would change `Job.fn` to take a context argument, which is the
   right change and the reason the run object carries the slot, the epoch and the attempt already.
6. **How would you add a job that fires on an event rather than a time?** Not through `Trigger`,
   which is time-based by definition. Add an `on_event(name)` registration that pushes an entry
   directly, reusing the DAG and retry machinery underneath.
7. **How do you prevent a burst when a hundred jobs all use `0 * * * *`?** Add jitter to the
   scheduled time — a stable hash of the job id modulo the window — so the load spreads. It belongs
   in the scheduler rather than the trigger so the schedule remains honest about its intent.
8. **How would you bound the effect of a job that fails forever?** A circuit breaker per job: after
   N consecutive failed runs, pause it and raise an alert instead of retrying on schedule forever.
   `TimedExecutor` shows where that decorator goes.

## Complexity

Let `n` be the number of registered jobs and `q` the number of queued firings.

`add_job` is O(log q) for the push plus O(n + edges) for the acyclicity check, which runs on every
registration because a cycle that is never detected is a workflow that never runs.
`topological_order` is O(n log n + edges) thanks to the sort that makes it deterministic.

`run_pending` pops in O(log q) per firing and executes; the per-firing cost is the job body plus
O(children) to release dependants. `_drop_queued`, used by the fire-once and skip misfire policies,
is O(q) because it rebuilds the heap — acceptable because it runs once per misfire event, not per
tick.

`CronTrigger.next_fire_time` is O(days ahead × |hours| × |minutes|) in the worst case and about
thirty iterations in practice, because only matching days have their times enumerated.
`IntervalTrigger` and `OnceTrigger` are O(1).

Space is O(n) jobs plus O(q) queued firings plus O(runs) history and O(successful slots) for the
idempotency log — the last two are the ones that grow forever and need a retention policy.

## Run it

```bash
python3 problems/job-scheduler/solution.py
```

The demo fires a once-a-minute job through five minutes of simulated time and shows the grid
anchoring; computes cron firings for a weekday-only 09:00 job across a weekend and for a
quarter-hourly window; breaks a three-way tie by priority; runs an extract-transform-load-report
DAG in one epoch and then breaks the extract to watch both descendants get skipped; retries a flaky
job at +2s and +4s before it succeeds, and fails a doomed one; puts the same ten-minute outage
through all three misfire policies to produce ten, one and zero runs; replays an already-successful
billing slot and shows it deduplicated rather than charged twice; pauses, resumes and removes a
job; rejects a dependency edge that would close a cycle and rolls it back; and registers eighty
jobs from eight threads before draining them, each executed exactly once.
