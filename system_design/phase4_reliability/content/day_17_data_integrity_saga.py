"""
=============================================================================
Day 17 — Data Integrity Across Services: 2PC, Saga, Outbox, Idempotency
=============================================================================

Probed at: Uber, Stripe, Amazon, DoorDash-style loops, DE Shaw, Airbnb.

The classic microservices problem: an order must reserve inventory, charge a
card, and schedule shipping — three SEPARATE services, three SEPARATE databases.
There is no cross-database transaction. This lesson builds the standard answers
IN-PROCESS: a SAGA whose third step fails, triggering COMPENSATION that unwinds
the first two, plus an outbox and idempotency keys.

No real network, no real broker. Services are objects, the "message bus" is a
list. The point is to watch a compensation roll a saga back and to see an
idempotency key swallow a duplicate.

-----------------------------------------------------------------------------
WHY NOT JUST ONE BIG TRANSACTION?
-----------------------------------------------------------------------------
A single ACID transaction needs one database. Across services you have N
databases and no shared transaction manager you'd want in the hot path. So you
need a protocol to keep N stores CONSISTENT without a distributed lock.

-----------------------------------------------------------------------------
2PC (TWO-PHASE COMMIT) — and why it BLOCKS
-----------------------------------------------------------------------------
A coordinator asks every participant to PREPARE (phase 1): each does the work,
locks the rows, and votes yes/no. If all vote yes, the coordinator says COMMIT
(phase 2); any no -> ABORT everywhere. It gives atomicity, BUT:

  - It is BLOCKING: between prepare and commit, participants hold LOCKS. If the
    coordinator crashes after everyone voted yes, participants are stuck holding
    locks, unable to unilaterally commit or abort — they wait (in-doubt).
  - It is synchronous and couples availability: one slow/dead participant stalls
    the whole commit. Latency = the slowest participant.

That's why 2PC is avoided across microservices / the internet. It's fine INSIDE
a single database or a tightly-coupled cluster, not across service boundaries.

    Coordinator: PREPARE? --> [Inv] yes  [Pay] yes  [Ship] yes
                 COMMIT!   --> all commit
                 (coordinator dies here -> participants block holding locks)

-----------------------------------------------------------------------------
SAGA — the microservices answer
-----------------------------------------------------------------------------
A saga is a sequence of LOCAL transactions, one per service. Each step commits
its OWN database immediately (no held locks). If a later step fails, you run
COMPENSATING transactions to semantically UNDO the earlier committed steps —
in reverse order. A saga trades ATOMICITY for eventual consistency: there is a
window where step 1 committed but step 3 hasn't; a compensation closes it.

  Forward : ReserveInventory -> ChargeCard -> ScheduleShipping
  If ScheduleShipping FAILS:
  Compensate (reverse): RefundCard -> ReleaseInventory

Compensations are not rollbacks — the data was really committed and maybe seen.
A "refund" is a NEW transaction that offsets the charge; it must be designed per
step (you can't un-send an email, so you send an apology).

TWO COORDINATION STYLES:
  - CHOREOGRAPHY: no central brain. Each service listens for events and emits
    the next event. Decentralized, loosely coupled, but the flow is implicit and
    hard to follow as steps grow ("who publishes what?").
  - ORCHESTRATION: a central ORCHESTRATOR tells each service what to do next and
    drives compensation on failure. The flow is explicit and easy to reason
    about/monitor; the orchestrator is a component you must build and scale.

-----------------------------------------------------------------------------
THE OUTBOX PATTERN — atomically "update DB and publish event"
-----------------------------------------------------------------------------
A step must both change its DB AND publish an event ("order placed"). If it
writes the DB then the broker call fails, you've lost the event; if it publishes
then the DB write fails, you've emitted a phantom event. There's no transaction
across DB + broker. THE OUTBOX: in the SAME local DB transaction, write the
business row AND an "outbox" row. A separate relay reads committed outbox rows
and publishes them, marking them sent. The DB write and the event are now atomic
(both or neither), and the relay guarantees AT-LEAST-ONCE delivery.

-----------------------------------------------------------------------------
IDEMPOTENCY & "EXACTLY-ONCE" IS A MYTH
-----------------------------------------------------------------------------
Networks force a choice: at-most-once (may lose) or at-least-once (may DUPLICATE).
You almost always pick at-least-once (retry until acked) — which means duplicates
WILL happen. "Exactly-once" processing is really:

        at-least-once delivery  +  idempotent handlers  =  exactly-once EFFECT

An IDEMPOTENCY KEY is a client-supplied unique id per logical operation. The
server records "I already processed key K -> result R"; a retry with the same K
returns the stored result instead of doing the work again. This is exactly how
Stripe's `Idempotency-Key` header makes "charge $10" safe to retry.

-----------------------------------------------------------------------------
WHY THIS MATTERS / THE GOTCHA
-----------------------------------------------------------------------------
The gotcha: someone reaches for 2PC across services (blocking, brittle) or claims
"exactly-once delivery" (impossible). The senior answer: local transactions +
saga with compensations, outbox for atomic publish, idempotency keys so
at-least-once retries are safe. Say "exactly-once is at-least-once + idempotency."
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


# --- Services, each with its OWN local store (no shared transaction) ---------

class InventoryService:
    def __init__(self):
        self.reserved: dict[str, int] = {}

    def reserve(self, order_id: str, qty: int) -> None:
        self.reserved[order_id] = self.reserved.get(order_id, 0) + qty

    def release(self, order_id: str, qty: int) -> None:      # compensation
        self.reserved[order_id] = self.reserved.get(order_id, 0) - qty


class PaymentService:
    def __init__(self):
        self.charged: dict[str, int] = {}

    def charge(self, order_id: str, amount: int) -> None:
        self.charged[order_id] = amount

    def refund(self, order_id: str, amount: int) -> None:    # compensation
        self.charged.pop(order_id, None)


class ShippingService:
    """Deterministically fails when `always_fail` is set — this is the step that
    forces the saga to compensate."""

    def __init__(self, always_fail: bool = False):
        self.always_fail = always_fail
        self.scheduled: set[str] = set()

    def schedule(self, order_id: str) -> None:
        if self.always_fail:
            raise RuntimeError("shipping provider unavailable")
        self.scheduled.add(order_id)

    def cancel(self, order_id: str) -> None:                 # compensation
        self.scheduled.discard(order_id)


# --- Saga orchestrator (explicit steps + compensations) ---------------------

@dataclass
class SagaStep:
    name: str
    action: Callable[[], None]
    compensation: Callable[[], None]


@dataclass
class SagaOrchestrator:
    """Runs steps forward; on failure, runs compensations for the steps that DID
    commit, in REVERSE order. Returns a log so tests can assert the unwind."""

    steps: list[SagaStep] = field(default_factory=list)
    log: list[str] = field(default_factory=list)

    def add(self, step: SagaStep) -> "SagaOrchestrator":
        self.steps.append(step)
        return self

    def run(self) -> bool:
        """Execute the saga. Returns True if it fully committed, False if it had
        to compensate. Never raises for a business failure — a saga's job is to
        end in a CONSISTENT state either way."""
        completed: list[SagaStep] = []
        for step in self.steps:
            try:
                step.action()
                self.log.append(f"do:{step.name}")
                completed.append(step)
            except Exception as exc:
                self.log.append(f"fail:{step.name}:{exc}")
                # Compensate the already-committed steps in reverse order.
                for done in reversed(completed):
                    done.compensation()
                    self.log.append(f"compensate:{done.name}")
                return False
        return True


# --- Outbox pattern: atomic (business write + event) in one local txn -------

@dataclass
class OutboxDB:
    """A stand-in for one service's DB with a business table and an outbox table
    written in the SAME transaction. `apply_txn` models the atomic local commit
    (both dicts updated together, or neither)."""

    rows: dict[str, object] = field(default_factory=dict)
    outbox: list[dict] = field(default_factory=list)

    def apply_txn(self, key: str, value: object, event: dict) -> None:
        """Atomic local transaction: write the business row AND the outbox row
        together. In a real DB these are one COMMIT; here, one function call."""
        self.rows[key] = value
        self.outbox.append({"event": event, "sent": False})


class OutboxRelay:
    """Polls committed outbox rows and publishes them to the bus, marking them
    sent. Guarantees AT-LEAST-ONCE delivery (a crash after publish but before
    marking sent -> republish; consumers must be idempotent)."""

    def __init__(self, db: OutboxDB, bus: list):
        self.db = db
        self.bus = bus

    def relay_once(self) -> int:
        published = 0
        for row in self.db.outbox:
            if not row["sent"]:
                self.bus.append(row["event"])
                row["sent"] = True
                published += 1
        return published


# --- Idempotency key store ---------------------------------------------------

class IdempotentProcessor:
    """Records key -> result so a retried operation with the SAME key returns the
    stored result instead of re-executing. This is 'exactly-once EFFECT' over an
    at-least-once channel."""

    def __init__(self):
        self._seen: dict[str, object] = {}
        self.executions = 0                        # how many times work ran

    def process(self, key: str, work: Callable[[], object]) -> object:
        if key in self._seen:
            return self._seen[key]                 # duplicate: return cached
        result = work()
        self.executions += 1
        self._seen[key] = result
        return result


# --- Importable helper -------------------------------------------------------

def exactly_once_is(delivery: str, handler: str) -> str:
    """Return the crisp interview phrasing. The only valid recipe for an
    exactly-once EFFECT is at-least-once delivery + an idempotent handler."""
    if delivery == "at-least-once" and handler == "idempotent":
        return "exactly-once EFFECT"
    if delivery == "at-most-once":
        return "may LOSE messages (no exactly-once)"
    return "duplicates possible (handler not idempotent)"


# --- Demos ------------------------------------------------------------------

def build_order_saga(inv: InventoryService, pay: PaymentService,
                     ship: ShippingService, order_id: str) -> SagaOrchestrator:
    """Assemble the reserve -> charge -> ship saga with its compensations.
    Importable so the exercise/tests can reuse it."""
    return (SagaOrchestrator()
            .add(SagaStep("reserve",
                          lambda: inv.reserve(order_id, 1),
                          lambda: inv.release(order_id, 1)))
            .add(SagaStep("charge",
                          lambda: pay.charge(order_id, 999),
                          lambda: pay.refund(order_id, 999)))
            .add(SagaStep("ship",
                          lambda: ship.schedule(order_id),
                          lambda: ship.cancel(order_id))))


def demo_saga_happy_path() -> None:
    inv, pay, ship = InventoryService(), PaymentService(), ShippingService()
    saga = build_order_saga(inv, pay, ship, "order-1")
    assert saga.run() is True
    assert inv.reserved["order-1"] == 1
    assert pay.charged["order-1"] == 999
    assert "order-1" in ship.scheduled
    assert saga.log == ["do:reserve", "do:charge", "do:ship"]
    print("[ok] saga happy path: all three local transactions committed")


def demo_saga_compensation_on_failure() -> None:
    """Shipping fails after inventory + payment committed. The saga must UNWIND
    them (refund, then release) in reverse order, ending consistent."""
    inv, pay = InventoryService(), PaymentService()
    ship = ShippingService(always_fail=True)       # step 3 will fail
    saga = build_order_saga(inv, pay, ship, "order-2")

    committed = saga.run()
    assert committed is False                       # saga did NOT fully commit
    # Compensations ran in reverse: refund then release.
    assert pay.charged.get("order-2") is None       # payment refunded
    assert inv.reserved.get("order-2") == 0         # inventory released
    assert "order-2" not in ship.scheduled          # never shipped
    assert saga.log == [
        "do:reserve", "do:charge",
        "fail:ship:shipping provider unavailable",
        "compensate:charge", "compensate:reserve",
    ]
    print("[ok] saga compensation: ship failed -> refund + release, back to "
          "consistent (reverse order)")


def demo_outbox_atomic_publish() -> None:
    """The business write and the event are one atomic local txn; the relay then
    delivers at-least-once."""
    db = OutboxDB()
    bus: list = []
    relay = OutboxRelay(db, bus)

    db.apply_txn("order-3", {"status": "placed"},
                 event={"type": "OrderPlaced", "id": "order-3"})
    # Row and event are committed together (both present).
    assert db.rows["order-3"] == {"status": "placed"}
    assert len(db.outbox) == 1 and db.outbox[0]["sent"] is False

    assert relay.relay_once() == 1                  # published one event
    assert bus == [{"type": "OrderPlaced", "id": "order-3"}]
    # Idempotent relay: running again publishes nothing (already sent).
    assert relay.relay_once() == 0
    print("[ok] outbox: business row + event committed atomically, relayed once")


def demo_idempotency_swallows_duplicate() -> None:
    """At-least-once retries hit the server twice with the same key; the work
    runs ONCE, the retry returns the cached result (exactly-once effect)."""
    proc = IdempotentProcessor()
    charges = {"count": 0}

    def do_charge() -> str:
        charges["count"] += 1
        return "charge-receipt"

    key = "idem-key-abc"
    first = proc.process(key, do_charge)
    duplicate = proc.process(key, do_charge)        # network retry, same key
    assert first == duplicate == "charge-receipt"
    assert charges["count"] == 1                     # work ran exactly ONCE
    assert proc.executions == 1
    print("[ok] idempotency key: duplicate retry -> work ran once (exactly-once "
          "effect)")


def demo_exactly_once_phrasing() -> None:
    assert exactly_once_is("at-least-once", "idempotent") == "exactly-once EFFECT"
    assert "LOSE" in exactly_once_is("at-most-once", "idempotent")
    assert "duplicates" in exactly_once_is("at-least-once", "naive")
    print("[ok] phrasing: exactly-once = at-least-once delivery + idempotent handler")


def main() -> None:
    demo_saga_happy_path()
    demo_saga_compensation_on_failure()
    demo_outbox_atomic_publish()
    demo_idempotency_swallows_duplicate()
    demo_exactly_once_phrasing()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - No cross-service ACID transaction exists. 2PC gives atomicity but BLOCKS:
#   participants hold locks between prepare and commit, and a coordinator crash
#   leaves them in-doubt. Fine inside one DB, avoided across services.
# - SAGA = a chain of LOCAL transactions, each committing its own DB immediately;
#   a later failure triggers COMPENSATING transactions that semantically undo the
#   earlier ones in REVERSE order. Trades atomicity for eventual consistency.
# - Compensations are new offsetting transactions, not rollbacks (the data was
#   really committed). Design one per step; some acts (sent email) can only be
#   apologized for, not undone.
# - Orchestration (central brain, explicit/monitorable flow) vs choreography
#   (event-driven, decoupled but implicit). Orchestration scales better to many
#   steps and complex compensation.
# - OUTBOX makes 'update DB + publish event' atomic: write the business row and
#   an outbox row in ONE local txn; a relay publishes committed outbox rows
#   at-least-once. Kills both lost events and phantom events.
# - 'Exactly-once' delivery is a myth: you pick at-least-once (may duplicate) and
#   add IDEMPOTENCY KEYS so a retry returns the stored result. exactly-once
#   EFFECT = at-least-once delivery + idempotent handler. Ties back to Day 16
#   retries being safe only on idempotent operations.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Garcia-Molina & Salem, "Sagas" (1987, ACM SIGMOD) — the origin of the
#   long-lived transaction unwound by per-step COMPENSATIONS —
#   https://www.cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf
# - microservices.io — Saga pattern (Chris Richardson): orchestration vs
#   choreography and compensating transactions —
#   https://microservices.io/patterns/data/saga.html
# - microservices.io — Transactional Outbox pattern: write the business
#   row and an outbox row in one local txn, then relay the event —
#   https://microservices.io/patterns/data/transactional-outbox.html
# =============================================================================
