"""
Payment System — orchestrating card payments across several gateways.

Central abstraction: `Payment`, an aggregate that walks an explicit state machine
(initiated -> authorised -> captured -> refunded) and is the only object allowed to mutate its
own status. Vendors sit behind an Adapter so the orchestrator never learns a wire format,
retries are a Strategy, webhooks are Observer, and idempotency keys make a replayed POST safe.
Money is integer minor units everywhere: floats do not represent 0.10 and money must be exact.
"""

from __future__ import annotations

import itertools
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

# Errors — one class per thing a caller might reasonably want to catch
# -----------------------------------------------------------------------------


class PaymentError(Exception):
    """Base for every failure raised by this module."""


class CurrencyMismatchError(PaymentError):
    """Arithmetic across two different currencies."""


class InvalidTransitionError(PaymentError):
    """A status change the payment state machine forbids."""


class GatewayDeclinedError(PaymentError):
    """The issuer said no. Terminal: retrying the same instrument will not help."""


class GatewayUnavailableError(PaymentError):
    """The gateway could not answer. Retryable."""


class IdempotencyConflictError(PaymentError):
    """Same idempotency key, different request body."""


class RefundExceedsCaptureError(PaymentError):
    """Refund total would exceed what was captured."""


class UnknownPaymentError(PaymentError):
    """No payment with that id."""


# Money — integer minor units, never float
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Money:
    """An exact amount. `minor` is cents/paise/etc; 4999 USD-minor is $49.99."""

    minor: int
    currency: str = "USD"

    def __post_init__(self) -> None:
        if isinstance(self.minor, bool) or not isinstance(self.minor, int):
            raise TypeError("Money.minor must be an int in minor units, never a float")

    def _same(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(f"{self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor + other.minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor - other.minor, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._same(other)
        return self.minor < other.minor

    @property
    def is_positive(self) -> bool:
        return self.minor > 0

    def __str__(self) -> str:
        sign = "-" if self.minor < 0 else ""
        whole, frac = divmod(abs(self.minor), 100)
        return f"{sign}{whole}.{frac:02d} {self.currency}"


# The state machine
# -----------------------------------------------------------------------------


class PaymentStatus(Enum):
    INITIATED = "initiated"
    AUTHORISED = "authorised"
    CAPTURED = "captured"
    PARTIALLY_REFUNDED = "partially_refunded"
    REFUNDED = "refunded"
    VOIDED = "voided"
    FAILED = "failed"


#: The whole legality rule in one table. Adding a state is a table edit, not an if-else hunt.
_LEGAL_TRANSITIONS: dict[PaymentStatus, frozenset[PaymentStatus]] = {
    PaymentStatus.INITIATED: frozenset({PaymentStatus.AUTHORISED, PaymentStatus.FAILED}),
    PaymentStatus.AUTHORISED: frozenset(
        {PaymentStatus.CAPTURED, PaymentStatus.VOIDED, PaymentStatus.FAILED}
    ),
    PaymentStatus.CAPTURED: frozenset(
        {PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED}
    ),
    PaymentStatus.PARTIALLY_REFUNDED: frozenset(
        {PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED}
    ),
    PaymentStatus.REFUNDED: frozenset(),
    PaymentStatus.VOIDED: frozenset(),
    PaymentStatus.FAILED: frozenset(),
}


@dataclass
class Payment:
    """The unit of work. Holds money totals and enforces its own legal transitions."""

    id: str
    amount: Money
    method_token: str
    idempotency_key: str
    gateway_name: str = ""
    gateway_ref: str | None = None
    status: PaymentStatus = PaymentStatus.INITIATED
    failure_reason: str | None = None
    captured: Money = field(init=False)
    refunded: Money = field(init=False)
    history: list[tuple[PaymentStatus, PaymentStatus, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.amount.is_positive:
            raise PaymentError("payment amount must be positive")
        self.captured = Money(0, self.amount.currency)
        self.refunded = Money(0, self.amount.currency)

    def transition_to(self, new: PaymentStatus, note: str = "") -> None:
        if new not in _LEGAL_TRANSITIONS[self.status]:
            raise InvalidTransitionError(
                f"{self.id}: {self.status.value} -> {new.value} is not allowed"
            )
        self.history.append((self.status, new, note))
        self.status = new

    @property
    def refundable(self) -> Money:
        return self.captured - self.refunded

    def apply_capture(self, amount: Money) -> None:
        if self.captured + amount > self.amount:
            raise PaymentError(f"{self.id}: capture would exceed authorised {self.amount}")
        self.captured = self.captured + amount
        self.transition_to(PaymentStatus.CAPTURED, f"captured {amount}")

    def apply_refund(self, amount: Money) -> None:
        if not amount.is_positive:
            raise PaymentError("refund amount must be positive")
        if self.refundable < amount:
            raise RefundExceedsCaptureError(
                f"{self.id}: refundable is {self.refundable}, asked for {amount}"
            )
        self.refunded = self.refunded + amount
        full = not self.refundable.is_positive
        self.transition_to(
            PaymentStatus.REFUNDED if full else PaymentStatus.PARTIALLY_REFUNDED,
            f"refunded {amount}",
        )


# Gateway adapters — two vendors with genuinely different wire shapes
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GatewayResult:
    """Normalised vendor answer. The orchestrator only ever sees this."""

    ok: bool
    reference: str = ""
    code: str = "ok"
    retryable: bool = False


class PaymentGateway(ABC):
    """Extensibility seam: a new PSP is a new subclass, nothing else changes."""

    name: str

    @abstractmethod
    def authorise(self, payment: Payment) -> GatewayResult: ...

    @abstractmethod
    def capture(self, reference: str, amount: Money) -> GatewayResult: ...

    @abstractmethod
    def refund(self, reference: str, amount: Money) -> GatewayResult: ...


class _AcmeSdk:
    """Pretend vendor SDK #1: dict responses, string statuses, amounts in cents."""

    def __init__(self, script: list[str] | None = None) -> None:
        self.script = deque(script or [])
        self.calls = 0
        self._ids = itertools.count(1)

    def charge(self, token: str, cents: int, currency: str) -> dict[str, str]:
        self.calls += 1
        status = self.script.popleft() if self.script else "approved"
        return {"status": status, "id": f"acme_{next(self._ids)}", "token": token}


class AcmeGateway(PaymentGateway):
    """Adapter over `_AcmeSdk`. Translates dict/status-string into GatewayResult."""

    name = "acme"

    def __init__(self, sdk: _AcmeSdk) -> None:
        self._sdk = sdk

    def _translate(self, raw: dict[str, str]) -> GatewayResult:
        status = raw["status"]
        if status == "approved":
            return GatewayResult(True, raw["id"])
        if status == "try_again":
            return GatewayResult(False, code="acme_timeout", retryable=True)
        return GatewayResult(False, code=f"acme_{status}")

    def authorise(self, payment: Payment) -> GatewayResult:
        return self._translate(
            self._sdk.charge(payment.method_token, payment.amount.minor, payment.amount.currency)
        )

    def capture(self, reference: str, amount: Money) -> GatewayResult:
        return GatewayResult(True, reference)

    def refund(self, reference: str, amount: Money) -> GatewayResult:
        return GatewayResult(True, reference + "_r")


class _BankSdk:
    """Pretend vendor SDK #2: numeric ISO-ish codes in a tuple. 0 ok, 51 declined, 91 down."""

    def __init__(self, script: list[int] | None = None) -> None:
        self.script = deque(script or [])
        self.calls = 0
        self._ids = itertools.count(1)

    def send(self, op: str, handle: str, minor: int) -> tuple[int, str]:
        self.calls += 1
        code = self.script.popleft() if self.script else 0
        return code, f"bank_{op}_{next(self._ids)}"


class LegacyBankGateway(PaymentGateway):
    """Adapter over `_BankSdk`. Same interface, completely different vendor vocabulary."""

    name = "legacy_bank"
    _RETRYABLE = {91, 96}

    def __init__(self, sdk: _BankSdk) -> None:
        self._sdk = sdk

    def _translate(self, code: int, handle: str) -> GatewayResult:
        if code == 0:
            return GatewayResult(True, handle)
        return GatewayResult(False, code=f"bank_{code}", retryable=code in self._RETRYABLE)

    def authorise(self, payment: Payment) -> GatewayResult:
        return self._translate(*self._sdk.send("auth", payment.method_token, payment.amount.minor))

    def capture(self, reference: str, amount: Money) -> GatewayResult:
        return self._translate(*self._sdk.send("cap", reference, amount.minor))

    def refund(self, reference: str, amount: Money) -> GatewayResult:
        return self._translate(*self._sdk.send("ref", reference, amount.minor))


class GatewayRouter:
    """Picks a gateway from the instrument token. Registering a PSP is the whole change."""

    def __init__(self, default: PaymentGateway) -> None:
        self._default = default
        self._by_prefix: dict[str, PaymentGateway] = {}

    def register(self, token_prefix: str, gateway: PaymentGateway) -> None:
        self._by_prefix[token_prefix] = gateway

    def route(self, payment: Payment) -> PaymentGateway:
        for prefix, gateway in self._by_prefix.items():
            if payment.method_token.startswith(prefix):
                return gateway
        return self._default


# Retry policy — Strategy, with an injectable sleep so tests do not actually wait
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay: float = 0.01
    sleep: Callable[[float], None] = time.sleep

    def run(self, op: Callable[[], GatewayResult]) -> GatewayResult:
        result = op()
        for attempt in range(1, self.max_attempts):
            if result.ok or not result.retryable:
                return result
            self.sleep(self.base_delay * (2 ** (attempt - 1)))
            result = op()
        return result


# Webhooks — Observer, with isolation and a dead-letter queue
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PaymentEvent:
    type: str
    payment_id: str
    status: PaymentStatus
    amount: Money
    at: float


class WebhookSubscriber(ABC):
    @abstractmethod
    def deliver(self, event: PaymentEvent) -> None: ...


class RecordingSubscriber(WebhookSubscriber):
    """In-process consumer, e.g. the merchant's own ledger projection."""

    def __init__(self) -> None:
        self.seen: list[PaymentEvent] = []

    def deliver(self, event: PaymentEvent) -> None:
        self.seen.append(event)


class FlakyMerchantEndpoint(WebhookSubscriber):
    """Remote endpoint that fails its first `fail_first` deliveries."""

    def __init__(self, fail_first: int = 1) -> None:
        self.remaining_failures = fail_first
        self.accepted: list[PaymentEvent] = []

    def deliver(self, event: PaymentEvent) -> None:
        if self.remaining_failures > 0:
            self.remaining_failures -= 1
            raise ConnectionError("merchant endpoint 503")
        self.accepted.append(event)


class WebhookDispatcher:
    """Fan-out that never lets one bad subscriber break another or the payment itself."""

    def __init__(self, attempts: int = 2) -> None:
        self._subscribers: list[WebhookSubscriber] = []
        self._attempts = attempts
        self.dead_letters: list[tuple[PaymentEvent, str]] = []
        # Subscribers can be registered from any thread while events are being published.
        self._lock = threading.Lock()

    def subscribe(self, subscriber: WebhookSubscriber) -> None:
        with self._lock:
            self._subscribers.append(subscriber)

    def publish(self, event: PaymentEvent) -> None:
        with self._lock:
            targets = list(self._subscribers)
        for target in targets:
            for attempt in range(self._attempts):
                try:
                    target.deliver(event)
                    break
                except Exception as exc:  # noqa: BLE001 - subscriber isolation is the point
                    if attempt == self._attempts - 1:
                        self.dead_letters.append((event, f"{type(exc).__name__}: {exc}"))


# Idempotency
# -----------------------------------------------------------------------------


class IdempotencyStore:
    """Atomic claim: first writer for a key wins, later writers get the same payment id."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[str, str]] = {}

    def claim(self, key: str, fingerprint: str, make_id: Callable[[], str]) -> tuple[str, bool]:
        """Returns (payment_id, created). Raises if the key is reused with a different body.

        The id factory is called only on a genuine first claim, so replays do not burn ids.
        """
        with self._lock:
            existing = self._entries.get(key)
            if existing is None:
                payment_id = make_id()
                self._entries[key] = (fingerprint, payment_id)
                return payment_id, True
            stored_fingerprint, stored_id = existing
            if stored_fingerprint != fingerprint:
                raise IdempotencyConflictError(f"key {key!r} was used for a different request")
            return stored_id, False


# The orchestrator
# -----------------------------------------------------------------------------


class PaymentService:
    """Coordinates state machine, gateway, retries and webhooks. Owns no vendor knowledge."""

    def __init__(
        self,
        router: GatewayRouter,
        dispatcher: WebhookDispatcher,
        retry: RetryPolicy | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._router = router
        self._dispatcher = dispatcher
        self._retry = retry or RetryPolicy()
        self._clock = clock
        self._idempotency = IdempotencyStore()
        self._payments: dict[str, Payment] = {}
        self._ids = itertools.count(1)
        # One lock guards the payment registry and every status mutation. Gateway I/O happens
        # outside it, so a slow PSP cannot stall unrelated refunds.
        self._lock = threading.RLock()

    # -- reads ------------------------------------------------------------
    def get(self, payment_id: str) -> Payment:
        with self._lock:
            try:
                return self._payments[payment_id]
            except KeyError:
                raise UnknownPaymentError(payment_id) from None

    # -- writes -----------------------------------------------------------
    def authorise(self, amount: Money, token: str, idempotency_key: str) -> Payment:
        fingerprint = f"{amount.minor}:{amount.currency}:{token}"
        with self._lock:
            payment_id, created = self._idempotency.claim(
                idempotency_key, fingerprint, lambda: f"pay_{next(self._ids)}"
            )
            if not created:
                return self._payments[payment_id]
            payment = Payment(payment_id, amount, token, idempotency_key)
            self._payments[payment_id] = payment
            gateway = self._router.route(payment)
            payment.gateway_name = gateway.name

        result = self._retry.run(lambda: gateway.authorise(payment))

        with self._lock:
            if not result.ok:
                payment.failure_reason = result.code
                payment.transition_to(PaymentStatus.FAILED, result.code)
                self._emit("payment.failed", payment)
                if result.retryable:
                    raise GatewayUnavailableError(f"{gateway.name}: {result.code}")
                raise GatewayDeclinedError(f"{gateway.name}: {result.code}")
            payment.gateway_ref = result.reference
            payment.transition_to(PaymentStatus.AUTHORISED, gateway.name)
            self._emit("payment.authorised", payment)
            return payment

    def capture(self, payment_id: str, amount: Money | None = None) -> Payment:
        payment = self.get(payment_id)
        target = amount or payment.amount
        if payment.status is not PaymentStatus.AUTHORISED:
            raise InvalidTransitionError(f"{payment_id} is {payment.status.value}, not authorised")
        with self._lock:
            # Same rule as `refund`: validate against local state first. `apply_capture` also
            # checks this, but it runs *after* the provider call — so an over-capture would be
            # taken at the PSP and only then refused here, leaving real money captured against
            # a payment this service reports as failed. The contract promises a rejected capture
            # "costs nothing and moves no money", which only holds if the check runs first.
            if payment.captured + target > payment.amount:
                raise PaymentError(
                    f"{payment_id}: capture would exceed authorised {payment.amount}"
                )
        gateway = self._router.route(payment)
        result = self._retry.run(lambda: gateway.capture(payment.gateway_ref or "", target))
        with self._lock:
            if not result.ok:
                payment.failure_reason = result.code
                payment.transition_to(PaymentStatus.FAILED, result.code)
                self._emit("payment.failed", payment)
                raise GatewayDeclinedError(f"{gateway.name}: {result.code}")
            payment.apply_capture(target)
            self._emit("payment.captured", payment)
            return payment

    def refund(self, payment_id: str, amount: Money) -> Payment:
        payment = self.get(payment_id)
        with self._lock:
            # Validate against local state first: a refund we know is illegal never reaches the PSP.
            if payment.refundable < amount:
                raise RefundExceedsCaptureError(
                    f"{payment_id}: refundable is {payment.refundable}, asked for {amount}"
                )
        gateway = self._router.route(payment)
        result = self._retry.run(lambda: gateway.refund(payment.gateway_ref or "", amount))
        with self._lock:
            if not result.ok:
                raise GatewayDeclinedError(f"{gateway.name}: {result.code}")
            payment.apply_refund(amount)
            self._emit("payment.refunded", payment)
            return payment

    def _emit(self, event_type: str, payment: Payment) -> None:
        self._dispatcher.publish(
            PaymentEvent(event_type, payment.id, payment.status, payment.amount, self._clock())
        )


# Demo
# -----------------------------------------------------------------------------


def demo() -> None:
    delays: list[float] = []
    acme_sdk = _AcmeSdk(script=["approved", "declined"])
    bank_sdk = _BankSdk(script=[91, 91, 0])  # issuer down twice, then fine
    router = GatewayRouter(default=AcmeGateway(acme_sdk))
    router.register("tok_ach", LegacyBankGateway(bank_sdk))

    dispatcher = WebhookDispatcher()
    ledger = RecordingSubscriber()
    merchant = FlakyMerchantEndpoint(fail_first=1)
    dispatcher.subscribe(ledger)
    dispatcher.subscribe(merchant)

    ticks = itertools.count(100.0, 0.5)
    service = PaymentService(
        router,
        dispatcher,
        RetryPolicy(max_attempts=3, base_delay=0.01, sleep=delays.append),
        clock=lambda: next(ticks),
    )

    print("== happy path ==")
    order = Money(4999)
    payment = service.authorise(order, "tok_visa_4242", idempotency_key="order-1001")
    print(f"authorised {payment.id} for {payment.amount} via {payment.gateway_name}")
    service.capture(payment.id)
    print(f"captured  {payment.id}: status={payment.status.value} captured={payment.captured}")
    assert payment.status is PaymentStatus.CAPTURED

    print("\n== idempotency ==")
    replay = service.authorise(order, "tok_visa_4242", idempotency_key="order-1001")
    print(f"replayed key order-1001 -> {replay.id}; gateway auth calls so far: {acme_sdk.calls}")
    assert replay is payment, "replay must return the same payment, not a second charge"
    assert acme_sdk.calls == 1, "the gateway must be hit exactly once per idempotency key"
    try:
        service.authorise(Money(9999), "tok_visa_4242", idempotency_key="order-1001")
    except IdempotencyConflictError as exc:
        print(f"same key, different amount rejected: {exc}")

    print("\n== refunds ==")
    service.refund(payment.id, Money(1000))
    print(f"partial refund -> {payment.status.value}, refundable {payment.refundable}")
    assert payment.status is PaymentStatus.PARTIALLY_REFUNDED
    try:
        service.refund(payment.id, Money(9999))
    except RefundExceedsCaptureError as exc:
        print(f"over-refund blocked before the PSP call: {exc}")
    service.refund(payment.id, Money(3999))
    print(f"remainder refunded -> {payment.status.value}")
    assert payment.status is PaymentStatus.REFUNDED
    assert payment.refunded == Money(4999)

    print("\n== declines and illegal transitions ==")
    try:
        service.authorise(Money(2500), "tok_visa_0002", idempotency_key="order-1002")
    except GatewayDeclinedError as exc:
        print(f"declined: {exc}")
    declined = service.get("pay_2")
    assert declined.status is PaymentStatus.FAILED
    try:
        declined.transition_to(PaymentStatus.CAPTURED)
    except InvalidTransitionError as exc:
        print(f"state machine held: {exc}")

    print("\n== retry on a retryable gateway error ==")
    ach = service.authorise(Money(120000), "tok_ach_9911", idempotency_key="order-1003")
    print(f"ACH {ach.id} authorised after {bank_sdk.calls} attempts, backoff {delays}")
    assert bank_sdk.calls == 3 and delays == [0.01, 0.02]
    assert ach.gateway_name == "legacy_bank"

    print("\n== webhooks ==")
    print(f"ledger received {len(ledger.seen)} events; merchant accepted {len(merchant.accepted)}")
    print(f"dead letters: {len(dispatcher.dead_letters)}")
    assert len(ledger.seen) == 6, ledger.seen
    assert merchant.remaining_failures == 0, "the flaky endpoint should have burned its failure"
    assert len(merchant.accepted) == 6, "the retried delivery must still land"
    assert dispatcher.dead_letters == [], "one retry was enough for the flaky endpoint"
    assert Money(4999).minor == 4999 and str(Money(4999)) == "49.99 USD"
    print("all invariants held")


if __name__ == "__main__":
    demo()
