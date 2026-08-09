"""Extension 3 (Staff) — Multi-currency settlement that still nets to zero.

The merchant sells in USD and GBP and is paid out in EUR. Finance reconciles against us, so for
every payment we must be able to say what hit the EUR account — and when a payment is fully
refunded, the EUR account must be *exactly* where it started. Not "within a cent".

**The tension.** The client contract promises there is "no rounding step anywhere in authorise,
capture or refund", that totals are "sums of the amounts you supplied, not approximations of
them", and that a full refund of N partial captures "returns exactly what was taken — there is no
residual cent either way". Cross-currency settlement cannot honour that literally: converting
30.00 USD at 0.8333 gives 24.999 EUR, and EUR has no third decimal. Worse, rounding each line
independently breaks the zero-sum property outright — three refunds of 10.00 USD convert to
8.33 EUR each, total 24.99 EUR, against a captured 25.00 EUR. One cent is left in the merchant's
account that no payment explains, forever, on every order.

Three resolutions were available:

1. *Settle each line independently and accept the drift.* Simple, and wrong: the drift is
   systematic, not random, and finance's reconciliation never closes.
2. *Refuse to convert; make the merchant hold a balance per presentment currency.* Exact, and it
   is what a payout system with real treasury does. Rejected here because the requirement is a
   single EUR payout account.
3. *Chosen:* keep the presentment-currency contract exactly as written — untouched, still exact,
   still float-free — and make settlement a **derived ledger** with an explicitly weaker
   per-line guarantee and an explicitly exact aggregate one. Every settled line is computed as
   `convert(running_total_so_far) - already_settled`, so the running total is always the rounding
   of a single conversion and the lines telescope to it by construction. The last refund absorbs
   whatever the earlier ones left.

**The new guarantee, stated for the caller.**

- Presentment currency: unchanged. `captured`, `refunded` and `refundable` on `Payment` are still
  exact integer minor units with no rounding anywhere.
- Settlement currency: each individual line may differ from an independent conversion of that line
  by **at most 1 minor unit** — and that bound is tight, it is reached. The *sum* of the lines is
  exact: it equals the conversion of the sum, and a fully refunded payment settles to exactly
  zero. Callers must not treat a single settled line as the authoritative value of that refund;
  the ledger is authoritative in aggregate, per payment.
- The FX rate is **locked at authorisation** and stored against the payment. Refunding at the rate
  of the day would make zero-sum arithmetically impossible no matter how the rounding is done, so
  the merchant, not the ledger, absorbs rate movement between capture and refund. That is a
  business decision and it belongs in the contract, not in a rounding helper.
- Rounding is half-even (`round` on a `Fraction`), so the residue does not drift upward across
  millions of orders the way half-up does.

The ledger is a `WebhookSubscriber`, so this is an Observer plugged into the existing seam rather
than a change to `PaymentService`. It recomputes from the payment's absolute totals rather than
from event deltas, which is what makes it safe under the contract's *at-least-once* delivery: a
replayed event produces a zero delta and no line. The contract's other warning applies too — the
event carries the payment's authorised amount, not the delta, so the ledger has to read the live
payment to learn what actually moved.

    python3 problems/payment-system/extension_3_multi_currency.py
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from fractions import Fraction

from solution import (
    AcmeGateway,
    CurrencyMismatchError,
    GatewayRouter,
    Money,
    Payment,
    PaymentEvent,
    PaymentService,
    PaymentStatus,
    RetryPolicy,
    WebhookDispatcher,
    WebhookSubscriber,
    _AcmeSdk,
)


def convert(amount: Money, rate: Fraction, quote: str) -> Money:
    """Exact rational multiply, then one half-even rounding to whole minor units."""
    return Money(round(Fraction(amount.minor) * rate), quote)


class RateBook:
    """Mutable FX source. Rates are `Fraction`s: no float ever touches a money value."""

    def __init__(self, quote: str) -> None:
        self.quote = quote
        self._rates: dict[str, Fraction] = {quote: Fraction(1)}

    def set(self, base: str, rate: Fraction) -> None:
        self._rates[base] = rate

    def get(self, base: str) -> Fraction:
        return self._rates[base]


@dataclass(frozen=True, slots=True)
class SettlementLine:
    payment_id: str
    kind: str  # "capture" | "refund"
    presentment: Money
    settled: Money
    rate: Fraction


@dataclass
class _PaymentBook:
    rate: Fraction
    settled_captured: Money
    settled_refunded: Money
    seen_captured: Money
    seen_refunded: Money
    lines: list[SettlementLine] = field(default_factory=list)


class SettlementLedger(WebhookSubscriber):
    """Derived EUR view of payments denominated in whatever the shopper paid in."""

    def __init__(self, service: PaymentService, rates: RateBook) -> None:
        self._service = service
        self._rates = rates
        self._books: dict[str, _PaymentBook] = {}

    # -- the seam ---------------------------------------------------------
    def deliver(self, event: PaymentEvent) -> None:
        if event.type == "payment.authorised":
            self._lock_rate(self._service.get(event.payment_id))
            return
        if event.type in ("payment.captured", "payment.refunded"):
            self._settle(self._service.get(event.payment_id))

    # -- internals --------------------------------------------------------
    def _lock_rate(self, payment: Payment) -> _PaymentBook:
        book = self._books.get(payment.id)
        if book is None:
            zero = Money(0, self._rates.quote)
            native_zero = Money(0, payment.amount.currency)
            book = _PaymentBook(
                self._rates.get(payment.amount.currency), zero, zero, native_zero, native_zero
            )
            self._books[payment.id] = book
        return book

    def _settle(self, payment: Payment) -> None:
        book = self._lock_rate(payment)
        for kind, running, seen, already in (
            ("capture", payment.captured, book.seen_captured, book.settled_captured),
            ("refund", payment.refunded, book.seen_refunded, book.settled_refunded),
        ):
            # The settled amount for this line is the rounding of the *running total* minus what
            # has already been settled. That is the whole trick: the lines telescope, so their sum
            # is one conversion of one number rather than N independently rounded conversions.
            target = convert(running, book.rate, self._rates.quote)
            delta = target - already
            moved = running - seen
            if moved.minor == 0:  # replayed event, or the other leg did not move
                continue
            book.lines.append(SettlementLine(payment.id, kind, moved, delta, book.rate))
            if kind == "capture":
                book.settled_captured, book.seen_captured = target, running
            else:
                book.settled_refunded, book.seen_refunded = target, running

    # -- reads ------------------------------------------------------------
    def lines(self, payment_id: str) -> tuple[SettlementLine, ...]:
        return tuple(self._books[payment_id].lines)

    def rate_for(self, payment_id: str) -> Fraction:
        return self._books[payment_id].rate

    def net(self, payment_id: str) -> Money:
        book = self._books[payment_id]
        return book.settled_captured - book.settled_refunded

    def merchant_net(self) -> Money:
        total = Money(0, self._rates.quote)
        for payment_id in self._books:
            total = total + self.net(payment_id)
        return total


def main() -> None:
    rates = RateBook("EUR")
    rates.set("USD", Fraction(8333, 10000))  # 1 USD = 0.8333 EUR
    rates.set("GBP", Fraction(11703, 10000))

    router = GatewayRouter(default=AcmeGateway(_AcmeSdk()))
    dispatcher = WebhookDispatcher()
    ticks = itertools.count(100.0, 0.5)
    service = PaymentService(
        router, dispatcher, RetryPolicy(base_delay=0.0, sleep=lambda _: None), clock=lambda: next(ticks)
    )
    ledger = SettlementLedger(service, rates)
    dispatcher.subscribe(ledger)

    print("== the naive ledger loses a cent, permanently ==")
    naive_refund_lines = [convert(Money(1000, "USD"), rates.get("USD"), "EUR") for _ in range(3)]
    naive_total = Money(0, "EUR")
    for line in naive_refund_lines:
        naive_total = naive_total + line
    naive_capture = convert(Money(3000, "USD"), rates.get("USD"), "EUR")
    assert naive_refund_lines == [Money(833, "EUR")] * 3
    assert naive_total == Money(2499, "EUR") and naive_capture == Money(2500, "EUR")
    print(f"  captured {naive_capture} vs 3 x {naive_refund_lines[0]} = {naive_total}: {naive_capture - naive_total} stranded")

    print("\n== the residual ledger nets to zero ==")
    usd = service.authorise(Money(3000, "USD"), "tok_visa_4242", idempotency_key="fx-1")
    service.capture(usd.id)
    for _ in range(3):
        service.refund(usd.id, Money(1000, "USD"))

    lines = ledger.lines(usd.id)
    settled = [line.settled for line in lines]
    assert [line.kind for line in lines] == ["capture", "refund", "refund", "refund"]
    assert settled == [
        Money(2500, "EUR"),
        Money(833, "EUR"),
        Money(834, "EUR"),
        Money(833, "EUR"),
    ], settled
    for line in lines:
        print(f"  {line.kind:<8} {line.presentment} -> {line.settled}")

    refunded_settled = Money(0, "EUR")
    for line in lines[1:]:
        refunded_settled = refunded_settled + line.settled
    assert refunded_settled == settled[0] == Money(2500, "EUR")
    assert ledger.net(usd.id) == Money(0, "EUR"), ledger.net(usd.id)
    print(f"  net {ledger.net(usd.id)} — exactly zero, not approximately")

    print("\n== the per-line bound is 1 minor unit, and it is reached ==")
    worst = 0
    for line in lines:
        independent = convert(line.presentment, line.rate, "EUR")
        worst = max(worst, abs(line.settled.minor - independent.minor))
    assert worst == 1, f"expected the bound to be tight, saw {worst}"
    print(f"  max |line - independent conversion| = {worst} minor unit")

    print("\n== presentment currency is untouched: still exact ==")
    assert usd.refunded == Money(3000, "USD") and usd.captured == Money(3000, "USD")
    assert usd.refundable == Money(0, "USD")
    assert usd.status is PaymentStatus.REFUNDED
    try:
        Money(1, "USD") + Money(1, "EUR")
        raise AssertionError("cross-currency arithmetic must still be refused")
    except CurrencyMismatchError as exc:
        print(f"  cross-currency arithmetic still refused: {exc}")

    print("\n== the rate is locked at authorisation ==")
    gbp = service.authorise(Money(5000, "GBP"), "tok_visa_4242", idempotency_key="fx-2")
    service.capture(gbp.id)
    locked = ledger.rate_for(gbp.id)
    rates.set("GBP", Fraction(15000, 10000))  # sterling moves 28% between capture and refund
    service.refund(gbp.id, Money(2500, "GBP"))
    service.refund(gbp.id, Money(2500, "GBP"))
    gbp_lines = ledger.lines(gbp.id)
    assert all(line.rate == locked == Fraction(11703, 10000) for line in gbp_lines)
    assert [line.settled for line in gbp_lines] == [
        Money(5852, "EUR"),
        Money(2926, "EUR"),
        Money(2926, "EUR"),
    ], [line.settled for line in gbp_lines]
    assert ledger.net(gbp.id) == Money(0, "EUR")
    print(f"  refunded at the authorisation rate {locked}, not the spot rate; net {ledger.net(gbp.id)}")
    print(f"  merchant EUR book across both currencies: {ledger.merchant_net()}")
    assert ledger.merchant_net() == Money(0, "EUR")

    print("\n== at-least-once delivery does not double-count ==")
    before = len(ledger.lines(gbp.id))
    replay = PaymentEvent("payment.refunded", gbp.id, gbp.status, gbp.amount, 0.0)
    ledger.deliver(replay)
    ledger.deliver(replay)
    assert len(ledger.lines(gbp.id)) == before, "absolute totals make replays idempotent"
    assert ledger.merchant_net() == Money(0, "EUR")
    print(f"  two replayed events added {len(ledger.lines(gbp.id)) - before} lines")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
