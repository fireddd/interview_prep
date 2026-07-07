# Recall — Phase 4: Orchestration

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track infra/phase4_orchestration`.

## Day 11 — Temporal: durable execution, event-history replay, determinism
- Q: What is durable execution and how does Temporal survive a crash?
  A: A workflow's decisions are event-sourced into an append-only history. State
     isn't checkpointed as a blob — it's REBUILT by REPLAYING the event history
     through the same workflow code. A crash loses only in-memory state, which
     replay reconstructs, so the workflow resumes at the exact next step.
- Q: Why must workflow code be deterministic, and what breaks if it isn't?
  A: Replay re-runs the function from the top and must emit the IDENTICAL command
     sequence, or it won't line up with recorded history. time.time(), random,
     datetime.now(), iterating an unordered set, a DB read, or reordering steps
     makes a later run diverge → the SDK raises NonDeterministicError and the
     workflow is stuck. Non-deterministic values must come via an activity or a
     recorded side-effect (workflow.now()).
- Q: Where does the workflow/activity line go, and why?
  A: Orchestration/decisions = WORKFLOW: deterministic, no I/O, may only schedule
     activities and timers. Side effects and anything non-deterministic or that
     can fail = ACTIVITY: runs once (at-least-once) with retries, and its RESULT
     is recorded to history. Rule of thumb: "if it touches the outside world,
     it's an activity."
- Q: How do timeouts and retries work, and who enforces them?
  A: On the ACTIVITY, not the workflow. Activities have ScheduleToStart /
     StartToClose / ScheduleToClose timeouts and a RetryPolicy (initial interval,
     backoff coefficient, max attempts). The SERVER enforces them and
     re-schedules; the workflow just sees the eventual result or a final failure.
- Q: What's the operational signal that pages you first, and why?
  A: Task-queue backlog / schedule-to-start latency — the gap between a task
     being queued and a worker picking it up. Rising = not enough workers (or
     they're wedged), so every workflow silently stalls. It's your capacity
     signal; alert before customers see stuck orders. Also watch nondeterminism
     errors after a deploy (a broken rollout).

## Day 12 — Apache Airflow: DAGs, scheduler/executor, backfills, idempotency
- Q: Why must Airflow tasks be idempotent?
  A: The scheduler WILL re-run tasks — via retries and backfills. If a task isn't
     idempotent (it appends rows, reads now()), a rerun double-counts or produces
     different output. Make each run a pure function of its logical_date:
     overwrite the target partition or upsert by key so re-running is effectively
     a no-op.
- Q: What is logical_date (execution_date) and why must tasks key off it instead
     of datetime.now()?
  A: Each DAG run owns a data interval; logical_date is that interval's START,
     and the run fires AFTER the interval ends. Keying off it (not wall-clock)
     makes the run for 2026-06-01 always process 2026-06-01's data regardless of
     when it actually runs — which is exactly what makes backfills correct.
- Q: How does a backfill work and when do you run one?
  A: You run the DAG for a RANGE of past intervals. Because each run is
     parameterized by its logical_date and tasks are idempotent, you get correct,
     non-duplicated per-day output. Run one after fixing a bug, adding a column,
     or recovering from a late/broken source.
- Q: LocalExecutor vs Celery vs Kubernetes executor?
  A: Local = subprocesses on the scheduler host (simple, small scale). Celery = a
     fixed pool of warm workers via a broker (horizontal scale). Kubernetes = one
     pod per task (isolation, elastic, per-task resources) at the cost of pod
     startup latency.
- Q: What's the FIRST thing you alert on in Airflow, and why is it so dangerous?
  A: The SCHEDULER HEARTBEAT. If the scheduler stops beating, nothing gets
     scheduled — every pipeline silently stalls with NO failures, just nothing
     running. Then DAG parse time, SLA misses, executor queue depth, and pool
     saturation.

## Day 13 — Orchestration patterns: which orchestrator?
- Q: Give the one-line identity of each of the five options.
  A: Temporal = durable, long-running, event-driven WORKFLOWS (business
     processes). Airflow = scheduled batch DAGs over date partitions with
     backfills (data pipelines). Step Functions = AWS-managed serverless state
     machine. cron+queue = simple periodic jobs, lowest ceremony. Saga = a
     distributed transaction via compensations (a pattern, not a product).
- Q: Order fulfillment: charge, wait hours for warehouse confirmation, then ship,
     with compensation on failure — which tool, and why not Airflow or cron?
  A: Temporal (or a Step Functions saga on AWS): it's long-running, stateful,
     blocks on an async signal, and needs compensation — expressible as plain
     code with try/except compensations. NOT Airflow (not a scheduled batch job);
     NOT bare cron+queue (you'd rebuild durability, retries, and visibility badly).
- Q: How does a saga achieve atomicity, and how is that different from two-phase
     commit?
  A: It runs each step's LOCAL transaction; if a later step fails, it runs the
     already-committed steps' COMPENSATIONS in REVERSE order (charge→reserve→ship;
     on failure unreserve, refund). 2PC needs a coordinator holding locks across
     services (poor availability, doesn't scale across heterogeneous stores). A
     saga trades isolation and strong consistency for availability and EVENTUAL
     consistency.
- Q: What's the genuinely hard part of running a saga in production?
  A: COMPENSATION FAILURES. A compensation that itself fails leaves the system in
     an inconsistent, half-done state that needs a human. So you monitor
     compensation rate and, critically, compensation-failure rate and stuck/
     in-doubt saga count — not just the happy path.
- Q: Each orchestrator has its own 3am page — match tool to signal.
  A: Temporal → task-queue backlog / schedule-to-start latency. Airflow →
     scheduler heartbeat (no beat = nothing runs). Step Functions →
     ExecutionsFailed / timed-out / throttled. cron+queue → queue depth and
     "did the cron even fire" (missed-run detection). Saga → compensation
     failures.
