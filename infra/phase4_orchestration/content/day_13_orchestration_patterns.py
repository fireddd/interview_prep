"""
=============================================================================
Day 13 — Orchestration Patterns: Temporal vs Airflow vs Step Functions vs
         cron+queue vs Saga  (the "which orchestrator?" decision file)
=============================================================================

Probed at: Amazon (Step Functions), Uber (Cadence/Temporal), Airbnb (Airflow),
Netflix (Conductor), DoorDash, Stripe, Databricks.

The single most common orchestration interview question is not "how does X work"
— it is "given THESE requirements, which orchestrator do you pick, and why not
the others?" This file is the decision guide. It compares the five options on the
axes that actually decide it, gives a `recommend_orchestrator(requirements)`
router, and simulates the routing over several realistic scenarios.

Python cannot run any of these engines; this is an IN-PROCESS SIMULATION of the
DECISION, plus a tiny saga model to make the compensation pattern concrete.

-----------------------------------------------------------------------------
1. HOW IT WORKS — the five options, on the axes that decide it
-----------------------------------------------------------------------------

  OPTION            MODEL                    STATE/DURABILITY     BEST FOR
  ----------------  -----------------------  -------------------  ----------------
  Temporal          durable code workflows   event-sourced,       long-running,
  (Day 11)          (workflow + activities)  replay after crash   stateful, event-
                                                                  driven processes
  Airflow           scheduled DAG of tasks   metadata DB; runs    batch data
  (Day 12)          over date partitions     keyed to date        pipelines, ETL,
                                                                  backfills
  AWS Step          managed JSON/ASL state   managed by AWS       AWS-native
  Functions         machine                  (serverless)         serverless
                                                                  orchestration
  cron + queue      timer fires -> enqueue   whatever you build   simple periodic
                    -> workers drain         (usually a DB)       jobs, low
                                                                  ceremony
  Saga (pattern,    sequence of local txns   per-service; no      distributed
  not a product)    + compensations          global lock          transactions
                                                                  w/o 2PC

Key mechanisms:

  Temporal  — you write ordinary code; the engine event-sources every decision and
              REPLAYS history to survive crashes. Code must be DETERMINISTIC.
              "Wait 30 days / block on a human signal" is trivial.

  Airflow   — a scheduler creates a DAG run per interval, runs tasks when upstreams
              succeed, and can BACKFILL history. Tasks must be IDEMPOTENT and keyed
              to `logical_date`. Built around DATA and dates, not long-lived state.

  Step Fn   — you declare a state machine (Task/Choice/Parallel/Map/Wait/Retry) in
              Amazon States Language; AWS runs and persists it. No servers to run,
              but you're locked to AWS and to ASL's expressiveness/limits.

  cron+queue— a timer enqueues a job; workers pull and process. You own retries,
              idempotency, visibility, backfill — everything. Great until the
              workflow grows steps/branches/waits, then you're rebuilding Temporal.

  Saga      — for a business transaction spanning services with no distributed
              lock: run each step's LOCAL transaction; if a later step fails, run
              the earlier steps' COMPENSATIONS in reverse ("charge -> reserve ->
              ship"; on failure "unreserve, refund"). Orchestrated (a coordinator
              drives it — often a Temporal workflow) or choreographed (events).

    Saga compensation on failure of step 3:

        do:   charge ──► reserve ──► [ship X]
        undo:            unreserve ◄── refund     (reverse order)

-----------------------------------------------------------------------------
2. WHEN TO USE IT (pick the right one)
-----------------------------------------------------------------------------
- Temporal: long-running, STATEFUL, event-driven processes that must survive
  crashes and block on signals/timers for a long time; sagas needing code-level
  compensation; per-step retry/timeout with a full audit history.
- Airflow: SCHEDULED BATCH data pipelines over date partitions; you need
  BACKFILLS, data-aware scheduling, and a rich operator ecosystem.
- Step Functions: you're all-in on AWS, want SERVERLESS with no infra to run,
  and the workflow fits ASL (Lambdas, retries, parallel/map, human-approval via
  callbacks). Great for glue between AWS services.
- cron + queue: SIMPLE periodic jobs with few/no dependencies and no long-lived
  state ("every hour, recompute this cache"). Lowest operational ceremony.
- Saga: a DISTRIBUTED TRANSACTION across services where two-phase commit is off
  the table; you accept eventual consistency and can define compensations.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT (the anti-patterns — heavily tested)
-----------------------------------------------------------------------------
- NOT Temporal for: fixed-cadence batch ETL with backfills (use Airflow); pure
  high-throughput streaming (use Flink); trivial fire-and-forget jobs (use a
  queue). And not if the team won't respect determinism.
- NOT Airflow for: long-running event-driven business logic that blocks on a
  human for days (use Temporal/Step Functions); low-latency/streaming (use
  Flink); thousands of tiny sub-second tasks (saturates the metadata DB — use a
  queue).
- NOT Step Functions for: multi-cloud / on-prem portability (vendor lock-in);
  workflows that exceed ASL limits or need rich in-code logic (use Temporal);
  cost-sensitive very-high-volume state transitions (per-transition pricing).
- NOT cron+queue for: anything with real branching, long-lived state, human
  waits, or backfills — you'll reinvent a buggy orchestrator. Graduate to
  Temporal/Airflow before that.
- NOT a Saga when a single ACID transaction suffices (one DB — just use a
  transaction) or when you cannot define a sane compensation for a step (e.g. an
  irreversible external side effect with no undo). Sagas give ATOMICITY-via-
  compensation and only EVENTUAL consistency, never isolation.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR (per choice — the operational tell)
-----------------------------------------------------------------------------
- Temporal: task-queue backlog / schedule-to-start latency (pages you first),
  workflow & activity failures/timeouts, sticky-cache eviction, nondeterminism
  errors after a deploy. (Day 11)
- Airflow: scheduler heartbeat (no beat = nothing runs), DAG parse time, SLA
  misses, executor queue depth, pool saturation. (Day 12)
- Step Functions: ExecutionsFailed / ExecutionsTimedOut / ExecutionThrottled
  CloudWatch metrics, per-state error rates, and execution-history size vs the
  25k-event limit.
- cron+queue: QUEUE DEPTH / consumer lag, job failure & retry rate, dead-letter
  queue size, and "did the cron even fire" (missed-run detection). The classic
  outage is a silently un-fired cron.
- Saga: COMPENSATION rate and, critically, COMPENSATION FAILURES (a comp that
  itself fails leaves the system inconsistent — this needs a human), plus per-step
  latency and stuck/in-doubt saga count.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "You need to orchestrate order fulfillment: charge, wait for warehouse
    confirmation (could be hours), then ship, with compensation on failure. Pick
    a tool."
A: Temporal (or a Step Functions saga on AWS). It's long-running, stateful, blocks
   on an async signal, and needs compensation — a durable workflow expresses this
   as plain code with try/except compensations. NOT Airflow (not a scheduled
   batch job), NOT bare cron+queue (you'd rebuild durability yourself).

Q: "Every night, transform yesterday's events into a warehouse table, and let us
    re-run last month after a bug fix."
A: Airflow. Scheduled over date partitions, first-class backfill, idempotent
   tasks keyed to logical_date. Temporal would be an awkward fit.

Q: "Temporal vs Airflow in one sentence?"
A: Temporal = durable long-running event-driven WORKFLOWS (business processes);
   Airflow = scheduled batch DAGs over date partitions (data pipelines).

Q: "Why not just cron + a queue for everything?"
A: Fine for simple periodic jobs with no state or branching. The moment you need
   dependencies, long waits, human steps, retries with visibility, or backfills,
   you're reinventing an orchestrator — badly. Adopt one before that.

Q: "Saga vs two-phase commit?"
A: 2PC needs a coordinator holding locks across services — poor availability and
   doesn't scale across heterogeneous stores. A saga uses local transactions plus
   compensations, trading isolation and strong consistency for availability and
   eventual consistency. Compensation failures are the hard part to monitor.

=============================================================================
SIMULATION — a decision router + a tiny saga (a MODEL, not any real engine)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


# --- The requirements an interviewer hands you --------------------------------

@dataclass
class Requirements:
    """The salient axes that actually decide the orchestrator choice."""
    long_running: bool = False        # spans hours/days/weeks, holds state
    event_driven: bool = False        # blocks on signals / human / async events
    scheduled_batch: bool = False     # runs on a cadence over date partitions
    needs_backfill: bool = False      # re-process historical intervals
    streaming: bool = False           # continuous, low-latency, high-throughput
    distributed_txn: bool = False     # atomic-ish across services, needs comp
    simple_periodic: bool = False     # trivial timer -> job, no deps/state
    aws_serverless_ok: bool = False   # happy to lock into AWS-managed serverless
    high_throughput_tiny: bool = False  # thousands of sub-second tasks


# --- The decision guide -------------------------------------------------------

def recommend_orchestrator(req: Requirements) -> str:
    """Route a set of requirements to the right orchestrator. Deterministic and
    pure — the same requirements always yield the same recommendation. The ORDER
    of checks encodes priority: disqualifiers and strong signals first.

    Returns one of: 'Temporal', 'Airflow', 'Step Functions', 'cron+queue',
    'Saga', 'Flink (not an orchestrator)'.
    """
    # Streaming is not an orchestration problem at all — redirect honestly.
    if req.streaming:
        return "Flink (not an orchestrator)"

    # Distributed transaction across services -> the Saga PATTERN (often run ON
    # Temporal/Step Functions, but the pattern is the answer).
    if req.distributed_txn:
        return "Saga"

    # Long-running + event-driven + stateful -> durable execution.
    if req.long_running and req.event_driven:
        # If they explicitly want AWS-managed serverless and it fits, Step Fns.
        if req.aws_serverless_ok:
            return "Step Functions"
        return "Temporal"

    # Scheduled batch over dates, especially with backfills -> Airflow.
    if req.scheduled_batch or req.needs_backfill:
        return "Airflow"

    # Thousands of tiny sub-second tasks: an orchestrator's per-task overhead is
    # fatal; a plain queue of workers is the fit.
    if req.high_throughput_tiny:
        return "cron+queue"

    # Simple periodic job, no deps/state -> lowest-ceremony option.
    if req.simple_periodic:
        return "cron+queue"

    # A long-running process that isn't event-driven still wants durability.
    if req.long_running:
        return "Step Functions" if req.aws_serverless_ok else "Temporal"

    # Nothing special -> a queue is the humble default.
    return "cron+queue"


# --- A tiny SAGA model: local steps + compensations in reverse ----------------

@dataclass
class SagaStep:
    name: str
    action: Callable[[dict], None]        # the forward local transaction
    compensation: Callable[[dict], None]  # the undo, run on later failure


@dataclass
class SagaResult:
    committed: list[str]
    compensated: list[str]
    succeeded: bool
    failed_step: Optional[str] = None


class Saga:
    """Runs steps forward; on a step failure, runs the COMPENSATIONS of the
    already-committed steps in REVERSE order. This is the atomicity-by-
    compensation pattern (no distributed lock, eventual consistency)."""

    def __init__(self, steps: list[SagaStep]):
        self._steps = steps

    def run(self, ledger: dict) -> SagaResult:
        committed: list[SagaStep] = []
        for step in self._steps:
            try:
                step.action(ledger)
                committed.append(step)
            except Exception:
                # Roll back everything committed so far, newest first.
                compensated: list[str] = []
                for done in reversed(committed):
                    done.compensation(ledger)
                    compensated.append(done.name)
                return SagaResult(
                    committed=[s.name for s in committed],
                    compensated=compensated,
                    succeeded=False,
                    failed_step=step.name,
                )
        return SagaResult([s.name for s in committed], [], True)


# =============================================================================
# Demos
# =============================================================================

def demo_decision_routing() -> None:
    scenarios = [
        ("order fulfillment: charge, wait hours for warehouse, ship, compensate",
         Requirements(long_running=True, event_driven=True), "Temporal"),
        ("same, but team is AWS-serverless-first",
         Requirements(long_running=True, event_driven=True,
                      aws_serverless_ok=True), "Step Functions"),
        ("nightly ETL over yesterday's partition, re-runnable last month",
         Requirements(scheduled_batch=True, needs_backfill=True), "Airflow"),
        ("recompute a cache every hour, no deps or state",
         Requirements(simple_periodic=True), "cron+queue"),
        ("real-time fraud scoring on a click stream",
         Requirements(streaming=True), "Flink (not an orchestrator)"),
        ("book flight + hotel + car atomically across 3 services",
         Requirements(distributed_txn=True), "Saga"),
        ("thousands of sub-second image-resize jobs per minute",
         Requirements(high_throughput_tiny=True), "cron+queue"),
    ]
    for desc, req, expected in scenarios:
        got = recommend_orchestrator(req)
        assert got == expected, f"{desc!r}: expected {expected}, got {got}"
        print(f"[ok] {got:<28} <- {desc}")


def demo_saga_happy_path() -> None:
    ledger: dict = {"charged": False, "reserved": False, "shipped": False}
    steps = [
        SagaStep("charge",
                 lambda l: l.__setitem__("charged", True),
                 lambda l: l.__setitem__("charged", False)),
        SagaStep("reserve",
                 lambda l: l.__setitem__("reserved", True),
                 lambda l: l.__setitem__("reserved", False)),
        SagaStep("ship",
                 lambda l: l.__setitem__("shipped", True),
                 lambda l: l.__setitem__("shipped", False)),
    ]
    result = Saga(steps).run(ledger)
    assert result.succeeded
    assert result.committed == ["charge", "reserve", "ship"]
    assert ledger == {"charged": True, "reserved": True, "shipped": True}
    print("[ok] saga happy path committed all steps:", result.committed)


def demo_saga_compensation() -> None:
    ledger: dict = {"charged": False, "reserved": False, "shipped": False}

    def ship_fails(l: dict) -> None:
        raise RuntimeError("carrier rejected the shipment")

    steps = [
        SagaStep("charge",
                 lambda l: l.__setitem__("charged", True),
                 lambda l: l.__setitem__("charged", False)),   # -> refund
        SagaStep("reserve",
                 lambda l: l.__setitem__("reserved", True),
                 lambda l: l.__setitem__("reserved", False)),  # -> unreserve
        SagaStep("ship", ship_fails,
                 lambda l: l.__setitem__("shipped", False)),
    ]
    result = Saga(steps).run(ledger)
    assert not result.succeeded
    assert result.failed_step == "ship"
    # Compensations ran in REVERSE order for the committed steps (reserve, charge).
    assert result.compensated == ["reserve", "charge"]
    # System rolled back to a consistent state — nothing left half-done.
    assert ledger == {"charged": False, "reserved": False, "shipped": False}
    print("[ok] saga compensated in reverse on failure:", result.compensated)


def demo_anti_patterns() -> None:
    # Airflow is the WRONG pick for a long-running event-driven process...
    assert recommend_orchestrator(
        Requirements(long_running=True, event_driven=True)) != "Airflow"
    # ...and Temporal is the WRONG pick for pure scheduled batch ETL.
    assert recommend_orchestrator(
        Requirements(scheduled_batch=True, needs_backfill=True)) != "Temporal"
    # Streaming is not an orchestration problem.
    assert recommend_orchestrator(
        Requirements(streaming=True)) == "Flink (not an orchestrator)"
    print("[ok] anti-patterns rejected (no Airflow for durable workflows, no"
          " Temporal for batch ETL)")


def main() -> None:
    print("=== Orchestration-pattern decision guide (a MODEL of the CHOICE) ===\n")
    demo_decision_routing()
    print()
    demo_saga_happy_path()
    demo_saga_compensation()
    print()
    demo_anti_patterns()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL SYSTEM DIFFERS
# =============================================================================
# - `recommend_orchestrator` is a teaching heuristic, not a law. Real choices also
#   weigh team expertise, existing infra, cost model, latency SLOs, compliance,
#   and multi-cloud strategy. The axes here are the ones interviewers probe.
# - Real sagas run across SEPARATE services over the network with at-least-once
#   messaging; compensations can themselves fail and must be retried/escalated
#   (the genuinely hard part). Our Saga is a synchronous in-process list.
# - Step Functions, Temporal, Airflow, and a saga are not mutually exclusive: a
#   saga is a PATTERN commonly implemented ON Temporal or Step Functions, and
#   teams run several of these tools side by side for different workloads.
# - Real durability, retries, timeouts, and human-approval callbacks differ in
#   subtle, engine-specific ways (ASL limits, Temporal timeouts, Airflow trigger
#   rules); consult each engine's docs before committing a design.

# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The interview question is "which orchestrator, and why not the others" — know
#   the one-line identity of each: Temporal = durable long-running event-driven
#   workflows; Airflow = scheduled batch DAGs with backfills; Step Functions =
#   AWS-managed serverless state machine; cron+queue = simple periodic jobs; Saga
#   = distributed transaction via compensations.
# - Strongest signals: long-running + event-driven + stateful -> Temporal (or Step
#   Functions on AWS). Scheduled batch over dates + backfill -> Airflow. Streaming
#   -> that's Flink, not an orchestrator. Distributed atomic-ish txn -> Saga.
# - cron+queue is the humble default for simple periodic work, but graduate to a
#   real orchestrator the moment you need branching, long waits, human steps, or
#   backfills — otherwise you rebuild one badly.
# - A Saga trades isolation and strong consistency for availability and EVENTUAL
#   consistency; compensations run in reverse and their FAILURES are the thing to
#   monitor. Don't use a saga when one ACID transaction suffices.
# - Each has its own 3am page: Temporal task-queue backlog, Airflow scheduler
#   heartbeat, Step Functions ExecutionsFailed, cron+queue queue depth / missed
#   runs, Saga compensation failures.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Garcia-Molina, Salem, "Sagas" (1987, ACM SIGMOD) — the original long-
#   lived-transaction model: a sequence of local transactions plus
#   compensations that undo a partial execution —
#   http://www.cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf
# - microservices.io — Saga pattern — orchestration vs choreography and
#   how compensating transactions roll back a partial distributed txn —
#   https://microservices.io/patterns/data/saga.html
# - AWS Step Functions — State machines (Amazon States Language) — the
#   Task/Choice/Parallel/Map/Wait states of a managed, JSON-defined
#   state machine —
#   https://docs.aws.amazon.com/step-functions/latest/dg/concepts-statemachines.html
# =============================================================================
