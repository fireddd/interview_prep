"""
Machine Coding Exercise — Day 70: Stripe-style Payment API (Idempotency & Webhooks)
Time limit: 90 minutes

Asked at Stripe, Adyen, and Razorpay.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the in-memory core of a card-payment API. A merchant creates a charge
with an Idempotency-Key. Retrying the exact same request must return the SAME
charge and never double-charge. Every state change appends a domain Event, and
each event is delivered to registered webhook endpoints as a SIGNED payload,
with retry + exponential backoff and a dead-letter queue after the attempt cap.
Everything is deterministic: time and failures are injected — no real network,
no wall-clock sleep.

-----------------------------------------------------------------------------
REQUIREMENTS
-----------------------------------------------------------------------------
1. create_charge(amount, card, idempotency_key) -> Charge via a CardGateway.
2. Idempotency: replaying the same key returns the ORIGINAL charge; the card is
   NOT charged twice.
3. Same key + DIFFERENT request body -> raise IdempotencyConflict.
4. Append-only EventLog (charge.succeeded / charge.failed / charge.refunded).
5. WebhookDispatcher (Observer): on each event, enqueue one signed delivery per
   endpoint. Sign the body with HMAC-SHA256 over the payload + endpoint secret.
6. On delivery failure, retry with exponential backoff (delay = base*2**(n-1)),
   cap the attempts, and dead-letter after exhaustion. Use an injected Clock.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only; Python 3 stdlib only (hmac/hashlib); no DB/UI/network.
- No input(). Deterministic: injected Clock; scripted endpoint failures.
- Money in integer minor units (cents). Never float for money.

-----------------------------------------------------------------------------
EXTENSION REQUIREMENT (implement this too)
-----------------------------------------------------------------------------
- refund(charge_id): only a SUCCEEDED charge can be refunded. It appends a
  charge.refunded event that flows through the SAME webhook dispatch path.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
- Working demo (tests pass) | SRP class split (service/idem/eventlog/dispatcher
  /retry policy) | OCP via RetryPolicy + gateway Strategy and Observer dispatch
  | correctness (idempotent replay, body-mismatch conflict, backoff schedule,
  attempt cap, dead-letter) | cleanliness (int cents, enums, HMAC, no dead code).

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1: What is the key of the idempotency store, and what does it map to?
Q2: Why must "same key, different request body" be a conflict rather than
    silently returning the cached result?
Q3: Why sign the webhook payload with HMAC, and why send a stable event id?
Q4: Write the exponential-backoff delay for the 1st, 2nd, 3rd retry with
    base=1s. When does a delivery get dead-lettered?
Q5: Which pattern decouples "an event happened" from "deliver N webhooks",
    and which pattern lets you swap the backoff schedule without touching the
    dispatcher?

Answers:
A1: The client-supplied Idempotency-Key -> the Charge it produced (plus a
    fingerprint of the request body). On replay you return the cached Charge
    and skip charging the card.
A2: The cached result belongs to the FIRST request's parameters; returning it
    for different parameters would silently ignore the caller's new intent and
    hide a client bug. Stripe returns 409; we raise IdempotencyConflict.
A3: HMAC over the raw body with a shared secret lets the receiver verify the
    call really came from us (authenticity/integrity). A stable event id lets
    the receiver dedupe, because delivery is at-least-once (retries).
A4: 1s, 2s, 4s (base*2**(attempt-1)). It is dead-lettered once attempts reach
    the policy's max_attempts without a 2xx.
A5: Observer (EventLog notifies the WebhookDispatcher) decouples the two.
    Strategy (RetryPolicy) makes the backoff schedule swappable.
=============================================================================
"""
from __future__ import annotations

import hashlib
import hmac
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from itertools import count
from typing import Callable, Optional


# ===========================================================================
# YOUR CODE — fill in the stubs. Run this file; tests() must pass.
# ===========================================================================

class Clock:
    def __init__(self, now: int = 0):
        self._now = now

    def now(self) -> int:
        # TODO(you): return current time in seconds.
        raise NotImplementedError

    def advance(self, seconds: int) -> None:
        # TODO(you): move time forward (reject negative).
        raise NotImplementedError


@dataclass(frozen=True)
class Money:
    minor: int
    currency: str = "usd"


class ChargeStatus(Enum):
    SUCCEEDED = auto()
    FAILED = auto()
    REFUNDED = auto()


@dataclass
class Charge:
    charge_id: str
    amount: Money
    card: str
    status: ChargeStatus
    failure_reason: str = ""
    refunded: bool = False


class IdempotencyConflict(Exception):
    pass


class CardGateway(ABC):
    @abstractmethod
    def charge(self, card: str, amount: Money) -> bool:
        ...


class ApproveGateway(CardGateway):
    def charge(self, card: str, amount: Money) -> bool:
        raise NotImplementedError  # TODO(you): approve (True)


class RetryPolicy(ABC):
    @abstractmethod
    def max_attempts(self) -> int:
        ...

    @abstractmethod
    def next_delay(self, attempt: int) -> int:
        ...


class ExponentialBackoff(RetryPolicy):
    def __init__(self, base: int = 1, cap: int = 3600, max_attempts: int = 5):
        self._base = base
        self._cap = cap
        self._max = max_attempts

    def max_attempts(self) -> int:
        raise NotImplementedError  # TODO(you)

    def next_delay(self, attempt: int) -> int:
        # TODO(you): min(cap, base * 2**(attempt-1))
        raise NotImplementedError


class WebhookDispatcher:
    def __init__(self, clock: Clock, retry_policy: RetryPolicy):
        # TODO(you): endpoints list, queue, dead-letters, delivered lists,
        # id counter. Implement register(url, secret, handler), on_event(event)
        # to enqueue one delivery per endpoint, and pump() to attempt due
        # deliveries: sign body, call handler; on success record delivered;
        # on failure retry with backoff or dead-letter at the cap.
        raise NotImplementedError


class PaymentService:
    def __init__(self, gateway: CardGateway, event_log) -> None:
        # TODO(you): gateway, event log, idempotency store, charges dict, ids.
        raise NotImplementedError

    def create_charge(self, amount: Money, card: str,
                      idempotency_key: str) -> Charge:
        # TODO(you): idempotent replay (same body) / conflict (diff body);
        # charge gateway; append charge.succeeded/charge.failed event.
        raise NotImplementedError

    def refund(self, charge_id: str) -> Charge:
        # TODO(you): only SUCCEEDED can refund; append charge.refunded event.
        raise NotImplementedError


# ===========================================================================
# REFERENCE SOLUTION (don't peek until done)
# ===========================================================================

def _install_reference_solution() -> dict:
    """Return a namespace of fully-working reference classes for the tests."""

    class Clock:
        def __init__(self, now=0):
            self._now = now

        def now(self):
            return self._now

        def advance(self, seconds):
            if seconds < 0:
                raise ValueError("no time travel backwards")
            self._now += seconds

    @dataclass(frozen=True)
    class Money:
        minor: int
        currency: str = "usd"

        def __post_init__(self):
            if not isinstance(self.minor, int):
                raise TypeError("integer minor units only")
            if self.minor < 0:
                raise ValueError("money cannot be negative")

    class ChargeStatus(Enum):
        SUCCEEDED = auto()
        FAILED = auto()
        REFUNDED = auto()

    @dataclass
    class Charge:
        charge_id: str
        amount: Money
        card: str
        status: ChargeStatus
        failure_reason: str = ""
        refunded: bool = False

    class IdempotencyConflict(Exception):
        pass

    @dataclass(frozen=True)
    class GatewayResult:
        approved: bool
        reason: str = ""

    class CardGateway(ABC):
        @abstractmethod
        def charge(self, card, amount):
            ...

    class ApproveGateway(CardGateway):
        def charge(self, card, amount):
            return GatewayResult(True)

    class DeclineGateway(CardGateway):
        def charge(self, card, amount):
            return GatewayResult(False, "card_declined")

    class EventType(Enum):
        CHARGE_SUCCEEDED = "charge.succeeded"
        CHARGE_FAILED = "charge.failed"
        CHARGE_REFUNDED = "charge.refunded"

    @dataclass(frozen=True)
    class Event:
        event_id: str
        type: EventType
        payload: dict
        created_at: int

        def to_bytes(self):
            body = {"id": self.event_id, "type": self.type.value,
                    "created": self.created_at, "data": self.payload}
            return json.dumps(body, sort_keys=True,
                              separators=(",", ":")).encode()

    class EventLog:
        def __init__(self, clock):
            self._clock = clock
            self._events = []
            self._observers = []
            self._seq = count(1)

        def subscribe(self, observer):
            self._observers.append(observer)

        def append(self, type, payload):
            evt = Event(f"evt_{next(self._seq):06d}", type, payload,
                        self._clock.now())
            self._events.append(evt)
            for obs in self._observers:
                obs.on_event(evt)
            return evt

        def all(self):
            return list(self._events)

    def sign_payload(secret, body):
        return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    def verify_signature(secret, body, signature):
        return hmac.compare_digest(sign_payload(secret, body), signature)

    class RetryPolicy(ABC):
        @abstractmethod
        def max_attempts(self):
            ...

        @abstractmethod
        def next_delay(self, attempt):
            ...

    class ExponentialBackoff(RetryPolicy):
        def __init__(self, base=1, cap=3600, max_attempts=5):
            self._base = base
            self._cap = cap
            self._max = max_attempts

        def max_attempts(self):
            return self._max

        def next_delay(self, attempt):
            return min(self._cap, self._base * (2 ** (attempt - 1)))

    @dataclass
    class WebhookEndpoint:
        endpoint_id: str
        url: str
        secret: str
        handler: Callable

    @dataclass
    class Delivery:
        delivery_id: str
        endpoint: WebhookEndpoint
        event: Event
        attempts: int = 0
        due_at: int = 0
        delivered: bool = False

    class WebhookDispatcher:
        def __init__(self, clock, retry_policy):
            self._clock = clock
            self._policy = retry_policy
            self._endpoints = []
            self._queue = []
            self._dead = []
            self._done = []
            self._seq = count(1)

        def register(self, url, secret, handler):
            ep = WebhookEndpoint(f"we_{next(self._seq):04d}", url, secret,
                                 handler)
            self._endpoints.append(ep)
            return ep

        def on_event(self, event):
            for ep in self._endpoints:
                self._queue.append(Delivery(
                    f"del_{next(self._seq):06d}", ep, event,
                    due_at=self._clock.now()))

        def pump(self):
            now = self._clock.now()
            ready = [d for d in self._queue
                     if not d.delivered and d.due_at <= now]
            for d in ready:
                self._queue.remove(d)
                self._attempt(d)

        def _attempt(self, d):
            d.attempts += 1
            body = d.event.to_bytes()
            sig = sign_payload(d.endpoint.secret, body)
            if d.endpoint.handler(d.endpoint.url, body, sig):
                d.delivered = True
                self._done.append(d)
                return
            if d.attempts >= self._policy.max_attempts():
                self._dead.append(d)
                return
            d.due_at = self._clock.now() + self._policy.next_delay(d.attempts)
            self._queue.append(d)

        def pending(self):
            return [d for d in self._queue if not d.delivered]

        def delivered(self):
            return list(self._done)

        def dead_letters(self):
            return list(self._dead)

    @dataclass
    class _IdemRecord:
        fingerprint: str
        charge: Charge

    class IdempotencyStore:
        def __init__(self):
            self._records = {}

        @staticmethod
        def fingerprint(amount, card):
            raw = f"{amount.minor}:{amount.currency}:{card}"
            return hashlib.sha256(raw.encode()).hexdigest()

        def lookup(self, key, fp):
            rec = self._records.get(key)
            if rec is None:
                return None
            if rec.fingerprint != fp:
                raise IdempotencyConflict(f"key {key} reused with diff body")
            return rec.charge

        def save(self, key, fp, charge):
            self._records[key] = _IdemRecord(fp, charge)

    class PaymentService:
        def __init__(self, gateway, event_log):
            self._gateway = gateway
            self._events = event_log
            self._idem = IdempotencyStore()
            self._charges = {}
            self._seq = count(1)

        def create_charge(self, amount, card, idempotency_key):
            fp = IdempotencyStore.fingerprint(amount, card)
            cached = self._idem.lookup(idempotency_key, fp)
            if cached is not None:
                return cached
            cid = f"ch_{next(self._seq):06d}"
            res = self._gateway.charge(card, amount)
            if res.approved:
                ch = Charge(cid, amount, card, ChargeStatus.SUCCEEDED)
                self._charges[cid] = ch
                self._idem.save(idempotency_key, fp, ch)
                self._events.append(EventType.CHARGE_SUCCEEDED,
                                    {"charge_id": cid, "amount": amount.minor})
            else:
                ch = Charge(cid, amount, card, ChargeStatus.FAILED,
                            failure_reason=res.reason)
                self._charges[cid] = ch
                self._idem.save(idempotency_key, fp, ch)
                self._events.append(EventType.CHARGE_FAILED,
                                    {"charge_id": cid, "reason": res.reason})
            return ch

        def refund(self, charge_id):
            ch = self._charges[charge_id]
            if ch.status != ChargeStatus.SUCCEEDED:
                raise ValueError("only SUCCEEDED can be refunded")
            ch.status = ChargeStatus.REFUNDED
            ch.refunded = True
            self._events.append(EventType.CHARGE_REFUNDED,
                                {"charge_id": charge_id})
            return ch

        def get_charge(self, charge_id):
            return self._charges[charge_id]

    return {
        "Clock": Clock, "Money": Money, "ChargeStatus": ChargeStatus,
        "IdempotencyConflict": IdempotencyConflict,
        "ApproveGateway": ApproveGateway, "DeclineGateway": DeclineGateway,
        "EventLog": EventLog, "EventType": EventType,
        "ExponentialBackoff": ExponentialBackoff,
        "WebhookDispatcher": WebhookDispatcher,
        "PaymentService": PaymentService,
        "verify_signature": verify_signature,
    }


class _Flaky:
    """Fails its first `fail_times` calls, then succeeds. Verifies signatures."""

    def __init__(self, secret, fail_times, verify):
        self._secret = secret
        self._fail_times = fail_times
        self._verify = verify
        self.calls = 0
        self.verified_all = True

    def __call__(self, url, body, signature):
        self.calls += 1
        if not self._verify(self._secret, body, signature):
            self.verified_all = False
        return self.calls > self._fail_times


# ===========================================================================
# TESTS
# ===========================================================================

def tests() -> None:
    ns = _install_reference_solution()
    Clock = ns["Clock"]
    Money = ns["Money"]
    ChargeStatus = ns["ChargeStatus"]
    IdempotencyConflict = ns["IdempotencyConflict"]
    ApproveGateway = ns["ApproveGateway"]
    EventLog = ns["EventLog"]
    EventType = ns["EventType"]
    ExponentialBackoff = ns["ExponentialBackoff"]
    WebhookDispatcher = ns["WebhookDispatcher"]
    PaymentService = ns["PaymentService"]
    verify_signature = ns["verify_signature"]

    clock = Clock(0)
    log = EventLog(clock)
    policy = ExponentialBackoff(base=1, cap=3600, max_attempts=5)
    disp = WebhookDispatcher(clock, policy)
    log.subscribe(disp)
    svc = PaymentService(ApproveGateway(), log)

    secret = "whsec_1"
    good = _Flaky(secret, fail_times=0, verify=verify_signature)
    disp.register("https://m.example/hook", secret, good)
    flaky = _Flaky("whsec_2", fail_times=2, verify=verify_signature)
    disp.register("https://m.example/flaky", "whsec_2", flaky)

    # create charge + idempotent replay
    amt = Money(2000, "usd")
    ch = svc.create_charge(amt, "tok_visa", "idem-1")
    assert ch.status == ChargeStatus.SUCCEEDED
    assert len(log.all()) == 1
    assert len(disp.pending()) == 2
    ch2 = svc.create_charge(amt, "tok_visa", "idem-1")  # replay
    assert ch2 is ch
    assert len(log.all()) == 1               # no new event
    assert len(disp.pending()) == 2          # no new deliveries

    # same key, different body -> conflict
    conflicted = False
    try:
        svc.create_charge(Money(9999, "usd"), "tok_visa", "idem-1")
    except IdempotencyConflict:
        conflicted = True
    assert conflicted

    # first pump: good ok, flaky fails (attempt 1) and re-queues
    disp.pump()
    assert good.calls == 1
    assert flaky.calls == 1
    assert len(disp.pending()) == 1

    # not due yet at t=0
    disp.pump()
    assert flaky.calls == 1

    # t=1 -> flaky attempt 2 (fails); next delay 2s
    clock.advance(1)
    disp.pump()
    assert flaky.calls == 2
    assert len(disp.pending()) == 1

    # t=3 -> flaky attempt 3 succeeds within cap
    clock.advance(2)
    disp.pump()
    assert flaky.calls == 3
    assert flaky.verified_all
    assert len(disp.pending()) == 0
    assert len(disp.delivered()) == 2
    assert len(disp.dead_letters()) == 0

    # dead-letter: an endpoint that never succeeds, capped at max_attempts
    dead = _Flaky("whsec_dead", fail_times=999, verify=verify_signature)
    disp.register("https://m.example/dead", "whsec_dead", dead)
    svc.create_charge(Money(500, "usd"), "tok_visa", "idem-2")
    for _ in range(6):
        disp.pump()
        clock.advance(16)
    assert dead.calls == policy.max_attempts()
    assert len(disp.dead_letters()) == 1

    # refund extension: emits charge.refunded delivered via same path
    ev_before = len(log.all())
    good_before = good.calls
    r = svc.refund(ch.charge_id)
    assert r.status == ChargeStatus.REFUNDED
    assert len(log.all()) == ev_before + 1
    assert log.all()[-1].type == EventType.CHARGE_REFUNDED
    disp.pump()
    assert good.calls == good_before + 1


if __name__ == "__main__":
    tests()
    print("All tests passed.")
