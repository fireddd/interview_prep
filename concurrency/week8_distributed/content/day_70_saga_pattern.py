"""
Day 70: Saga Pattern
========================================

Topics Covered:
    distributed transactions, compensation, orchestration

1. What Is the Saga Pattern?
   --------------------------
   In a monolithic database you can wrap multiple operations in a single
   ACID transaction.  In a distributed system each service owns its own
   data store, so a single cross-service "transaction" must be broken
   into a sequence of LOCAL transactions -- each one performed by a
   different service.  If any step fails, the earlier steps must be
   UNDONE by running compensating actions in reverse order.

       Service A       Service B       Service C
       ---------       ---------       ---------
       T1  -------->   T2  -------->   T3   (forward flow)
                                        X   (T3 fails!)
                       C2  <--------   ...  (compensate T2)
       C1  <--------   ...             ...  (compensate T1)

   Each Ti is a local transaction; each Ci is its compensation.

2. Orchestration vs. Choreography
   --------------------------------
   There are two ways to coordinate a saga:

   a) Orchestration -- a central SAGA COORDINATOR tells each service
      what to do and listens for the result:

        +------------------+
        | Saga Orchestrator |
        +--------+---------+
                 |
         step 1  |  step 2       step 3
         +-------+--------+--------+
         v       v        v        v
       Svc-A   Svc-B    Svc-C   Svc-D

   b) Choreography -- each service publishes an event when it finishes,
      and the next service reacts to that event.  No central controller.

        Svc-A --event--> Svc-B --event--> Svc-C --event--> Svc-D

   This lesson focuses on orchestration because it is easier to reason
   about and debug.

3. Compensation Actions
   ----------------------
   A compensation is NOT a simple "undo".  It is a SEMANTIC REVERSE:

       Forward action         Compensation
       --------------         ------------
       Reserve hotel    -->   Cancel reservation
       Charge card      -->   Issue refund
       Ship item        -->   Create return label

   Compensations must be IDEMPOTENT -- safe to retry if the compensating
   call itself fails.

4. Saga State Machine
   --------------------
   The orchestrator maintains a state machine for every saga instance:

       STARTED --> STEP_1_DONE --> STEP_2_DONE --> ... --> COMPLETED
                        |               |
                        v               v
                   COMPENSATING_2  COMPENSATING_1 --> FAILED

   Each transition is triggered by a success or failure response from
   the service that executed the step.

5. Concurrency Concerns
   ----------------------
   Multiple sagas can run at the same time.  Because each step is a
   local transaction with no global lock, two sagas may interleave.
   Common mitigations:
     - Semantic locks (a "pending" flag on the resource)
     - Commutative updates (order does not matter)
     - Pessimistic views (read your own writes)

6. Why Not Two-Phase Commit?
   ---------------------------
   Two-phase commit (2PC) requires ALL participants to hold locks until
   the coordinator decides.  This is fragile (coordinator crash = stuck
   locks) and slow.  Sagas trade isolation for availability: each step
   commits immediately, and the saga pattern tolerates partial failure
   through compensation rather than global rollback.

    INTERVIEW: "What is the saga pattern and how does it differ from 2PC?" -->
    A saga breaks a distributed transaction into a sequence of local
    transactions, each on its own service.  If step N fails, compensating
    actions are run in reverse order (step N-1 compensation, then N-2,
    etc.).  Unlike 2PC, no global lock is held -- each step commits
    immediately.  This trades isolation for availability: intermediate
    states are visible to other transactions.  2PC is stronger
    (serializability) but fragile -- a coordinator crash leaves locks
    stuck.  Sagas are weaker but far more resilient to partial failures.

    INTERVIEW: "How do you handle failures in the compensation itself?" -->
    Compensation actions must be idempotent -- safe to retry.  If a
    compensation fails, you retry with exponential backoff.  If it still
    fails, the saga enters a "stuck" state requiring manual intervention
    (alert ops, write to an error log).  Practically, you also attach a
    unique saga ID so every step and compensation can be deduplicated,
    ensuring at-least-once semantics without double-processing.
"""

import threading
import time
import random
import enum
import uuid
from collections import OrderedDict


# ---------------------------------------------------------------------------
# Shared infrastructure for the demos
# ---------------------------------------------------------------------------

class StepStatus(enum.Enum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    COMPENSATED = "COMPENSATED"


class SagaStep:
    """One forward action plus its compensating action."""

    def __init__(self, name, action, compensation):
        self.name = name
        self.action = action            # callable() -> bool
        self.compensation = compensation  # callable() -> bool
        self.status = StepStatus.PENDING


# ===================================================================
# DEMO 1 -- Basic Saga Orchestrator (single-threaded, happy path)
# ===================================================================

def demo_basic_saga_orchestrator():
    """Show a saga that executes three steps in order.  All succeed."""
    print("=" * 60)
    print("DEMO: Basic Saga Orchestrator (happy path)")
    print("=" * 60)

    log = []

    def reserve_hotel():
        log.append("reserved hotel")
        print("  [Hotel]   Room reserved")
        return True

    def cancel_hotel():
        log.append("cancelled hotel")
        print("  [Hotel]   Reservation cancelled (compensated)")
        return True

    def charge_card():
        log.append("charged card")
        print("  [Payment] Card charged $200")
        return True

    def refund_card():
        log.append("refunded card")
        print("  [Payment] $200 refunded (compensated)")
        return True

    def book_flight():
        log.append("booked flight")
        print("  [Flight]  Seat booked")
        return True

    def cancel_flight():
        log.append("cancelled flight")
        print("  [Flight]  Booking cancelled (compensated)")
        return True

    steps = [
        SagaStep("Reserve Hotel", reserve_hotel, cancel_hotel),
        SagaStep("Charge Card", charge_card, refund_card),
        SagaStep("Book Flight", book_flight, cancel_flight),
    ]

    print("\n-- Executing saga (all steps succeed) --")
    completed = []
    for step in steps:
        ok = step.action()
        if ok:
            step.status = StepStatus.SUCCESS
            completed.append(step)
        else:
            step.status = StepStatus.FAILED
            break

    if len(completed) == len(steps):
        print("\n  Saga COMPLETED successfully.")
    print(f"  Action log: {log}")
    print()


# ===================================================================
# DEMO 2 -- Saga with Compensation on Failure
# ===================================================================

def demo_saga_compensation():
    """The third step fails, so the orchestrator compensates earlier steps
    in reverse order."""
    print("=" * 60)
    print("DEMO: Saga Compensation on Failure")
    print("=" * 60)

    log = []

    def reserve_hotel():
        log.append("reserved hotel")
        print("  [Hotel]   Room reserved")
        return True

    def cancel_hotel():
        log.append("cancelled hotel")
        print("  [Hotel]   Reservation cancelled (compensated)")
        return True

    def charge_card():
        log.append("charged card")
        print("  [Payment] Card charged $200")
        return True

    def refund_card():
        log.append("refunded card")
        print("  [Payment] $200 refunded (compensated)")
        return True

    def book_flight_fails():
        log.append("flight FAILED")
        print("  [Flight]  ERROR -- no seats available!")
        return False

    def cancel_flight():
        log.append("cancelled flight")
        print("  [Flight]  Booking cancelled (compensated)")
        return True

    steps = [
        SagaStep("Reserve Hotel", reserve_hotel, cancel_hotel),
        SagaStep("Charge Card", charge_card, refund_card),
        SagaStep("Book Flight", book_flight_fails, cancel_flight),
    ]

    print("\n-- Executing saga (step 3 will fail) --")
    completed = []
    failed = False
    for step in steps:
        ok = step.action()
        if ok:
            step.status = StepStatus.SUCCESS
            completed.append(step)
        else:
            step.status = StepStatus.FAILED
            failed = True
            print(f"\n  Step '{step.name}' failed -- starting compensation...")
            break

    if failed:
        for step in reversed(completed):
            step.compensation()
            step.status = StepStatus.COMPENSATED

    print(f"\n  Final action log: {log}")
    print(f"  Step statuses: "
          f"{[(s.name, s.status.value) for s in steps]}")
    print()


# ===================================================================
# DEMO 3 -- Concurrent Saga Orchestrator with Threads
# ===================================================================

class SagaOrchestrator:
    """A reusable orchestrator that runs a saga and compensates on failure.
    Each saga instance runs in its own thread."""

    def __init__(self, saga_id, steps):
        self.saga_id = saga_id
        self.steps = steps
        self.completed = []
        self.outcome = None  # "COMPLETED" or "ROLLED_BACK"
        self.lock = threading.Lock()

    def execute(self):
        for step in self.steps:
            time.sleep(random.uniform(0.01, 0.05))  # simulate latency
            ok = step.action()
            with self.lock:
                if ok:
                    step.status = StepStatus.SUCCESS
                    self.completed.append(step)
                else:
                    step.status = StepStatus.FAILED
                    self._compensate()
                    self.outcome = "ROLLED_BACK"
                    return
        self.outcome = "COMPLETED"

    def _compensate(self):
        for step in reversed(self.completed):
            step.compensation()
            step.status = StepStatus.COMPENSATED


def demo_concurrent_sagas():
    """Run multiple saga instances concurrently, each in its own thread.
    Some sagas succeed; others hit a random failure and compensate."""
    print("=" * 60)
    print("DEMO: Concurrent Saga Instances (threaded)")
    print("=" * 60)

    output_lock = threading.Lock()

    def make_action(saga_id, name, fail=False):
        def action():
            with output_lock:
                if fail:
                    print(f"  [Saga-{saga_id}] {name}: FAILED")
                else:
                    print(f"  [Saga-{saga_id}] {name}: ok")
            return not fail
        return action

    def make_comp(saga_id, name):
        def comp():
            with output_lock:
                print(f"  [Saga-{saga_id}] {name}: compensated")
            return True
        return comp

    orchestrators = []
    for i in range(1, 5):
        fail_at = random.choice([None, 2, 3])  # randomly fail or succeed
        steps = []
        for j, sname in enumerate(["Reserve", "Charge", "Ship"], start=1):
            should_fail = (fail_at == j)
            steps.append(SagaStep(
                sname,
                make_action(i, sname, fail=should_fail),
                make_comp(i, sname),
            ))
        orchestrators.append(SagaOrchestrator(saga_id=i, steps=steps))

    print(f"\n-- Launching {len(orchestrators)} sagas concurrently --\n")
    threads = []
    for orch in orchestrators:
        t = threading.Thread(target=orch.execute, name=f"Saga-{orch.saga_id}")
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    print("\n-- Results --")
    for orch in orchestrators:
        statuses = [(s.name, s.status.value) for s in orch.steps]
        print(f"  Saga-{orch.saga_id}: {orch.outcome}  {statuses}")
    print()


# ===================================================================
# DEMO 4 -- Saga with Retry and Idempotency
# ===================================================================

def demo_saga_retry_idempotent():
    """Demonstrate retrying a flaky step up to N times before declaring
    failure, and show how idempotent compensations handle double-calls."""
    print("=" * 60)
    print("DEMO: Saga with Retry and Idempotent Compensation")
    print("=" * 60)

    call_counts = {"charge": 0, "refund": 0}

    def flaky_charge():
        """Succeeds on the 3rd attempt."""
        call_counts["charge"] += 1
        attempt = call_counts["charge"]
        if attempt < 3:
            print(f"  [Payment] Charge attempt {attempt} -- transient error")
            return False
        print(f"  [Payment] Charge attempt {attempt} -- SUCCESS")
        return True

    def idempotent_refund():
        """Safe to call multiple times; only refunds once."""
        call_counts["refund"] += 1
        n = call_counts["refund"]
        if n == 1:
            print(f"  [Payment] Refund issued (call #{n})")
        else:
            print(f"  [Payment] Refund already issued, no-op (call #{n})")
        return True

    MAX_RETRIES = 4

    print("\n-- Step with retry logic --")
    success = False
    for attempt in range(1, MAX_RETRIES + 1):
        if flaky_charge():
            success = True
            break
        time.sleep(0.02)

    if success:
        print("  Charge succeeded after retries.\n")
    else:
        print("  Charge failed after all retries.\n")

    print("-- Idempotent compensation (called 3 times) --")
    for _ in range(3):
        idempotent_refund()

    print(f"\n  Total charge attempts: {call_counts['charge']}")
    print(f"  Total refund calls:    {call_counts['refund']}  "
          "(only first one performed real work)")
    print()


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("DAY 70: SAGA PATTERN")
    print("*" * 60)
    print()

    demo_basic_saga_orchestrator()
    demo_saga_compensation()
    demo_concurrent_sagas()
    demo_saga_retry_idempotent()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. A saga splits a distributed transaction into a sequence of local
     transactions, each with a matching compensating action.

  2. If any step fails, already-completed steps are compensated in
     REVERSE order -- this is the core reliability guarantee.

  3. An orchestrator coordinates the saga centrally, making the flow
     easy to follow, debug, and extend with retry/timeout logic.

  4. Compensations must be IDEMPOTENT so they can be safely retried
     if the compensation call itself fails or times out.

  5. Multiple sagas can run concurrently.  Because there is no global
     lock, you may need semantic locks or commutative updates to handle
     interleaving safely.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Garcia-Molina & Salem, "Sagas" (1987, PDF) — the original paper: long-
#   lived transactions as a sequence of steps with compensating actions —
#   https://www.cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf
# - microservices.io, "Saga pattern" — orchestration vs choreography, and
#   how sagas replace 2PC across service-owned databases —
#   https://microservices.io/patterns/data/saga.html
# =============================================================================
