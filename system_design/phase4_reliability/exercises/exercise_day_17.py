"""
Exercise — Day 17: Data Integrity (Saga, Outbox, Idempotency)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement a SAGA orchestrator that runs local-transaction steps forward and, on
a failure, runs the COMPENSATING transactions of the already-committed steps in
REVERSE order — leaving the system consistent. Also implement an idempotency
processor so an at-least-once retry runs the work only once.

Fill in the stubs. A `tests()` asserts the reference. Stdlib only, in-process
(services are objects; the "failure" is injected deterministically).

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is 2PC avoided ACROSS microservices? What specifically does it block on?
Q2. What is a compensating transaction, and why is it NOT the same as a rollback?
Q3. Choreography vs orchestration for a saga — one advantage of each.
Q4. What problem does the OUTBOX pattern solve, and how (one sentence)?
Q5. "We need exactly-once processing." Rewrite that as something actually
    achievable, and name the mechanism.

--- ANSWERS ---
A1. 2PC holds LOCKS between prepare and commit; if the coordinator crashes after
    participants voted yes, they're stuck in-doubt holding those locks, unable to
    commit or abort on their own. It's blocking and couples availability to the
    slowest/least-available participant — unacceptable across service and network
    boundaries.
A2. A compensating transaction is a NEW local transaction that semantically
    undoes a previously COMMITTED step (refund offsets a charge, release offsets
    a reservation). It's not a rollback because the original really committed and
    may have been observed; you can only offset its effect, and some effects
    (a sent email) can't be undone at all.
A3. Choreography: no central component, services react to events — loosely
    coupled, no orchestrator to build/scale. Orchestration: a central
    orchestrator makes the flow explicit and easy to monitor and to drive
    compensation — scales better to many steps and complex failure handling.
A4. It solves the dual-write problem: you can't atomically update your DB AND
    publish to a broker. The outbox writes the business row and an "event" row in
    the SAME local transaction; a relay then publishes committed event rows
    at-least-once — so the DB change and the event are atomic (both or neither).
A5. "At-least-once delivery plus idempotent processing" = an exactly-once EFFECT.
    Mechanism: an idempotency key recorded server-side so a duplicate retry
    returns the stored result instead of re-executing the work.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class SagaStep:
    name: str
    action: Callable[[], None]
    compensation: Callable[[], None]


class SagaOrchestrator:
    def __init__(self):
        # TODO(you): a list of steps and a log of what happened
        raise NotImplementedError

    def add(self, step: SagaStep) -> "SagaOrchestrator":
        # TODO(you): append and return self (chainable)
        raise NotImplementedError

    def run(self) -> bool:
        # TODO(you): run each step's action, recording "do:<name>". On exception,
        # record "fail:<name>:<err>", then compensate the completed steps in
        # REVERSE order recording "compensate:<name>", and return False.
        # If all steps succeed, return True. Never raise for a business failure.
        raise NotImplementedError


class IdempotentProcessor:
    def __init__(self):
        # TODO(you): key -> result cache; an executions counter
        raise NotImplementedError

    def process(self, key: str, work: Callable[[], object]) -> object:
        # TODO(you): if key seen, return the cached result; else run work(),
        # count it, cache and return.
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

@dataclass
class _RefSaga:
    steps: list = field(default_factory=list)
    log: list = field(default_factory=list)

    def add(self, step):
        self.steps.append(step)
        return self

    def run(self) -> bool:
        done = []
        for step in self.steps:
            try:
                step.action()
                self.log.append(f"do:{step.name}")
                done.append(step)
            except Exception as exc:
                self.log.append(f"fail:{step.name}:{exc}")
                for d in reversed(done):
                    d.compensation()
                    self.log.append(f"compensate:{d.name}")
                return False
        return True


class _RefIdem:
    def __init__(self):
        self._seen = {}
        self.executions = 0

    def process(self, key, work):
        if key in self._seen:
            return self._seen[key]
        result = work()
        self.executions += 1
        self._seen[key] = result
        return result


# --- Toy services for the tests ---------------------------------------------

class _Inv:
    def __init__(self):
        self.reserved = {}

    def reserve(self, oid, q):
        self.reserved[oid] = self.reserved.get(oid, 0) + q

    def release(self, oid, q):
        self.reserved[oid] = self.reserved.get(oid, 0) - q


class _Pay:
    def __init__(self):
        self.charged = {}

    def charge(self, oid, amt):
        self.charged[oid] = amt

    def refund(self, oid, amt):
        self.charged.pop(oid, None)


class _Ship:
    def __init__(self, fail=False):
        self.fail = fail
        self.scheduled = set()

    def schedule(self, oid):
        if self.fail:
            raise RuntimeError("shipping down")
        self.scheduled.add(oid)

    def cancel(self, oid):
        self.scheduled.discard(oid)


def _build(inv, pay, ship, oid) -> _RefSaga:
    return (_RefSaga()
            .add(SagaStep("reserve",
                          lambda: inv.reserve(oid, 1),
                          lambda: inv.release(oid, 1)))
            .add(SagaStep("charge",
                          lambda: pay.charge(oid, 999),
                          lambda: pay.refund(oid, 999)))
            .add(SagaStep("ship",
                          lambda: ship.schedule(oid),
                          lambda: ship.cancel(oid))))


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # Happy path: all commit, no compensation.
    inv, pay, ship = _Inv(), _Pay(), _Ship()
    saga = _build(inv, pay, ship, "o1")
    assert saga.run() is True
    assert inv.reserved["o1"] == 1 and pay.charged["o1"] == 999
    assert "o1" in ship.scheduled
    assert saga.log == ["do:reserve", "do:charge", "do:ship"]

    # Failure at ship -> compensate charge then reserve (reverse order).
    inv2, pay2 = _Inv(), _Pay()
    ship2 = _Ship(fail=True)
    saga2 = _build(inv2, pay2, ship2, "o2")
    assert saga2.run() is False
    assert pay2.charged.get("o2") is None       # refunded
    assert inv2.reserved.get("o2") == 0         # released
    assert "o2" not in ship2.scheduled
    assert saga2.log == [
        "do:reserve", "do:charge", "fail:ship:shipping down",
        "compensate:charge", "compensate:reserve",
    ]

    # Idempotency: a duplicate key runs the work only once.
    proc = _RefIdem()
    n = {"c": 0}

    def work():
        n["c"] += 1
        return "receipt"

    a = proc.process("k1", work)
    b = proc.process("k1", work)                # retry, same key
    assert a == b == "receipt"
    assert n["c"] == 1 and proc.executions == 1
    # A different key does run again.
    proc.process("k2", work)
    assert n["c"] == 2

    print("All tests passed.")


if __name__ == "__main__":
    tests()
