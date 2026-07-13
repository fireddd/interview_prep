"""
=============================================================================
Day 70 (Distributed LLD): Stripe-style Payment API — Idempotency & Webhooks
=============================================================================

The 90-minute systems-flavored machine-coding round as run by Stripe, Adyen,
and Razorpay. You build the core of a card-payment API in memory: create a
PaymentIntent / Charge, guarantee that retrying the SAME request never
double-charges (the single most probed idea at Stripe), emit an append-only
event log, and deliver signed WEBHOOKS to registered endpoints with retry +
exponential backoff and a dead-letter queue once attempts are exhausted.

Everything is in-memory and deterministic: no real HTTP, no threads, no
wall-clock sleep. Failures and time are INJECTED so the demo asserts exact
behaviour every run.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the backend core of a payments API. A merchant calls create_charge with
an Idempotency-Key. The system charges a card via a gateway, records the
result, appends domain events (charge.succeeded / charge.failed /
charge.refunded), and pushes a signed webhook to every endpoint the merchant
registered. Networks are unreliable, so webhook delivery must retry with
exponential backoff, cap its attempts, and dead-letter anything that never
succeeds. Clients retry aggressively, so the API must be idempotent: the same
key returns the same charge and never charges the card twice.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. create_charge(amount, currency, card, idempotency_key) -> Charge.
2. Idempotency store: replaying the same idempotency_key returns the ORIGINAL
   Charge and never re-charges the card. (THE Stripe interview point.)
3. Same key + DIFFERENT request body -> raise IdempotencyConflict (Stripe's
   "keys can only be used with the same parameters" rule).
4. Append-only event log: every state change emits a domain Event
   (charge.succeeded, charge.failed, charge.refunded) with a monotonic id.
5. Merchants register webhook endpoints (url + signing secret).
6. Webhook delivery signs the payload (HMAC-SHA256 over the body) so the
   receiver can verify authenticity.
7. Delivery retries on failure with EXPONENTIAL BACKOFF, a capped number of
   attempts, and a DEAD-LETTER record once attempts are exhausted.
8. Refund a charge -> emits charge.refunded and delivers its webhook.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only. No DB, no real network, no UI, no external libraries.
- Python 3, standard library only (hmac / hashlib for signatures).
- No input(); the demo is fully scripted and unattended.
- Deterministic: an injectable Clock supplies time; failures are injected via
  a scripted endpoint. No time.sleep() gating any assertion.
- Money in integer minor units (cents) — never float for money.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS TO ASK IN THE ROUND
-----------------------------------------------------------------------------
- Is the idempotency key scoped globally or per merchant/account? (We scope
  per store instance = per account; a key is a unique client intent.)
- How long do idempotency keys live? (Stripe keeps them ~24h; we keep them
  for the process — mention TTL as an extension point.)
- Same key, different body: overwrite, ignore, or conflict? (Conflict — 409.)
- Is webhook delivery synchronous or queued? (Queued: enqueue on event, a
  dispatcher drains the queue; retries are re-enqueued with a due time.)
- What counts as a successful delivery? (Endpoint returns 2xx; we model that
  as a boolean the injected endpoint returns.)
- At-least-once or exactly-once webhooks? (At-least-once; receivers must be
  idempotent — we send a stable event id so they can dedupe.)

-----------------------------------------------------------------------------
OUT OF SCOPE (say this out loud so you don't over-build)
-----------------------------------------------------------------------------
- Real card networks, PCI, tokenization, 3-D Secure.
- Persistence, sharding, real HTTP servers, TLS.
- Multi-threaded concurrency (single process; a lock seam is mentioned only).
- Idempotency-key TTL/expiry and eviction (extension point).

-----------------------------------------------------------------------------
LIVE EXTENSIONS the interviewer commonly adds mid-round
-----------------------------------------------------------------------------
- "Now support refunds, and fire a webhook for them."
    -> refund() posts a charge.refunded event; the SAME Observer dispatch
       path delivers its webhook. No delivery code changes (OCP).
- "Make backoff jittered / switch to a fixed schedule."
    -> Swap the RetryPolicy Strategy; the dispatcher is untouched.
- "Add a dead-letter replay endpoint."
    -> Re-enqueue from the dead-letter list; delivery logic is reused.

-----------------------------------------------------------------------------
EVALUATION RUBRIC (how the interviewer scores you)
-----------------------------------------------------------------------------
- Working demo:            code runs, prints, and asserts pass.
- Class design & SRP:      PaymentService, IdempotencyStore, EventLog,
                           WebhookDispatcher, RetryPolicy each own one job.
- Extensibility & OCP:     new event types, retry policies, and refunds bolt
                           on without editing the dispatcher core.
- Correctness & edge cases: idempotent replay, body-mismatch conflict,
                           backoff schedule, attempt cap, dead-letter.
- Cleanliness:             int cents, enums, HMAC signatures, no dead code.

-----------------------------------------------------------------------------
DESIGN (entities + patterns and WHY)
-----------------------------------------------------------------------------
Entities:
  Money              - value object; integer minor units, no float.
  Charge             - a payment attempt + its status and refund state.
  Event              - one append-only domain fact (type + payload + id).
  EventLog           - monotonic, append-only store of Events (Subject).
  WebhookEndpoint    - a registered (url, secret) delivery target.
  Delivery           - a queued attempt to push an event to an endpoint;
                       tracks attempt count and next-due time.
  RetryPolicy        - Strategy for "should we retry, and when next".
  WebhookDispatcher  - Observer: on each Event, enqueues a Delivery per
                       endpoint; drains the queue honouring due times; signs
                       payloads; retries on failure; dead-letters on exhaust.
  IdempotencyStore   - key -> (request fingerprint, cached Charge).
  CardGateway        - Strategy for charging a card (approve / decline / flaky)
  PaymentService (Facade) - the single public API tying it together.

Patterns and why:
  - Strategy   : RetryPolicy (backoff) and CardGateway (charge outcome) — both
                 swappable without touching core logic (OCP).
  - Observer   : EventLog is the Subject; WebhookDispatcher subscribes and
                 reacts to every appended Event (decoupled dispatch).
  - Value Object : Money — illegal money states unrepresentable.
  - Facade     : PaymentService — one coherent API over all collaborators.
  - Memoization (idempotency) : key -> prior Charge, with a body fingerprint
                 to enforce the same-key-same-body rule.

-----------------------------------------------------------------------------
TIME BUDGET (90 minutes)
-----------------------------------------------------------------------------
  0-10  Clarify: key scope, same-key-diff-body rule, delivery semantics.
 10-20  Sketch entities: Money, Charge, Event, EventLog, endpoints.
 20-40  create_charge + IdempotencyStore (replay + conflict) + gateway.
 40-65  EventLog (Observer) + WebhookDispatcher: enqueue, sign, deliver.
 65-80  RetryPolicy backoff + attempt cap + dead-letter; injected Clock.
 80-88  Live extension: refunds emitting a webhook.
 88-90  Run demo, walk asserts, discuss TTL/jitter/replay extensions.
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


# ---------------------------------------------------------------------------
# Deterministic clock — time is INJECTED so tests never touch wall-clock.
# ---------------------------------------------------------------------------

class Clock:
    """A manual clock measured in whole seconds. Tests advance it by hand."""

    def __init__(self, now: int = 0):
        self._now = now

    def now(self) -> int:
        return self._now

    def advance(self, seconds: int) -> None:
        if seconds < 0:
            raise ValueError("cannot move time backwards")
        self._now += seconds


# ---------------------------------------------------------------------------
# Value object: Money (integer minor units — never float for currency)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Money:
    """Immutable money in integer minor units (e.g. cents)."""
    minor: int
    currency: str = "usd"

    def __post_init__(self) -> None:
        if not isinstance(self.minor, int):
            raise TypeError("Money must be an integer number of minor units")
        if self.minor < 0:
            raise ValueError("Money cannot be negative")

    def __str__(self) -> str:
        return f"{self.currency.upper()} {self.minor / 100:.2f}"


# ---------------------------------------------------------------------------
# Charge + status
# ---------------------------------------------------------------------------

class ChargeStatus(Enum):
    SUCCEEDED = auto()
    FAILED = auto()
    REFUNDED = auto()


@dataclass
class Charge:
    charge_id: str
    amount: Money
    card: str            # a fake token like "tok_visa" — never a real PAN
    status: ChargeStatus
    failure_reason: str = ""
    refunded: bool = False

    def masked_card(self) -> str:
        return self.card  # already a token; shown to prove we never store PANs


# ---------------------------------------------------------------------------
# Strategy: card gateway (charge outcome) — swap approve/decline/flaky.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GatewayResult:
    approved: bool
    reason: str = ""


class CardGateway(ABC):
    """Strategy seam for charging a card at an external processor."""

    @abstractmethod
    def charge(self, card: str, amount: Money) -> GatewayResult:
        ...


class ApproveGateway(CardGateway):
    def charge(self, card: str, amount: Money) -> GatewayResult:
        return GatewayResult(True)


class DeclineGateway(CardGateway):
    def charge(self, card: str, amount: Money) -> GatewayResult:
        return GatewayResult(False, reason="card_declined")


# ---------------------------------------------------------------------------
# Append-only event log (Observer Subject)
# ---------------------------------------------------------------------------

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

    def to_bytes(self) -> bytes:
        """Canonical JSON body a webhook signs over and a receiver verifies."""
        body = {
            "id": self.event_id,
            "type": self.type.value,
            "created": self.created_at,
            "data": self.payload,
        }
        return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


class Observer(ABC):
    @abstractmethod
    def on_event(self, event: Event) -> None:
        ...


class EventLog:
    """Append-only, monotonic event store. Notifies observers on append."""

    def __init__(self, clock: Clock):
        self._clock = clock
        self._events: list[Event] = []
        self._observers: list[Observer] = []
        self._seq = count(1)

    def subscribe(self, observer: Observer) -> None:
        self._observers.append(observer)

    def append(self, type: EventType, payload: dict) -> Event:
        event = Event(
            event_id=f"evt_{next(self._seq):06d}",
            type=type,
            payload=payload,
            created_at=self._clock.now(),
        )
        self._events.append(event)
        for obs in self._observers:
            obs.on_event(event)
        return event

    def all(self) -> list[Event]:
        return list(self._events)


# ---------------------------------------------------------------------------
# Webhook signing (HMAC over the payload with a per-endpoint secret)
# ---------------------------------------------------------------------------

def sign_payload(secret: str, body: bytes) -> str:
    """Stripe-style signature: hex HMAC-SHA256 of the raw body."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, signature: str) -> bool:
    expected = sign_payload(secret, body)
    return hmac.compare_digest(expected, signature)  # constant-time compare


# ---------------------------------------------------------------------------
# Strategy: retry / backoff policy for webhook delivery
# ---------------------------------------------------------------------------

class RetryPolicy(ABC):
    """Strategy for whether/when to retry a failed delivery."""

    @abstractmethod
    def max_attempts(self) -> int:
        ...

    @abstractmethod
    def next_delay(self, attempt: int) -> int:
        """Seconds to wait before `attempt` (1-based)."""
        ...


class ExponentialBackoff(RetryPolicy):
    """delay = base * 2**(attempt-1), capped; classic exponential backoff."""

    def __init__(self, base: int = 1, cap: int = 3600, max_attempts: int = 5):
        self._base = base
        self._cap = cap
        self._max = max_attempts

    def max_attempts(self) -> int:
        return self._max

    def next_delay(self, attempt: int) -> int:
        return min(self._cap, self._base * (2 ** (attempt - 1)))


# ---------------------------------------------------------------------------
# A registered webhook endpoint. The "network" is an injected callable that
# returns True on 2xx, False otherwise — deterministic, scriptable failures.
# ---------------------------------------------------------------------------

# handler(url, body, signature) -> bool  (True == delivered, i.e. 2xx)
DeliveryFn = Callable[[str, bytes, str], bool]


@dataclass
class WebhookEndpoint:
    endpoint_id: str
    url: str
    secret: str
    handler: DeliveryFn


@dataclass
class Delivery:
    """A queued attempt to push one event to one endpoint."""
    delivery_id: str
    endpoint: WebhookEndpoint
    event: Event
    attempts: int = 0
    due_at: int = 0
    delivered: bool = False


# ---------------------------------------------------------------------------
# WebhookDispatcher — the Observer. Enqueues a Delivery per endpoint on each
# event; drains due deliveries; signs, delivers, retries with backoff; and
# dead-letters after the attempt cap.
# ---------------------------------------------------------------------------

class WebhookDispatcher(Observer):
    def __init__(self, clock: Clock, retry_policy: RetryPolicy):
        self._clock = clock
        self._policy = retry_policy
        self._endpoints: list[WebhookEndpoint] = []
        self._queue: list[Delivery] = []
        self._dead_letters: list[Delivery] = []
        self._delivered: list[Delivery] = []
        self._seq = count(1)

    def register(self, url: str, secret: str, handler: DeliveryFn) -> WebhookEndpoint:
        ep = WebhookEndpoint(f"we_{next(self._seq):04d}", url, secret, handler)
        self._endpoints.append(ep)
        return ep

    # Observer hook: fan an event out to every registered endpoint.
    def on_event(self, event: Event) -> None:
        for ep in self._endpoints:
            self._queue.append(Delivery(
                delivery_id=f"del_{next(self._seq):06d}",
                endpoint=ep,
                event=event,
                due_at=self._clock.now(),  # first attempt is immediately due
            ))

    def pump(self) -> None:
        """Attempt every delivery whose due time has arrived (one pass)."""
        now = self._clock.now()
        # Snapshot: retries appended below become due in the future, not now.
        ready = [d for d in self._queue if not d.delivered and d.due_at <= now]
        for d in ready:
            self._queue.remove(d)
            self._attempt(d)

    def _attempt(self, d: Delivery) -> None:
        d.attempts += 1
        body = d.event.to_bytes()
        signature = sign_payload(d.endpoint.secret, body)
        ok = d.endpoint.handler(d.endpoint.url, body, signature)
        if ok:
            d.delivered = True
            self._delivered.append(d)
            return
        if d.attempts >= self._policy.max_attempts():
            self._dead_letters.append(d)  # exhausted -> dead-letter
            return
        # Schedule the next attempt with exponential backoff.
        d.due_at = self._clock.now() + self._policy.next_delay(d.attempts)
        self._queue.append(d)

    # -- introspection for the demo/tests ----------------------------------
    def pending(self) -> list[Delivery]:
        return [d for d in self._queue if not d.delivered]

    def delivered(self) -> list[Delivery]:
        return list(self._delivered)

    def dead_letters(self) -> list[Delivery]:
        return list(self._dead_letters)


# ---------------------------------------------------------------------------
# Idempotency store: key -> (body fingerprint, cached Charge).
# ---------------------------------------------------------------------------

class IdempotencyConflict(Exception):
    """Same key reused with a different request body (Stripe returns 409)."""


@dataclass
class _IdemRecord:
    fingerprint: str
    charge: Charge


class IdempotencyStore:
    def __init__(self) -> None:
        self._records: dict[str, _IdemRecord] = {}

    @staticmethod
    def fingerprint(amount: Money, card: str) -> str:
        raw = f"{amount.minor}:{amount.currency}:{card}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def lookup(self, key: str, fingerprint: str) -> Optional[Charge]:
        rec = self._records.get(key)
        if rec is None:
            return None
        if rec.fingerprint != fingerprint:
            raise IdempotencyConflict(
                f"Idempotency-Key {key!r} reused with different parameters"
            )
        return rec.charge

    def save(self, key: str, fingerprint: str, charge: Charge) -> None:
        self._records[key] = _IdemRecord(fingerprint, charge)


# ---------------------------------------------------------------------------
# Facade: PaymentService — the single public API.
# ---------------------------------------------------------------------------

class PaymentService:
    def __init__(self, gateway: CardGateway, event_log: EventLog):
        self._gateway = gateway
        self._events = event_log
        self._idem = IdempotencyStore()
        self._charges: dict[str, Charge] = {}
        self._seq = count(1)

    def create_charge(self, amount: Money, card: str,
                      idempotency_key: str) -> Charge:
        """
        THE RACE THIS VERSION DOES *NOT* CLOSE (and how a real one would).

        Single-threaded, `lookup` → charge → `save` is correct: nothing runs
        between the miss and the save. But this is a CHECK-THEN-ACT, and under
        real concurrency that gap is a double-charge bug. Two requests carrying
        the SAME idempotency_key arrive at once:

            req A: lookup(key) -> miss ─┐
            req B: lookup(key) -> miss ─┤ both miss (neither has saved yet)
            req A: gateway.charge() ✗───┤ card charged
            req B: gateway.charge() ✗───┘ card charged AGAIN  ← the bug
            req A: save(key, chargeA)
            req B: save(key, chargeB)   ← last writer wins; A's charge orphaned

        The idempotency store didn't fail us — the check and the act weren't
        ATOMIC. Two ways real systems make them atomic (both = "the lock seam"
        the header waves at):
          - RESERVE-THEN-CHARGE: INSERT the key in a `pending` state BEFORE
            calling the gateway. A DB UNIQUE constraint on the key makes B's
            insert FAIL, so only A proceeds to charge; B waits/polls for A's
            result. The unique index IS the lock.
          - A distributed lock on the key (Redis SETNX / row lock) held across
            the whole charge, so B blocks until A has saved.
        Either way the charge call must sit INSIDE the critical section — the
        moment it's outside, the window above reopens. We keep the naive form
        here because concurrency is out of scope (see header); this note is the
        answer when the interviewer asks "what happens under retries in
        parallel?" — the single most common follow-up.
        """
        fp = IdempotencyStore.fingerprint(amount, card)
        # Idempotent replay (raises IdempotencyConflict on body mismatch).
        # NB: the window between this lookup miss and the save() below is exactly
        # the check-then-act gap the docstring warns about.
        cached = self._idem.lookup(idempotency_key, fp)
        if cached is not None:
            return cached

        charge_id = f"ch_{next(self._seq):06d}"
        result = self._gateway.charge(card, amount)
        if result.approved:
            charge = Charge(charge_id, amount, card, ChargeStatus.SUCCEEDED)
            self._charges[charge_id] = charge
            self._idem.save(idempotency_key, fp, charge)
            self._events.append(EventType.CHARGE_SUCCEEDED, {
                "charge_id": charge_id,
                "amount": amount.minor,
                "currency": amount.currency,
            })
        else:
            charge = Charge(charge_id, amount, card, ChargeStatus.FAILED,
                            failure_reason=result.reason)
            self._charges[charge_id] = charge
            self._idem.save(idempotency_key, fp, charge)
            self._events.append(EventType.CHARGE_FAILED, {
                "charge_id": charge_id,
                "reason": result.reason,
            })
        return charge

    # -- live extension: refund emits a webhook via the SAME dispatch path --
    def refund(self, charge_id: str) -> Charge:
        charge = self._charges[charge_id]
        if charge.status != ChargeStatus.SUCCEEDED:
            raise ValueError(
                f"Only SUCCEEDED charges can be refunded (got {charge.status.name})"
            )
        charge.status = ChargeStatus.REFUNDED
        charge.refunded = True
        self._events.append(EventType.CHARGE_REFUNDED, {
            "charge_id": charge_id,
            "amount": charge.amount.minor,
        })
        return charge

    def get_charge(self, charge_id: str) -> Charge:
        return self._charges[charge_id]


# ---------------------------------------------------------------------------
# A scripted endpoint handler: fails its first N attempts, then succeeds.
# Deterministic stand-in for a flaky receiver — no real network, no sleep.
# ---------------------------------------------------------------------------

class FlakyReceiver:
    """Returns False (failure) for the first `fail_times` calls, then True.

    Also verifies the HMAC signature to prove signing works end to end.
    """

    def __init__(self, secret: str, fail_times: int):
        self._secret = secret
        self._fail_times = fail_times
        self.calls = 0
        self.verified_all = True

    def __call__(self, url: str, body: bytes, signature: str) -> bool:
        self.calls += 1
        if not verify_signature(self._secret, body, signature):
            self.verified_all = False
        if self.calls <= self._fail_times:
            return False
        return True


# ---------------------------------------------------------------------------
# Driver: happy path + edge cases + live extension, all asserted.
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 70)
    print("Stripe-style Payment API — Idempotency & Webhooks (machine coding)")
    print("=" * 70)

    clock = Clock(now=0)
    event_log = EventLog(clock)
    policy = ExponentialBackoff(base=1, cap=3600, max_attempts=5)
    dispatcher = WebhookDispatcher(clock, policy)
    event_log.subscribe(dispatcher)  # Observer wiring
    svc = PaymentService(ApproveGateway(), event_log)

    # --- register a reliable + a flaky webhook endpoint ---
    good_secret = "whsec_good"
    good_calls = {"n": 0}

    def good_handler(url: str, body: bytes, signature: str) -> bool:
        good_calls["n"] += 1
        assert verify_signature(good_secret, body, signature)  # signed correctly
        return True

    dispatcher.register("https://merchant.example/hooks", good_secret,
                        good_handler)
    flaky_secret = "whsec_flaky"
    flaky = FlakyReceiver(flaky_secret, fail_times=2)  # fails twice, then ok
    dispatcher.register("https://merchant.example/flaky", flaky_secret, flaky)

    # --- create a charge (happy path) ---
    amount = Money(2000, "usd")  # $20.00
    ch = svc.create_charge(amount, "tok_visa", idempotency_key="idem-1")
    print(f"\nCharge {ch.charge_id}: {ch.status.name} for {ch.amount}")
    assert ch.status == ChargeStatus.SUCCEEDED
    # One event appended -> one delivery queued per endpoint (2 endpoints).
    assert len(event_log.all()) == 1
    assert len(dispatcher.pending()) == 2

    # --- IDEMPOTENCY: replay the same key + same body returns SAME charge ---
    ch_again = svc.create_charge(amount, "tok_visa", idempotency_key="idem-1")
    print(f"Replay idem-1 -> same charge {ch_again.charge_id} "
          f"(no second charge)")
    assert ch_again is ch                       # exact same object
    assert len(event_log.all()) == 1            # no new event emitted
    assert len(dispatcher.pending()) == 2       # no new deliveries queued

    # --- EDGE: same key, DIFFERENT body -> conflict (Stripe 409 rule) ---
    conflict = None
    try:
        svc.create_charge(Money(9999, "usd"), "tok_visa",
                          idempotency_key="idem-1")
    except IdempotencyConflict as e:
        conflict = e
    print(f"Same key, different body -> IdempotencyConflict: {bool(conflict)}")
    assert conflict is not None

    # --- WEBHOOK DELIVERY with retry + exponential backoff ---
    # First pump at t=0: good endpoint succeeds; flaky fails (attempt 1).
    dispatcher.pump()
    print(f"\nt={clock.now()}: good delivered, "
          f"pending={len(dispatcher.pending())}")
    assert good_calls["n"] == 1
    assert flaky.calls == 1
    assert len(dispatcher.pending()) == 1       # flaky re-queued for retry

    # Backoff after attempt 1 = base*2**0 = 1s. Nothing due yet at t=0.
    dispatcher.pump()
    assert flaky.calls == 1                      # not due — no extra attempt

    # Advance to t=1: flaky attempt 2 (still fails). Next delay = 2s.
    clock.advance(1)
    dispatcher.pump()
    print(f"t={clock.now()}: flaky attempt 2 (fails), "
          f"pending={len(dispatcher.pending())}")
    assert flaky.calls == 2
    assert len(dispatcher.pending()) == 1

    # Advance to t=3 (1 + 2): flaky attempt 3 SUCCEEDS within the cap.
    clock.advance(2)
    dispatcher.pump()
    print(f"t={clock.now()}: flaky attempt 3 SUCCEEDS, "
          f"pending={len(dispatcher.pending())}")
    assert flaky.calls == 3
    assert flaky.verified_all                    # every attempt was signed
    assert len(dispatcher.pending()) == 0
    assert len(dispatcher.dead_letters()) == 0
    assert len(dispatcher.delivered()) == 2      # both endpoints eventually ok

    # --- EDGE: an endpoint that NEVER succeeds gets dead-lettered ---
    print("\n--- Dead-letter: an endpoint that always fails ---")
    dead_secret = "whsec_dead"
    dead = FlakyReceiver(dead_secret, fail_times=999)  # never succeeds
    dispatcher.register("https://merchant.example/dead", dead_secret, dead)
    svc.create_charge(Money(500, "usd"), "tok_visa", idempotency_key="idem-2")
    # Drain far enough to exhaust all 5 attempts: delays 1,2,4,8 between them.
    for _ in range(6):
        dispatcher.pump()
        clock.advance(16)  # jump past any pending backoff each round
    print(f"dead endpoint attempts={dead.calls}, "
          f"dead_letters={len(dispatcher.dead_letters())}")
    assert dead.calls == policy.max_attempts()   # capped at 5 attempts
    assert len(dispatcher.dead_letters()) == 1   # dead-lettered after exhaust

    # --- LIVE EXTENSION: refund emits charge.refunded + delivers a webhook ---
    print("\n--- Live extension: refund fires a webhook ---")
    events_before = len(event_log.all())
    good_before = good_calls["n"]
    refunded = svc.refund(ch.charge_id)
    assert refunded.status == ChargeStatus.REFUNDED
    assert len(event_log.all()) == events_before + 1   # charge.refunded logged
    assert event_log.all()[-1].type == EventType.CHARGE_REFUNDED
    dispatcher.pump()
    assert good_calls["n"] == good_before + 1          # refund webhook delivered
    print(f"Refund {refunded.charge_id}: charge.refunded delivered to good "
          f"endpoint (total good deliveries={good_calls['n']})")

    print("\nAll assertions passed. Idempotent, signed, retried, dead-lettered.")


if __name__ == "__main__":
    main()


"""
=============================================================================
KEY TAKEAWAYS
=============================================================================
1. Idempotency = Idempotency-Key -> the Charge it produced. Replays return the
   SAME charge and never re-charge the card. This is THE Stripe probe.
2. Same key + different body must CONFLICT (409). Store a fingerprint of the
   request alongside the cached result and compare on replay.
3. Webhooks are at-least-once: sign the body (HMAC-SHA256 + a stable event id)
   so receivers can verify authenticity and dedupe. Never trust an unsigned
   payload.
4. Unreliable delivery => retry with EXPONENTIAL BACKOFF, a capped attempt
   count, and a DEAD-LETTER queue once exhausted. Inject a Clock so backoff is
   asserted deterministically — no wall-clock sleep.
5. Observer (EventLog -> WebhookDispatcher) + Strategy (RetryPolicy,
   CardGateway) keep the core closed for modification: refunds, new event
   types, and jittered backoff all bolt on without editing the dispatcher.
=============================================================================
"""

# =============================================================================
# FURTHER READING
# =============================================================================
# - Stripe docs: Idempotent requests — the idempotency-key contract that
#   makes retried charges safe —
#   https://docs.stripe.com/api/idempotent_requests
# - Stripe docs: Webhooks — delivering, verifying and retrying event
#   notifications —
#   https://docs.stripe.com/webhooks
# =============================================================================
