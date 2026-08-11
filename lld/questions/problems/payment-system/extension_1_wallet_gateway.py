"""Extension 1 (SDE-1) — A stored-value wallet as a third PSP.

Adds a wallet provider whose vendor SDK is deliberately unlike the other two: it speaks
*decimal strings* ("49.99") rather than minor units, returns a response object instead of a dict
or a tuple, and has its own vocabulary for "no money", "frozen account" and "come back later".

The whole extension is one `PaymentGateway` subclass plus one `router.register` call. Nothing in
`PaymentService`, `Payment`, `RetryPolicy` or `Money` moves. The one thing the adapter must not do
is reach for `float`: parsing "49.99" with `float()` and multiplying by 100 is how a cent goes
missing, so the conversion is string-splitting into ints in both directions and the demo asserts
the wallet's own ledger nets to zero against the payments we ran through it.

Client contract delta: none. `Money` still crosses the boundary as integer minor units, a decline
is still `GatewayDeclinedError`, an outage is still `GatewayUnavailableError`. Callers cannot tell
from the API which PSP served them — they read `payment.gateway_name` if they care.

    python3 problems/payment-system/extension_1_wallet_gateway.py
"""
from __future__ import annotations

import itertools
from collections import deque
from dataclasses import dataclass

from solution import (
    AcmeGateway,
    GatewayDeclinedError,
    GatewayResult,
    GatewayRouter,
    Money,
    Payment,
    PaymentGateway,
    PaymentService,
    PaymentStatus,
    RecordingSubscriber,
    RetryPolicy,
    WebhookDispatcher,
    _AcmeSdk,
)

# Exact conversion between the wallet's decimal strings and our minor units.
# -----------------------------------------------------------------------------


def minor_to_decimal(amount: Money) -> str:
    """4999 -> "49.99". Integer division only; `f"{minor/100:.2f}"` is the bug this avoids."""
    whole, frac = divmod(abs(amount.minor), 100)
    return f"{'-' if amount.minor < 0 else ''}{whole}.{frac:02d}"


def decimal_to_minor(text: str, currency: str) -> Money:
    """"49.99" -> Money(4999). Rejects anything that is not exactly two decimal places."""
    sign = -1 if text.startswith("-") else 1
    whole, _, frac = text.lstrip("-").partition(".")
    if len(frac) != 2 or not whole.isdigit() or not frac.isdigit():
        raise ValueError(f"wallet returned an un-representable amount: {text!r}")
    return Money(sign * (int(whole) * 100 + int(frac)), currency)


# Pretend vendor SDK #3 — response objects and decimal strings
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _WalletResponse:
    outcome: str  # SETTLED | INSUFFICIENT_FUNDS | WALLET_FROZEN | BACKEND_BUSY
    txn: str = ""
    amount: str = "0.00"


class _WalletSdk:
    """Stored-value vendor. Keeps its own balance so we can prove the ledger nets to zero."""

    def __init__(self, balance: str = "100.00", script: list[str] | None = None) -> None:
        self.balance_minor = decimal_to_minor(balance, "USD").minor
        self.opening_minor = self.balance_minor
        self.script = deque(script or [])
        self.calls = 0
        self._ids = itertools.count(1)

    def _next(self) -> str:
        return self.script.popleft() if self.script else "SETTLED"

    def debit(self, wallet_id: str, amount: str, currency: str) -> _WalletResponse:
        self.calls += 1
        outcome = self._next()
        cents = decimal_to_minor(amount, currency).minor
        if outcome == "SETTLED" and cents > self.balance_minor:
            outcome = "INSUFFICIENT_FUNDS"
        if outcome != "SETTLED":
            return _WalletResponse(outcome)
        self.balance_minor -= cents
        return _WalletResponse("SETTLED", f"wal_{next(self._ids)}", amount)

    def credit(self, txn: str, amount: str, currency: str) -> _WalletResponse:
        self.calls += 1
        self.balance_minor += decimal_to_minor(amount, currency).minor
        return _WalletResponse("SETTLED", f"{txn}_c{next(self._ids)}", amount)


class WalletGateway(PaymentGateway):
    """Adapter over `_WalletSdk`. The only place in the process that knows about strings."""

    name = "wallet"
    _RETRYABLE = {"BACKEND_BUSY"}

    def __init__(self, sdk: _WalletSdk) -> None:
        self._sdk = sdk

    def _translate(self, raw: _WalletResponse) -> GatewayResult:
        if raw.outcome == "SETTLED":
            return GatewayResult(True, raw.txn)
        return GatewayResult(
            False, code=f"wallet_{raw.outcome.lower()}", retryable=raw.outcome in self._RETRYABLE
        )

    def authorise(self, payment: Payment) -> GatewayResult:
        return self._translate(
            self._sdk.debit(
                payment.method_token, minor_to_decimal(payment.amount), payment.amount.currency
            )
        )

    def capture(self, reference: str, amount: Money) -> GatewayResult:
        # A wallet debit is immediate; capture is a no-op confirmation of an existing hold.
        return GatewayResult(True, reference)

    def refund(self, reference: str, amount: Money) -> GatewayResult:
        return self._translate(self._sdk.credit(reference, minor_to_decimal(amount), amount.currency))


def main() -> None:
    assert minor_to_decimal(Money(4999)) == "49.99"
    assert decimal_to_minor("49.99", "USD") == Money(4999)
    assert decimal_to_minor(minor_to_decimal(Money(5)), "USD") == Money(5)  # 0.05, not 0.05000001

    delays: list[float] = []
    wallet_sdk = _WalletSdk(
        balance="100.00",
        # first auth fine; then a busy backend twice; then an amount the wallet cannot cover.
        script=["SETTLED", "BACKEND_BUSY", "BACKEND_BUSY", "SETTLED", "SETTLED"],
    )
    acme_sdk = _AcmeSdk()
    router = GatewayRouter(default=AcmeGateway(acme_sdk))
    router.register("tok_wallet", WalletGateway(wallet_sdk))

    dispatcher = WebhookDispatcher()
    ledger = RecordingSubscriber()
    dispatcher.subscribe(ledger)
    ticks = itertools.count(100.0, 0.5)
    service = PaymentService(
        router,
        dispatcher,
        RetryPolicy(max_attempts=3, base_delay=0.01, sleep=delays.append),
        clock=lambda: next(ticks),
    )

    print("== wallet routing ==")
    p1 = service.authorise(Money(4999), "tok_wallet_ada", idempotency_key="w-1")
    service.capture(p1.id)
    assert p1.gateway_name == "wallet", p1.gateway_name
    assert p1.captured == Money(4999)
    assert wallet_sdk.balance_minor == 10000 - 4999
    print(f"{p1.id}: {p1.amount} via {p1.gateway_name}, wallet balance now {wallet_sdk.balance_minor}")

    print("\n== card still routes to the default PSP ==")
    p2 = service.authorise(Money(2500), "tok_visa_4242", idempotency_key="w-2")
    assert p2.gateway_name == "acme" and acme_sdk.calls == 1
    print(f"{p2.id}: {p2.amount} via {p2.gateway_name}")

    print("\n== a busy wallet backend is retryable ==")
    p3 = service.authorise(Money(1000), "tok_wallet_ada", idempotency_key="w-3")
    assert p3.status is PaymentStatus.AUTHORISED
    assert delays == [0.01, 0.02], delays
    assert wallet_sdk.balance_minor == 10000 - 4999 - 1000
    print(f"{p3.id} authorised after backoff {delays}")

    print("\n== an empty wallet is a decline, never retried ==")
    before = wallet_sdk.calls
    try:
        service.authorise(Money(999999), "tok_wallet_ada", idempotency_key="w-4")
        raise AssertionError("expected a decline")
    except GatewayDeclinedError as exc:
        print(f"declined: {exc}")
    assert wallet_sdk.calls == before + 1, "a decline must cost exactly one provider call"
    failed = service.get("pay_4")
    assert failed.status is PaymentStatus.FAILED
    assert failed.failure_reason == "wallet_insufficient_funds"

    print("\n== the wallet ledger nets to zero ==")
    service.refund(p1.id, Money(4999))
    assert p1.status is PaymentStatus.REFUNDED and p1.refunded == Money(4999)
    net = wallet_sdk.opening_minor - wallet_sdk.balance_minor
    assert net == 1000, f"only the un-refunded 10.00 should be gone, got {net}"
    assert wallet_sdk.balance_minor == 9000
    print(f"opening 100.00 - refunded 49.99 - held 10.00 = {minor_to_decimal(Money(wallet_sdk.balance_minor))}")
    assert len(ledger.seen) == 6, [e.type for e in ledger.seen]

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
