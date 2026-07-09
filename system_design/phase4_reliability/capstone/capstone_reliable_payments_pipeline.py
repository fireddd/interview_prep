"""
=============================================================================
CAPSTONE — A Reliable Payments Pipeline (the reliability toolkit, proven)
=============================================================================

Probed at: Stripe, Uber, Amazon, DoorDash, DE Shaw, Airbnb — the "make it not
lose money when things fail" round, where every follow-up is a failure mode.

This capstone ties Phase 4 (Days 14-17b) together by building the RELIABILITY
spine of a payments service and proving each guarantee against a real failure.
The theme: money must not be lost, double-spent, or silently dropped, even when
replicas partition, dependencies melt, processes crash mid-write, or events get
redelivered. Each claim is backed by a runnable model:

  - QUORUMS (Day 15): R + W > N guarantees a read quorum intersects the write
    quorum (read-your-writes); W = floor(N/2)+1 lets a majority partition commit
    while the minority CANNOT (no split-brain). Asserted over several (N,R,W)
    combos, including one that violates R+W>N and returns stale.
  - FAULT TOLERANCE (Day 16): a circuit breaker driven CLOSED->OPEN->HALF_OPEN->
    CLOSED; exponential backoff + FULL JITTER (seeded RNG) that spreads retries
    vs a synchronized thundering herd; a bulkhead that caps one dependency's
    concurrency so its hang can't starve a healthy dependency.
  - DUAL-WRITE (Day 17): writing the payment row to the DB and publishing to a
    queue non-atomically LOSES the event on a crash between them. Reproduced,
    then fixed with a transactional OUTBOX (row + event in ONE sqlite3 txn) plus
    a relay — no event lost across a crash, at-least-once so consumers dedupe.
  - SAGA (Day 17): reserve funds -> reserve inventory -> ship; ship fails ->
    compensate in reverse. Final state asserted clean.
  - CDC (Day 17b): a reader that crashes before committing its offset redelivers
    on restart (at-least-once); an idempotent store dedupes -> exactly-once
    effect. Both asserted.

The sqlite3 outbox uses a REAL local transaction (an in-memory DB) so the
"atomic row + event" boundary is genuine, not a Python dict. Everything else is
an in-process model: partitions are booleans, the clock is injected, randomness
is seeded with random.Random(1234). No network. Exits 0.
=============================================================================
"""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field
from typing import Callable, List, Optional


# --- Day 15: quorum intersection math ----------------------------------------

def read_sees_write(n: int, r: int, w: int) -> bool:
    """Does every R-read quorum intersect every W-write quorum? True iff
    R + W > N (pigeonhole: two subsets of an N-set that together exceed N must
    share a member). This is read-your-writes for the same coordinator."""
    return r + w > n


def minority_can_commit(n: int, w: int, partition_size: int) -> bool:
    """Can a partition of `partition_size` nodes gather W write-acks? With
    W = floor(N/2)+1, only a MAJORITY partition can — so at most one side of any
    split commits, which is why there is no split-brain."""
    return partition_size >= w


class QuorumRegister:
    """N replicas holding (version, value). A write lands on a chosen W-subset;
    a read gathers a chosen R-subset and returns the highest version it sees."""

    def __init__(self, n: int):
        self.n = n
        self._replicas: List[Optional[tuple[int, str]]] = [None] * n
        self._version = 0

    def write_to(self, indices: List[int], value: str) -> int:
        self._version += 1
        for i in indices:
            self._replicas[i] = (self._version, value)
        return self._version

    def read_from(self, indices: List[int]) -> Optional[str]:
        seen = [self._replicas[i] for i in indices if self._replicas[i] is not None]
        if not seen:
            return None
        return max(seen, key=lambda vv: vv[0])[1]   # highest version wins


# --- Day 16: circuit breaker + backoff/jitter + bulkhead ---------------------

class FakeClock:
    def __init__(self, start: float = 0.0):
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds


class CircuitOpenError(RuntimeError):
    """The breaker is OPEN — the call fails fast without touching the dependency."""


@dataclass
class CircuitBreaker:
    """CLOSED (count consecutive failures) -> OPEN at `fail_threshold` (fail fast
    for `cooldown`) -> HALF_OPEN (probe) -> CLOSED after `success_threshold`
    successes, or back to OPEN on a failed probe. Clock is injected."""

    clock: FakeClock
    fail_threshold: int = 3
    cooldown: float = 30.0
    success_threshold: int = 2
    state: str = "CLOSED"
    _fails: int = 0
    _successes: int = 0
    _opened_at: float = 0.0
    trips: int = 0

    def _trip(self) -> None:
        self.state = "OPEN"
        self._opened_at = self.clock.now()
        self._fails = self._successes = 0
        self.trips += 1

    def call(self, fn: Callable[[], str]) -> str:
        if self.state == "OPEN":
            if self.clock.now() - self._opened_at >= self.cooldown:
                self.state = "HALF_OPEN"
                self._successes = 0
            else:
                raise CircuitOpenError("circuit OPEN — failing fast")
        try:
            result = fn()
        except Exception:
            if self.state == "HALF_OPEN":
                self._trip()
            else:
                self._fails += 1
                if self._fails >= self.fail_threshold:
                    self._trip()
            raise
        if self.state == "HALF_OPEN":
            self._successes += 1
            if self._successes >= self.success_threshold:
                self.state = "CLOSED"
                self._fails = 0
        else:
            self._fails = 0
        return result


def backoff_delay(attempt: int, base: float, cap: float,
                  jitter: bool, rng: random.Random) -> float:
    """Exponential backoff base*2**attempt (capped). jitter=False -> everyone
    lands on the same instant (thundering herd). jitter=True -> uniform(0, raw)
    spreads clients across the window (AWS 'full jitter')."""
    raw = min(cap, base * (2 ** attempt))
    return rng.uniform(0.0, raw) if jitter else raw


@dataclass
class Bulkhead:
    """A per-dependency concurrency permit pool. acquire() fails fast when full,
    so a hung dependency can consume only ITS permits, not the whole service."""

    limit: int
    in_use: int = 0

    def acquire(self) -> bool:
        if self.in_use >= self.limit:
            return False
        self.in_use += 1
        return True

    def release(self) -> None:
        self.in_use = max(0, self.in_use - 1)


# --- Day 17: the dual-write problem + a transactional OUTBOX (real sqlite3) ---

def make_db() -> sqlite3.Connection:
    """An in-memory sqlite3 DB with a payments table and an outbox table. Real
    SQL transactions make the 'row + event atomically' boundary genuine."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE payments (id TEXT PRIMARY KEY, amount INTEGER)")
    db.execute("CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, "
               "event TEXT, sent INTEGER DEFAULT 0)")
    return db


def dual_write_lossy(db: sqlite3.Connection, bus: List[str],
                     payment_id: str, amount: int, crash_between: bool) -> None:
    """The ANTI-PATTERN: commit the payment row, THEN publish to the bus as a
    SEPARATE step. If the process crashes between them the row is durable but the
    event is lost forever — no transaction spans the DB and the broker."""
    db.execute("INSERT INTO payments VALUES (?, ?)", (payment_id, amount))
    db.commit()                                    # write 1: durable
    if crash_between:
        return                                     # crash: write 2 never happens
    bus.append(f"PaymentMade:{payment_id}")        # write 2: the event


def outbox_write(db: sqlite3.Connection, payment_id: str, amount: int) -> None:
    """The FIX: write the business row AND the outbox row in ONE transaction.
    Either both commit or neither does — the event can never be orphaned."""
    try:
        db.execute("INSERT INTO payments VALUES (?, ?)", (payment_id, amount))
        db.execute("INSERT INTO outbox (event) VALUES (?)",
                   (f"PaymentMade:{payment_id}",))
        db.commit()                                # atomic: row + event together
    except Exception:
        db.rollback()
        raise


def outbox_relay(db: sqlite3.Connection, bus: List[str],
                 crash_before_mark: bool = False) -> int:
    """Publish unsent outbox rows to the bus, then mark them sent. A crash AFTER
    publish but BEFORE marking sent means the row republishes next run -> the
    relay is AT-LEAST-ONCE, so consumers must dedupe. Returns count published."""
    rows = db.execute("SELECT id, event FROM outbox WHERE sent = 0").fetchall()
    published = 0
    for row_id, event in rows:
        bus.append(event)                          # publish
        published += 1
        if crash_before_mark:
            continue                               # crash: NOT marked sent
        db.execute("UPDATE outbox SET sent = 1 WHERE id = ?", (row_id,))
    if not crash_before_mark:
        db.commit()
    return published


# --- Day 17: saga with compensations -----------------------------------------

@dataclass
class SagaStep:
    name: str
    action: Callable[[], None]
    compensation: Callable[[], None]


class Saga:
    """Runs steps forward; on a failure, runs the compensations of the steps that
    DID commit, in reverse order, so the system ends in a consistent state."""

    def __init__(self) -> None:
        self.steps: List[SagaStep] = []
        self.log: List[str] = []

    def add(self, step: SagaStep) -> "Saga":
        self.steps.append(step)
        return self

    def run(self) -> bool:
        done: List[SagaStep] = []
        for step in self.steps:
            try:
                step.action()
                self.log.append(f"do:{step.name}")
                done.append(step)
            except Exception:
                self.log.append(f"fail:{step.name}")
                for prior in reversed(done):
                    prior.compensation()
                    self.log.append(f"compensate:{prior.name}")
                return False
        return True


# --- Day 17b: CDC reader (crash-resume) + idempotent store -------------------

@dataclass(frozen=True)
class ChangeEvent:
    lsn: int
    key: str
    value: str


class IdempotentStore:
    """A derived store that tracks the highest LSN applied per key and drops any
    event at or below it — a redelivered (at-least-once) event is a no-op."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self._applied: dict[str, int] = {}
        self.applied_count = 0
        self.skipped_count = 0

    def apply(self, event: ChangeEvent) -> bool:
        if event.lsn <= self._applied.get(event.key, 0):
            self.skipped_count += 1
            return False
        self.data[event.key] = event.value
        self._applied[event.key] = event.lsn
        self.applied_count += 1
        return True


class CDCReader:
    """Tails an ordered log from a committed offset, delivering each event to a
    store, then commits the offset AFTER delivery. A crash before commit means
    the next poll redelivers from the last committed offset — never loss."""

    def __init__(self, log: List[ChangeEvent], store: IdempotentStore):
        self._log = log
        self._store = store
        self.committed_offset = 0

    def poll_once(self, crash_before_commit: bool = False) -> int:
        batch = [e for e in self._log if e.lsn > self.committed_offset]
        for event in batch:
            self._store.apply(event)
        if not crash_before_commit and batch:
            self.committed_offset = batch[-1].lsn
        return len(batch)


# --- Demos -------------------------------------------------------------------

def demo_quorum_intersection_and_no_split_brain() -> None:
    print("Demo 1: quorums — R+W>N gives read-your-writes; majority W blocks split-brain")
    # Assert the intersection property over several combos, including a violation.
    assert read_sees_write(3, 2, 2) is True         # 4 > 3
    assert read_sees_write(5, 3, 3) is True         # 6 > 5
    assert read_sees_write(3, 1, 1) is False        # 2 <= 3 -> may be stale
    assert read_sees_write(5, 2, 3) is False        # 5 <= 5 -> may be stale

    # R+W>N: a write to {0,1} and a read of {1,2} overlap at 1 -> read sees write.
    reg = QuorumRegister(n=3)                        # use R=2, W=2
    reg.write_to([0, 1, 2], "v1")
    reg.write_to([0, 1], "v2")                       # newer write reaches W=2
    assert reg.read_from([1, 2]) == "v2"            # overlap at replica 1 -> fresh

    # R+W<=N (W=1,R=1): a write to {0} and a read of {2} are disjoint -> STALE.
    stale = QuorumRegister(n=3)
    stale.write_to([0, 1, 2], "v1")
    stale.write_to([0], "v2")                        # W=1
    assert stale.read_from([2]) == "v1"            # disjoint -> stale v1

    # Split-brain: N=5, W=majority=3. A 3-node partition commits; a 2-node can't.
    n, w = 5, 5 // 2 + 1
    assert w == 3
    assert minority_can_commit(n, w, partition_size=3) is True    # majority side
    assert minority_can_commit(n, w, partition_size=2) is False   # minority side
    print(f"  (3,2,2)&(5,3,3) intersect; (3,1,1)&(5,2,3) don't (stale seen); "
          f"N=5 W=3: 3-node commits, 2-node cannot")
    print("[ok] R+W>N => read-your-writes; majority W => at most one side commits")


def demo_circuit_breaker_lifecycle() -> None:
    print("Demo 2: circuit breaker CLOSED -> OPEN -> HALF_OPEN -> CLOSED")
    clock = FakeClock()
    cb = CircuitBreaker(clock=clock, fail_threshold=3, cooldown=30.0,
                        success_threshold=2)

    def boom() -> str:
        raise ConnectionError("down")

    for _ in range(3):                              # 3 consecutive failures
        try:
            cb.call(boom)
        except ConnectionError:
            pass
    assert cb.state == "OPEN" and cb.trips == 1

    called = {"n": 0}

    def ok() -> str:
        called["n"] += 1
        return "ok"

    try:                                            # OPEN: fails fast, no call
        cb.call(ok)
    except CircuitOpenError:
        pass
    assert called["n"] == 0                          # dependency NOT touched

    clock.advance(30.0)                              # cooldown elapsed -> probe
    assert cb.call(ok) == "ok" and cb.state == "HALF_OPEN"
    assert cb.call(ok) == "ok" and cb.state == "CLOSED"   # 2 successes -> closed
    print(f"  states walked: OPEN(trips={cb.trips}) -> fail-fast -> HALF_OPEN -> CLOSED")
    print("[ok] every breaker transition asserted; OPEN never calls the dependency")


def demo_full_jitter_spreads_retries() -> None:
    print("Demo 3: full jitter spreads retries vs a synchronized thundering herd")
    rng = random.Random(1234)
    base, cap, attempt = 1.0, 30.0, 3               # raw backoff = min(30, 8) = 8

    herd = [backoff_delay(attempt, base, cap, jitter=False, rng=rng)
            for _ in range(1000)]
    jittered = [backoff_delay(attempt, base, cap, jitter=True, rng=rng)
                for _ in range(1000)]

    assert len(set(herd)) == 1 and herd[0] == 8.0   # all 1000 retry at t=8 exactly
    assert len(set(jittered)) > 900                  # nearly all distinct
    assert 0.0 <= min(jittered) and max(jittered) <= 8.0
    spread = max(jittered) - min(jittered)
    assert spread > 6.0                              # spread across the window
    print(f"  no jitter: 1000 clients all at t=8.0 (herd); "
          f"full jitter: spread={spread:.2f}s, {len(set(jittered))} distinct times")
    print("[ok] full jitter turns a synchronized spike into a smooth trickle")


def demo_bulkhead_contains_a_hang() -> None:
    print("Demo 4: bulkhead — a hung dependency can't starve a healthy one")
    ledger = Bulkhead(limit=2)                       # slow/hung dependency
    fraud = Bulkhead(limit=2)                        # healthy dependency

    # The ledger hangs: both permits taken and never released.
    assert ledger.acquire() and ledger.acquire()
    assert not ledger.acquire()                      # ledger pool exhausted -> shed
    # The fraud check is in a separate compartment -> still fully serves.
    assert fraud.acquire() and fraud.acquire()
    print("  ledger bulkhead exhausted (2/2), 3rd shed; fraud bulkhead still serves")
    print("[ok] bulkhead isolation: one dependency's hang did not exhaust the pool")


def demo_dual_write_loses_event_outbox_fixes_it() -> None:
    print("Demo 5: dual-write loses an event; transactional outbox (sqlite3) fixes it")
    # --- The bug: crash between the DB commit and the publish ---
    db1 = make_db()
    bus1: List[str] = []
    dual_write_lossy(db1, bus1, "pay-1", 500, crash_between=True)
    row = db1.execute("SELECT amount FROM payments WHERE id='pay-1'").fetchone()
    assert row == (500,)                             # payment IS durable
    assert bus1 == []                                # but the event was LOST
    print(f"  dual-write + crash: payment row durable ({row[0]}), bus empty -> "
          f"event LOST")

    # --- The fix: row + event in ONE sqlite transaction, then a relay ---
    db2 = make_db()
    bus2: List[str] = []
    outbox_write(db2, "pay-2", 700)                  # atomic row + outbox row
    # Relay crashes AFTER publishing but BEFORE marking sent.
    published = outbox_relay(db2, bus2, crash_before_mark=True)
    assert published == 1 and bus2 == ["PaymentMade:pay-2"]
    unsent = db2.execute("SELECT COUNT(*) FROM outbox WHERE sent=0").fetchone()[0]
    assert unsent == 1                               # still unsent -> will republish
    # Relay runs again on restart: republishes (at-least-once), then marks sent.
    published2 = outbox_relay(db2, bus2)
    assert published2 == 1
    assert bus2 == ["PaymentMade:pay-2", "PaymentMade:pay-2"]   # DUPLICATE
    assert db2.execute("SELECT COUNT(*) FROM outbox WHERE sent=0").fetchone()[0] == 0
    print(f"  outbox + crash: event republished (at-least-once) -> {bus2}")
    print("[ok] outbox never loses the event; relay is at-least-once (consumer dedupes)")
    db1.close()
    db2.close()


def demo_saga_compensates_on_failure() -> None:
    print("Demo 6: saga — ship fails, compensate reserve/inventory in reverse")
    state = {"funds": 0, "inventory": 0, "shipped": False}
    saga = (Saga()
            .add(SagaStep("reserve_funds",
                          lambda: state.__setitem__("funds", 999),
                          lambda: state.__setitem__("funds", 0)))
            .add(SagaStep("reserve_inventory",
                          lambda: state.__setitem__("inventory", 1),
                          lambda: state.__setitem__("inventory", 0)))
            .add(SagaStep("ship",
                          lambda: (_ for _ in ()).throw(RuntimeError("carrier down")),
                          lambda: state.__setitem__("shipped", False))))
    committed = saga.run()
    assert committed is False                        # saga did not fully commit
    # Compensations unwound the committed steps in REVERSE order.
    assert state == {"funds": 0, "inventory": 0, "shipped": False}   # clean
    assert saga.log == ["do:reserve_funds", "do:reserve_inventory",
                        "fail:ship",
                        "compensate:reserve_inventory", "compensate:reserve_funds"]
    print(f"  log: {saga.log}")
    print("[ok] saga compensated in reverse -> funds released, inventory freed, clean")


def demo_cdc_crash_resume_exactly_once() -> None:
    print("Demo 7: CDC — crash before offset commit redelivers; idempotent dedupe")
    log: List[ChangeEvent] = []
    store = IdempotentStore()
    reader = CDCReader(log, store)

    log.append(ChangeEvent(1, "acct-a", "100"))
    log.append(ChangeEvent(2, "acct-b", "200"))
    reader.poll_once()                               # commit offset -> 2
    assert reader.committed_offset == 2

    log.append(ChangeEvent(3, "acct-a", "150"))      # a-balance updated
    # Deliver but CRASH before committing the offset.
    delivered = reader.poll_once(crash_before_commit=True)
    assert delivered == 1 and reader.committed_offset == 2   # offset NOT advanced
    applied_before = store.applied_count

    # Restart: re-reads event 3 (at-least-once) and REDELIVERS it.
    redelivered = reader.poll_once()
    assert redelivered == 1                          # same event seen again
    assert store.skipped_count == 1                  # idempotent apply dropped it
    assert store.applied_count == applied_before     # no double-apply
    assert store.data == {"acct-a": "150", "acct-b": "200"}   # correct once
    assert reader.committed_offset == 3
    print(f"  event 3 redelivered after crash; store skipped {store.skipped_count} "
          f"dup -> data {store.data}")
    print("[ok] at-least-once redelivery + idempotent store = exactly-once effect")


def main() -> None:
    print("=== CAPSTONE: a reliable payments pipeline (Phase 4) ===\n")
    demo_quorum_intersection_and_no_split_brain()
    print()
    demo_circuit_breaker_lifecycle()
    print()
    demo_full_jitter_spreads_retries()
    print()
    demo_bulkhead_contains_a_hang()
    print()
    demo_dual_write_loses_event_outbox_fixes_it()
    print()
    demo_saga_compensates_on_failure()
    print()
    demo_cdc_crash_resume_exactly_once()
    print("\nAll capstone demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Quorum intersection is the whole game: R + W > N forces every read quorum to
#   share a replica with every write quorum, so a read sees the latest write
#   (read-your-writes). R + W <= N lets the sets be disjoint -> stale reads. With
#   W = floor(N/2)+1 only a MAJORITY partition can commit, so a split brain can't
#   produce two winners — at most one side makes progress.
# - Fault tolerance is layered: a CIRCUIT BREAKER fails fast when a dependency is
#   hard-down (CLOSED->OPEN->HALF_OPEN->CLOSED), FULL JITTER on exponential
#   backoff turns a synchronized retry spike into a trickle, and a BULKHEAD caps
#   each dependency's concurrency so one hang can't starve the whole pool.
# - The DUAL-WRITE problem is silent data loss: commit the DB row then publish as
#   a separate step and a crash between them loses the event forever (no txn spans
#   DB + broker). The transactional OUTBOX writes the row and the event in ONE
#   local transaction (real sqlite3 here), and a relay ships it AT-LEAST-ONCE.
# - A SAGA replaces the impossible cross-service ACID transaction with local
#   commits plus COMPENSATIONS that unwind committed steps in reverse when a later
#   step fails, leaving the system consistent (funds released, inventory freed).
# - CDC delivery is AT-LEAST-ONCE: a reader that crashes before committing its
#   offset redelivers on restart. An IDEMPOTENT store (drop lsn <= applied) makes
#   the duplicate a no-op -> exactly-once EFFECT. "Exactly-once on the wire" is a
#   myth; at-least-once + idempotent apply is the honest, correct posture.
# - The through-line of the whole phase: you cannot prevent failures, so you make
#   them SAFE — quorums bound staleness, breakers/bulkheads bound blast radius,
#   the outbox bounds loss, sagas bound inconsistency, and idempotency bounds
#   duplicates. Reliability is a stack of bounded failures, not their absence.
# =============================================================================
