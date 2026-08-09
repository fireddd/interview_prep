"""Extension 2 (Senior) — Many partial captures against one authorisation.

A marketplace order ships in three parcels over a week. Each shipment captures its own slice of
the single authorisation, gets its own provider reference, and later refunds must be drawn against
the capture that actually moved that money — you cannot refund a parcel through a reference the
PSP has never seen.

Two real problems fall out of this.

*The transition table.* `CAPTURED -> CAPTURED` is not legal in `solution._LEGAL_TRANSITIONS`, so a
second capture is refused by the state machine. The README claims the table is data and that
adding a state is a table edit; this extension takes that claim at its word and edits the table
rather than scattering `if` statements. That is the one core touch, and it is a one-line data
change with no new code paths.

*The over-capture race.* `PaymentService.capture` checks capturability, calls the gateway, and only
then runs `apply_capture`, which is where the "captured total never exceeds authorised" invariant
is enforced. With a single capture per payment the status check hides the gap. With repeated
captures the gap is real: two shipments capturing 60% each both pass the check, both move money at
the PSP, and the second is then rejected locally — the worst possible outcome, because the money is
gone and the record says it isn't. This extension closes it with a *reservation*: the slice is
debited from the remaining authorisation under the service lock, before any provider call, and
released on failure. The demo pins a capture open inside the gateway and proves the concurrent one
is refused with zero provider calls.

Client contract delta:
- `capture` may now be called repeatedly while a payment is `AUTHORISED` or `CAPTURED`, and with
  `amount=None` it captures the *remaining* authorised balance rather than the full total.
- The guarantee "the running captured total never exceeds the authorised amount" is strengthened:
  it is now enforced *before* the provider call, not after, so a rejected capture still costs
  nothing — the same promise the contract already makes for over-capture and over-refund.
- New read-only view `captures(payment_id) -> tuple[CaptureRecord, ...]`, each with its own
  provider reference and its own refunded total. Refund allocation is FIFO across those records,
  which is stated rather than left to chance because it decides which reference a partial refund
  lands on.
- `PaymentStatus` gains no member (an `Enum` cannot be extended), so a partially captured payment
  reports `CAPTURED`. Callers that need the distinction compare `captured` against `amount`.

    python3 problems/payment-system/extension_2_partial_captures.py
"""
from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, field

from solution import (
    AcmeGateway,
    GatewayDeclinedError,
    GatewayResult,
    GatewayRouter,
    InvalidTransitionError,
    Money,
    Payment,
    PaymentError,
    PaymentGateway,
    PaymentService,
    PaymentStatus,
    RecordingSubscriber,
    RetryPolicy,
    WebhookDispatcher,
    _AcmeSdk,
    _LEGAL_TRANSITIONS,
)

# The single core touch: legality is a table, so extend the table.
_LEGAL_TRANSITIONS[PaymentStatus.CAPTURED] = _LEGAL_TRANSITIONS[PaymentStatus.CAPTURED] | {
    PaymentStatus.CAPTURED
}


@dataclass
class CaptureRecord:
    """One shipment's slice: its own provider reference and its own refunded total."""

    reference: str
    amount: Money
    refunded: Money = field(init=False)

    def __post_init__(self) -> None:
        self.refunded = Money(0, self.amount.currency)

    @property
    def refundable(self) -> Money:
        return self.amount - self.refunded


class CountingGateway(PaymentGateway):
    """Wrapper that mints a per-capture reference, counts calls, and can pin a capture open.

    `AcmeGateway.capture` echoes the authorisation reference back, which is fine when there is
    exactly one capture and useless when there are three — you cannot refund parcel two through a
    handle that identifies the authorisation. Minting a distinct capture id is an *adapter*
    concern, so it lives in a wrapper here rather than in `PaymentService`; a real PSP hands one
    back in the capture response and this wrapper stands in for that.
    """

    def __init__(self, inner: PaymentGateway) -> None:
        self._inner = inner
        self.name = inner.name
        self.capture_calls = 0
        self.refund_calls: list[tuple[str, Money]] = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.release.set()
        self._ids = itertools.count(1)

    def authorise(self, payment: Payment) -> GatewayResult:
        return self._inner.authorise(payment)

    def capture(self, reference: str, amount: Money) -> GatewayResult:
        self.capture_calls += 1
        self.entered.set()
        self.release.wait(timeout=5)
        result = self._inner.capture(reference, amount)
        if not result.ok:
            return result
        return GatewayResult(True, f"{result.reference}_cap{next(self._ids)}")

    def refund(self, reference: str, amount: Money) -> GatewayResult:
        self.refund_calls.append((reference, amount))
        return self._inner.refund(reference, amount)


class PartialCaptureService(PaymentService):
    """Subclass, because `capture` and `refund` are the methods whose semantics change.

    Everything else — routing, retry, idempotency, the dispatcher, the state machine — is
    inherited untouched.
    """

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._captures: dict[str, list[CaptureRecord]] = {}
        self._reserved: dict[str, Money] = {}

    # -- reads ------------------------------------------------------------
    def captures(self, payment_id: str) -> tuple[CaptureRecord, ...]:
        with self._lock:
            return tuple(self._captures.get(payment_id, ()))

    def remaining_authorised(self, payment_id: str) -> Money:
        payment = self.get(payment_id)
        with self._lock:
            return payment.amount - payment.captured - self._reserved_locked(payment)

    def _reserved_locked(self, payment: Payment) -> Money:
        return self._reserved.get(payment.id, Money(0, payment.amount.currency))

    # -- writes -----------------------------------------------------------
    def capture(self, payment_id: str, amount: Money | None = None) -> Payment:
        payment = self.get(payment_id)

        # Reserve under the lock. This is the whole fix: the invariant is decided here, before a
        # single byte goes to the PSP, so a losing caller cannot move money it will not be
        # credited with.
        with self._lock:
            if payment.status not in (PaymentStatus.AUTHORISED, PaymentStatus.CAPTURED):
                raise InvalidTransitionError(
                    f"{payment_id} is {payment.status.value}, not capturable"
                )
            reserved = self._reserved_locked(payment)
            remaining = payment.amount - payment.captured - reserved
            target = amount if amount is not None else remaining
            if not target.is_positive:
                raise PaymentError(f"{payment_id}: capture amount must be positive")
            if remaining < target:
                raise PaymentError(
                    f"{payment_id}: capture of {target} exceeds remaining authorised {remaining}"
                )
            self._reserved[payment_id] = reserved + target

        gateway = self._router.route(payment)
        try:
            result = self._retry.run(lambda: gateway.capture(payment.gateway_ref or "", target))
        except BaseException:
            with self._lock:
                self._reserved[payment_id] = self._reserved_locked(payment) - target
            raise

        with self._lock:
            self._reserved[payment_id] = self._reserved_locked(payment) - target
            if not result.ok:
                payment.failure_reason = result.code
                payment.transition_to(PaymentStatus.FAILED, result.code)
                self._emit("payment.failed", payment)
                raise GatewayDeclinedError(f"{gateway.name}: {result.code}")
            payment.apply_capture(target)
            self._captures.setdefault(payment_id, []).append(CaptureRecord(result.reference, target))
            self._emit("payment.captured", payment)
            return payment

    def refund(self, payment_id: str, amount: Money) -> Payment:
        payment = self.get(payment_id)

        # Allocate FIFO across capture records under the lock, so two concurrent refunds cannot
        # both claim the same record's balance.
        with self._lock:
            if payment.refundable < amount:
                raise PaymentError(
                    f"{payment_id}: refundable is {payment.refundable}, asked for {amount}"
                )
            plan: list[tuple[CaptureRecord, Money]] = []
            outstanding = amount
            for record in self._captures.get(payment_id, ()):
                if not outstanding.is_positive:
                    break
                take = record.refundable if record.refundable < outstanding else outstanding
                if take.is_positive:
                    plan.append((record, take))
                    record.refunded = record.refunded + take
                    outstanding = outstanding - take
            assert not outstanding.is_positive, "allocation must consume the whole refund"

        for record, slice_amount in plan:
            gateway = self._router.route(payment)
            result = self._retry.run(lambda: gateway.refund(record.reference, slice_amount))
            with self._lock:
                if not result.ok:
                    record.refunded = record.refunded - slice_amount
                    raise GatewayDeclinedError(f"{gateway.name}: {result.code}")
                payment.apply_refund(slice_amount)
        with self._lock:
            self._emit("payment.refunded", payment)
        return payment


def build() -> tuple[PartialCaptureService, CountingGateway, RecordingSubscriber]:
    gateway = CountingGateway(AcmeGateway(_AcmeSdk()))
    router = GatewayRouter(default=gateway)
    dispatcher = WebhookDispatcher()
    ledger = RecordingSubscriber()
    dispatcher.subscribe(ledger)
    ticks = itertools.count(100.0, 0.5)
    service = PartialCaptureService(
        router,
        dispatcher,
        RetryPolicy(max_attempts=3, base_delay=0.0, sleep=lambda _: None),
        clock=lambda: next(ticks),
    )
    return service, gateway, ledger


def main() -> None:
    service, gateway, ledger = build()

    print("== three shipments, three captures, one authorisation ==")
    order = service.authorise(Money(10000), "tok_visa_4242", idempotency_key="ord-1")
    service.capture(order.id, Money(3000))
    service.capture(order.id, Money(4500))
    service.capture(order.id)  # the remainder
    records = service.captures(order.id)
    assert [r.amount for r in records] == [Money(3000), Money(4500), Money(2500)]
    assert order.captured == Money(10000), order.captured
    assert service.remaining_authorised(order.id) == Money(0)
    assert len({r.reference for r in records}) == 3, "each capture needs its own provider reference"
    print(f"captured {order.captured} across {len(records)} references {[r.reference for r in records]}")

    print("\n== partial captures sum exactly; the residue is zero, not small ==")
    total = Money(0)
    for record in records:
        total = total + record.amount
    assert total == order.amount == Money(10000)
    try:
        service.capture(order.id, Money(1))
        raise AssertionError("expected over-capture to be refused")
    except PaymentError as exc:
        print(f"over-capture refused: {exc}")

    print("\n== refunds route to the capture that took the money ==")
    service.refund(order.id, Money(4000))  # spans record 1 (3000) and record 2 (1000)
    assert gateway.refund_calls == [
        (records[0].reference, Money(3000)),
        (records[1].reference, Money(1000)),
    ], gateway.refund_calls
    assert records[0].refundable == Money(0)
    assert records[1].refundable == Money(3500)
    assert order.refunded == Money(4000)
    assert order.status is PaymentStatus.PARTIALLY_REFUNDED
    for reference, slice_amount in gateway.refund_calls:
        print(f"  refunded {slice_amount} against {reference}")

    service.refund(order.id, Money(6000))
    assert order.refunded == order.captured == Money(10000)
    assert order.status is PaymentStatus.REFUNDED
    assert order.refundable == Money(0), "zero-sum: everything captured came back, exactly"
    print(f"fully refunded: captured {order.captured} == refunded {order.refunded}")

    print("\n== the over-capture race is closed before the PSP is called ==")
    service, gateway, _ = build()
    payment = service.authorise(Money(5000), "tok_visa_4242", idempotency_key="ord-2")
    gateway.release.clear()  # pin the first capture open inside the provider call
    outcome: list[object] = []

    def slow_capture() -> None:
        try:
            service.capture(payment.id, Money(3000))
            outcome.append("ok")
        except Exception as exc:  # noqa: BLE001 - reported through the list
            outcome.append(exc)

    thread = threading.Thread(target=slow_capture)
    thread.start()
    assert gateway.entered.wait(timeout=5), "the first capture never reached the gateway"
    calls_before = gateway.capture_calls
    try:
        service.capture(payment.id, Money(3000))
        raise AssertionError("two 3000 captures against a 5000 authorisation must not both win")
    except PaymentError as exc:
        print(f"concurrent capture refused while the first was in flight: {exc}")
    assert gateway.capture_calls == calls_before == 1, "the loser must not touch the provider"
    gateway.release.set()
    thread.join(timeout=5)

    assert outcome == ["ok"], outcome
    assert payment.captured == Money(3000)
    assert service.remaining_authorised(payment.id) == Money(2000)
    assert len(service.captures(payment.id)) == 1
    print(f"captured {payment.captured}, remaining {service.remaining_authorised(payment.id)}")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
