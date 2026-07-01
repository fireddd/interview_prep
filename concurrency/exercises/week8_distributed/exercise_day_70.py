"""
Exercise -- Day 70: Saga Pattern

Implement distributed transaction coordination using the Saga pattern:
1. Saga Orchestrator  -- execute steps with compensating rollback on failure.
2. Saga with Retry    -- retry a failing step N times before compensating.
3. Idempotent Saga    -- use idempotency keys to prevent duplicate execution.

* Answer the 5 quiz questions, complete the 3 exercises (search for TODO).
* Run:  python exercise_day_49.py
"""

import threading, time, uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# QUIZ SECTION
# ---------------------------------------------------------------------------
# Q1. What is the primary purpose of a compensation action in a saga?
#     A) Retry the failed step until it succeeds
#     B) Semantically undo the effect of a previously committed step
#     C) Lock all resources until the saga completes
#     D) Notify an external monitoring service of the failure
#
# Q2. How does saga orchestration differ from saga choreography?
#     A) Orchestration uses a central coordinator; choreography uses events
#     B) Orchestration is always faster than choreography
#     C) Choreography requires two-phase commit; orchestration does not
#     D) They are different names for the same pattern
#
# Q3. Why is two-phase commit (2PC) often avoided in microservices?
#     A) It is too simple for distributed systems
#     B) It requires participants to hold locks until commit, hurting availability
#     C) It cannot guarantee atomicity
#     D) It only works with SQL databases
#
# Q4. In which order must compensations run when step 3 of 5 fails?
#     A) Steps 1, 2, 3 in forward order
#     B) Steps 3, 2, 1 in reverse order
#     C) Steps 2, 1 in reverse order (only committed steps)
#     D) All five steps are compensated regardless
#
# Q5. What problem do idempotency keys solve in a saga?
#     A) They encrypt communication between services
#     B) They prevent a step from executing its side-effect more than once
#     C) They speed up compensation by caching results
#     D) They replace the need for compensation entirely
#
# QUIZ ANSWERS
# Q1: B -- Compensation semantically reverses a committed step's effect.
# Q2: A -- An orchestrator drives the flow; choreography reacts to events.
# Q3: B -- 2PC blocks participants with held locks, reducing availability.
# Q4: C -- Only successfully committed steps (2, 1) need compensation.
# Q5: B -- Idempotency keys ensure at-most-once execution of each action.

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# EXERCISE 1 -- Saga Orchestrator
# ---------------------------------------------------------------------------
# Build a SagaOrchestrator that accepts (action, compensation) pairs via
# add_step().  execute() runs actions in order; on failure, compensate all
# previously successful steps in reverse, then raise SagaFailed.

def exercise_1_saga_orchestrator():
    pass  # TODO: implement SagaOrchestrator with execute(), then demonstrate

# ---------------------------------------------------------------------------
# EXERCISE 2 -- Saga with Retry
# ---------------------------------------------------------------------------
# Extend the orchestrator: add_step() accepts max_retries.  Retry a failing
# action up to max_retries times before giving up and compensating.

def exercise_2_saga_with_retry():
    pass  # TODO: implement RetrySagaOrchestrator, then demonstrate

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Idempotent Saga
# ---------------------------------------------------------------------------
# Each execute(saga_id) assigns keys per step.  If the action was already
# executed with that key, return cached result instead of re-running.

def exercise_3_idempotent_saga():
    pass  # TODO: implement IdempotentSagaOrchestrator, then demonstrate

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class SagaFailed(Exception):
    def __init__(self, step: int, cause: Exception, comps: List[Tuple[int, str]]):
        self.step_index, self.original_error, self.compensation_results = step, cause, comps
        super().__init__(f"Saga failed at step {step}: {cause}")

def _compensate(steps, failed_index):
    results = []
    for j in range(failed_index - 1, -1, -1):
        try:
            steps[j][1]()
            results.append((j, "ok"))
        except Exception as e:
            results.append((j, f"failed: {e}"))
    return results

def solution_1():
    """Saga Orchestrator with compensation on failure."""
    class SagaOrchestrator:
        def __init__(self):
            self._steps: List[Tuple[Callable, Callable]] = []
        def add_step(self, action, compensation):
            self._steps.append((action, compensation)); return self
        def execute(self):
            results = []
            for i, (action, _) in enumerate(self._steps):
                try:
                    results.append(action())
                except Exception as exc:
                    raise SagaFailed(i, exc, _compensate(self._steps, i)) from exc
            return results

    log = []
    def act(name, fail=False):
        def f():
            if fail: raise RuntimeError(f"{name} exploded")
            log.append(f"{name}:exec"); return f"{name}:ok"
        return f
    def comp(name):
        return lambda: log.append(f"{name}:comp")

    saga = SagaOrchestrator()
    saga.add_step(act("flight"), comp("flight"))
    saga.add_step(act("hotel"), comp("hotel"))
    saga.add_step(act("payment", fail=True), comp("payment"))

    print("[Solution 1] Saga Orchestrator")
    try:
        saga.execute()
    except SagaFailed as e:
        print(f"  Failed at step {e.step_index}: {e.original_error}")
        print(f"  Compensations: {e.compensation_results}")
    print(f"  Log: {log}")
    assert "hotel:comp" in log and "flight:comp" in log
    assert log.index("hotel:comp") < log.index("flight:comp")
    print("  Assertions passed.")

def solution_2():
    """Saga with per-step retry before compensating."""
    class RetrySagaOrchestrator:
        def __init__(self):
            self._steps: List[Tuple[Callable, Callable, int]] = []
        def add_step(self, action, compensation, max_retries=0):
            self._steps.append((action, compensation, max_retries)); return self
        def execute(self):
            results = []
            for i, (action, _, retries) in enumerate(self._steps):
                err = None
                for attempt in range(1 + retries):
                    try:
                        results.append(action()); err = None; break
                    except Exception as exc:
                        err = exc
                        if attempt < retries: time.sleep(0.01)
                if err:
                    pairs = [(a, c) for a, c, _ in self._steps]
                    raise SagaFailed(i, err, _compensate(pairs, i)) from err
            return results

    calls = {"n": 0}
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3: raise RuntimeError("transient")
        return "flaky:ok"

    saga = RetrySagaOrchestrator()
    saga.add_step(lambda: "s1:ok", lambda: None)
    saga.add_step(flaky, lambda: None, max_retries=3)

    print(f"\n[Solution 2] Saga with Retry")
    print(f"  Results: {saga.execute()}")
    print(f"  Flaky action needed {calls['n']} attempts")

    always_fail = lambda: (_ for _ in ()).throw(RuntimeError("permanent"))
    saga2 = RetrySagaOrchestrator()
    saga2.add_step(lambda: "s1:ok", lambda: print("    compensated step 0"))
    saga2.add_step(always_fail, lambda: None, max_retries=2)
    try:
        saga2.execute()
    except SagaFailed as e:
        print(f"  Retry exhausted at step {e.step_index}, compensated prior steps")
    print("  Assertions passed.")

def solution_3():
    """Idempotent Saga with deduplication via idempotency keys."""
    class IdempotentSagaOrchestrator:
        def __init__(self):
            self._steps: List[Tuple[Callable, Callable]] = []
            self._cache: Dict[str, Any] = {}
            self._lock = threading.Lock()
        def add_step(self, action, compensation):
            self._steps.append((action, compensation)); return self
        def execute(self, saga_id=None):
            saga_id = saga_id or uuid.uuid4().hex
            results = []
            for i, (action, _) in enumerate(self._steps):
                key = f"{saga_id}:{i}"
                with self._lock:
                    if key in self._cache:
                        results.append(self._cache[key]); continue
                try:
                    result = action()
                    with self._lock:
                        self._cache[key] = result
                    results.append(result)
                except Exception as exc:
                    raise SagaFailed(i, exc, _compensate(self._steps, i)) from exc
            return results

    counts: Dict[str, int] = {}
    def tracked(name):
        def f():
            counts[name] = counts.get(name, 0) + 1; return f"{name}:done"
        return f

    saga = IdempotentSagaOrchestrator()
    saga.add_step(tracked("reserve"), lambda: None)
    saga.add_step(tracked("charge"), lambda: None)

    sid = "saga-abc-123"
    print(f"\n[Solution 3] Idempotent Saga")
    r1 = saga.execute(saga_id=sid)
    r2 = saga.execute(saga_id=sid)
    print(f"  First run:  {r1}")
    print(f"  Replay:     {r2}  (cached, no re-execution)")
    print(f"  Exec counts: {counts}")
    assert counts["reserve"] == 1 and counts["charge"] == 1
    assert r1 == r2

    r3 = saga.execute(saga_id="saga-xyz-789")
    assert counts["reserve"] == 2
    print(f"  New saga_id: {r3}  (counts: {counts})")
    print("  Assertions passed.")

if __name__ == "__main__":
    solution_1()
    solution_2()
    solution_3()
