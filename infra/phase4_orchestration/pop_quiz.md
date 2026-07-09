# Pop Quiz — Infrastructure, Phase 4: Orchestration

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech temporal`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Temporal — `day_11_temporal.py`
1. What is "durable execution," and by what mechanism does a Temporal workflow survive a process crash?
2. Temporal splits your code into WORKFLOW code and ACTIVITY code — where does the line go, and why must the split exist?
3. Why must workflow code be DETERMINISTIC, and name three things that break determinism.
4. Where do timeouts and retries live, who enforces them, and why does that make idempotency a requirement?
5. What is a signal, a query, and a durable timer — and what do they have in common under the hood?
6. What is the sticky cache / sticky execution, and what does a cache eviction cost you?
7. When should you NOT reach for Temporal, and what do you use instead?
8. What is the signal that pages you first, and what's the #1 production failure after a deploy?

## Airflow — `day_12_airflow.py`
1. Walk the pieces: what does the SCHEDULER do each interval, what does the EXECUTOR do, and what is the source of truth?
2. What is `logical_date` (execution_date), and why must a task key off it instead of `datetime.now()`?
3. Why must every Airflow task be IDEMPOTENT, and how do you make one idempotent?
4. What is a backfill, why does it produce correct output, and when do you run one?
5. LocalExecutor vs CeleryExecutor vs KubernetesExecutor — what's the trade-off?
6. What is an XCom, and what's the anti-pattern with it?
7. When should you NOT use Airflow, and what do you reach for instead?
8. What's the FIRST thing you alert on, and why is a stalled scheduler so dangerous? What's the sensor failure mode?

## Orchestration Patterns — `day_13_orchestration_patterns.py`
1. Give the one-line identity of each of the five options: Temporal, Airflow, Step Functions, cron+queue, Saga.
2. In one sentence each, contrast Temporal vs Airflow — what's the deciding axis?
3. How does a Saga achieve atomicity, and how does that differ from two-phase commit (2PC)?
4. When do you pick AWS Step Functions, and when specifically do you NOT?
5. "Every night, transform yesterday's events into a warehouse table; let us re-run last month after a bug fix." Which tool, and why not the others?
6. "Charge, wait hours for a warehouse signal, then ship, with compensation on failure." Which tool, and why not Airflow or cron?
7. When is cron+queue the right call, and what's the trap as it grows?
8. Match each orchestrator to its 3am page, and what's the genuinely hard part of running a Saga in production?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Temporal
1. Durable execution means an ordinary function — loops, `if`/`else`, "sleep 30
   days," "wait for a human" — runs to completion EXACTLY as written even if the
   process crashes, is redeployed, or sits idle for a month. The mechanism is
   EVENT-SOURCING + REPLAY: every decision is appended to an event history, and
   after a crash the SDK re-runs the workflow function FROM THE TOP, feeding it
   the recorded history so it rebuilds in-memory state and resumes at the exact
   next step. State isn't checkpointed as a blob — it's replayed.
2. WORKFLOW code is deterministic orchestration: it may only affect the world by
   SCHEDULING activities and timers — no I/O, no wall-clock, no randomness.
   ACTIVITY code is the non-deterministic stuff (HTTP calls, DB writes, charging
   a card); it runs at-least-once with retries and its RESULT is recorded to
   history. The split exists because replay must reproduce the workflow's
   decisions identically, so anything that touches the outside world or varies
   between runs has to be an activity whose outcome is durably recorded.
3. Replay re-runs the function from the top and must emit the IDENTICAL command
   sequence, or it won't line up with the recorded history — the SDK then raises
   NonDeterministicError and the workflow is stuck. Determinism breakers:
   `time.time()`/`datetime.now()`, `random`, iterating an unordered set/dict,
   reading a DB or the network, global mutable state, threads, or reordering
   existing steps in a code change. Time/randomness that affects control flow
   must come from the SDK (`workflow.now()`, side-effect, `workflow.uuid4()`) so
   the value is recorded and reproduced.
4. On the ACTIVITY, not the workflow: activities carry ScheduleToStart /
   StartToClose / ScheduleToClose timeouts and a RetryPolicy (initial interval,
   backoff coefficient, max attempts). The SERVER enforces them and re-schedules;
   the workflow just sees the eventual result or a terminal failure. Because
   activities run at-least-once (a retry re-runs a side effect), the activity —
   and any external effect like charging a card — must be idempotent, usually via
   its own idempotency key.
5. A SIGNAL is async input INTO a running workflow (e.g. "approve"); a QUERY is a
   read-only peek at workflow state that must not mutate; a durable TIMER is a
   sleep that survives crashes ("wake in 30 days"). Under the hood they're all
   just EVENTS in the append-only history, which is why they replay
   deterministically along with everything else.
6. Sticky execution caches a workflow's in-memory state on a worker keyed to the
   task queue, so the worker can apply just the NEW events each task instead of
   replaying the whole history every time. A cache eviction forces a FULL replay
   from event 0 — CPU burn and latency — so a high forced-eviction rate usually
   means the cache is too small for the concurrent workflow count.
7. Not for HIGH-THROUGHPUT streaming (millions of events/sec, ms budgets) — each
   step is a persisted round-trip; use Kafka + Flink. Not for SCHEDULED BATCH
   pipelines over date partitions with backfills — use Airflow. Not for simple
   fire-and-forget jobs with no long-lived state ("resize this image") — use a
   queue + workers (SQS/Celery/RabbitMQ). And not if the team won't respect the
   determinism constraint — a managed state machine (Step Functions) hides the
   runtime instead.
8. TASK-QUEUE BACKLOG / SCHEDULE-TO-START LATENCY pages you first — the gap
   between a task being queued and a worker picking it up; rising means too few
   (or wedged) workers, so every workflow silently stalls. The #1 post-deploy
   failure is a NonDeterministicError: someone put `time.time()`/`random`/an
   unordered iteration into workflow code, or reordered steps, and existing
   in-flight workflows can no longer replay. Any nonzero nondeterminism rate
   after a rollout = page the on-call, likely a bad deploy.

## Airflow
1. Each due schedule interval, the SCHEDULER creates a DAG RUN, walks the graph
   marking tasks whose upstreams have all succeeded as "ready," and enqueues
   them. The EXECUTOR is HOW they run — LocalExecutor (subprocesses),
   CeleryExecutor (a worker pool via a broker), or KubernetesExecutor (one pod
   per task). Workers run the operator code and report success/failure. The
   METADATA DB (Postgres/MySQL) is the SOURCE OF TRUTH for all task/DAG-run state.
2. Each DAG run owns a data interval; `logical_date` is that interval's START,
   and the run fires AFTER the interval ENDS (the `@daily` run for 2026-06-01
   triggers at ~2026-06-02 00:00 and processes 2026-06-01's data). Keying off it
   instead of wall-clock makes a run a pure FUNCTION of its interval — so it
   always processes the same data regardless of when it actually executes, which
   is exactly what makes reruns and backfills correct.
3. Because the scheduler WILL re-run tasks — via retries and backfills. If a task
   isn't idempotent (it appends rows, reads `now()`), a rerun double-counts or
   drifts. Make each run a pure function of its `logical_date`: OVERWRITE the
   target partition or UPSERT by key, so re-running is effectively a no-op.
4. A backfill runs the DAG for a RANGE of past intervals. Because each run is
   parameterized by its `logical_date` and tasks are idempotent, you get correct,
   non-duplicated per-day output — no double-counting, no drift. Run one after
   fixing a bug, adding a column, or recovering from a late/broken source.
5. Local = subprocesses on the scheduler host (simple, small scale). Celery = a
   fixed pool of WARM workers via a broker (horizontal scale, no per-task startup
   cost). Kubernetes = one POD per task (isolation, elastic, per-task resource
   requests) at the cost of pod-startup latency. Trade simplicity for
   scale/isolation as you move down the list.
6. An XCom is a small cross-task message — a return value pushed to the metadata
   DB and pulled downstream. The anti-pattern is passing LARGE DATA through it:
   XComs live in the metadata DB, so big payloads bloat and slow it. Pass a
   POINTER (an object-store path like an S3 URI) instead, not the data itself.
7. Not for LONG-RUNNING, stateful, event-driven business workflows ("charge, wait
   3 days for a human, then ship") — Airflow's unit is a scheduled batch run, not
   a durable process that blocks on a signal; use Temporal or Step Functions. Not
   for LOW-LATENCY / streaming work (the scheduler loop adds overhead) — use
   Kafka + Flink. Not for thousands of tiny sub-second tasks — you'll saturate the
   metadata DB; use a queue + workers.
8. The SCHEDULER HEARTBEAT — if the scheduler stops beating, NOTHING gets
   scheduled and every pipeline silently stalls with no failures, just nothing
   running, so you alert on a stale heartbeat first. Then DAG parse time, SLA
   misses, executor queue depth, and pool saturation. The classic sensor failure
   is a sensor stuck in `poke` mode holding a worker slot for hours (sensor
   deadlock) — use `reschedule` mode or deferrable operators instead.

## Orchestration Patterns
1. Temporal = durable, long-running, event-driven WORKFLOWS (business processes),
   event-sourced and replayed after a crash. Airflow = scheduled batch DAGs over
   date partitions with backfills (data pipelines). Step Functions = an
   AWS-managed, serverless state machine (Amazon States Language). cron+queue = a
   timer enqueues jobs that workers drain — the simplest periodic option, lowest
   ceremony. Saga = a distributed transaction achieved via compensations — a
   PATTERN, not a product.
2. Temporal = durable long-running EVENT-DRIVEN workflows that survive crashes and
   block on signals/timers for weeks (business processes). Airflow = SCHEDULED
   batch DAGs keyed to DATE partitions that you can backfill (data pipelines). The
   deciding axis: is the unit of work a long-lived STATEFUL process (Temporal) or
   a date-keyed BATCH run over data (Airflow)?
3. A saga runs each step's LOCAL transaction; if a later step fails, it runs the
   already-committed steps' COMPENSATIONS in REVERSE order ("charge → reserve →
   ship"; on failure "unreserve, refund"). 2PC instead needs a coordinator
   holding LOCKS across all services until commit — poor availability and it
   doesn't scale across heterogeneous stores. A saga trades ISOLATION and strong
   consistency for availability and EVENTUAL consistency; it gives you
   atomicity-via-compensation, never isolation.
4. Pick Step Functions when you're all-in on AWS, want SERVERLESS with no infra
   to run, and the workflow fits ASL (Lambdas, Choice/Parallel/Map/Wait, retries,
   human-approval via callbacks) — great glue between AWS services. NOT for
   multi-cloud / on-prem portability (vendor lock-in), NOT for workflows that
   exceed ASL limits or need rich in-code logic (use Temporal), and NOT for
   cost-sensitive very-high-volume transitions (per-transition pricing).
5. Airflow. It's a scheduled batch job over date partitions with first-class
   BACKFILL and idempotent tasks keyed to `logical_date` — re-running last month
   is exactly what it's built for. Temporal would be an awkward fit (it's for
   long-lived stateful processes, not date-keyed batch), and bare cron+queue makes
   you rebuild backfill, dependency tracking, and per-day state yourself.
6. Temporal (or a Step Functions saga on AWS). It's long-running, stateful, blocks
   on an async SIGNAL for hours, and needs COMPENSATION — a durable workflow
   expresses this as plain code with try/except compensations. NOT Airflow (this
   isn't a scheduled batch run over a date partition); NOT bare cron+queue (you'd
   reinvent durability, retries, and visibility, badly).
7. cron+queue fits SIMPLE periodic jobs with few/no dependencies and no long-lived
   state ("every hour, recompute this cache") — lowest operational ceremony. The
   trap: the moment you need branching, long waits, human steps, retries with
   visibility, or backfills, you're rebuilding a buggy orchestrator by hand.
   Graduate to Temporal/Airflow before that.
8. Temporal → task-queue backlog / schedule-to-start latency (plus nondeterminism
   errors after a deploy). Airflow → scheduler heartbeat (no beat = nothing runs).
   Step Functions → ExecutionsFailed / TimedOut / Throttled and execution-history
   size vs the event limit. cron+queue → queue depth and "did the cron even fire"
   (missed-run detection — the classic silent outage). Saga → the genuinely hard
   part: COMPENSATION FAILURES. A compensation that itself fails leaves the system
   half-done and inconsistent and needs a human, so you monitor compensation rate
   AND compensation-failure rate and stuck/in-doubt saga count, not just the happy
   path.
