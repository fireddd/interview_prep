"""Extension 1 (SDE-1) — Banded pricing, a fee cap, and an explicit rounding rule.

Pricing wants three things the shipped schedules cannot express: a flat fee on small transfers, a
percentage in the middle, a cheaper percentage at the top; a hard cap so a 10,000.00 transfer is
not charged 75.00; and a rounding rule chosen on purpose rather than inherited from integer
division.

All three are `FeeSchedule` implementations. `TieredFee` is a Composite *over other schedules*, so
a band is priced by a `FlatFee` or a `PercentageFee` that already exists and has already been
tested; `CappedFee` is a decorator that clamps whatever it wraps. `WalletService.transfer` asks for
a fee and posts what it gets back — it does not learn that bands exist.

The interesting part is `HalfEvenPercentageFee`. The shipped `PercentageFee` rounds half up:
`(minor * bps + 5000) // 10000`. On a 0.20 transfer at 2.5% the true fee is exactly 0.005, and half
up bills a whole cent for it — every time, in the same direction. The README names this: "a fee
schedule that rounds up on every small transfer accumulates a systematic bias in the platform's
favour... it should be a deliberate decision rather than an artefact of integer division". The demo
runs two hundred micro-transfers through both rules and shows the platform quietly collecting 2.00
under one and 0.00 under the other, off identical traffic. Neither is wrong. Choosing without
knowing is.

Client contract delta: none. Fees are still exact integer minor units and still predictable from
the amount alone; `trial_balance()` is still zero; the fee leg still appears in the returned entry's
postings. The rounding rule was always part of the contract — this extension makes which rule you
are on a constructor argument instead of a fact buried in one class.

    python3 problems/digital-wallet/extension_1_tiered_fees.py
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

from solution import (
    FeeSchedule,
    FlatFee,
    Ledger,
    Money,
    PercentageFee,
    WalletService,
    _FEES,
)


@dataclass(frozen=True, slots=True)
class HalfEvenPercentageFee(FeeSchedule):
    """Basis points, rounded half to *even*, in integers. 250 bps = 2.5%.

    Identical to `PercentageFee` except at an exact half, where it alternates instead of always
    favouring the platform. Over many small transfers the residue cancels rather than accrues.
    """

    basis_points: int
    minimum: int = 0

    def fee_for(self, amount: Money) -> Money:
        numerator = amount.minor * self.basis_points
        whole, remainder = divmod(numerator, 10_000)
        if remainder * 2 > 10_000 or (remainder * 2 == 10_000 and whole % 2 == 1):
            whole += 1
        return Money(max(whole, self.minimum), amount.currency)


class TieredFee(FeeSchedule):
    """Composite: pick a band by amount, then delegate to that band's own schedule.

    Bands are `(upper_bound_exclusive_minor | None, schedule)` in ascending order; the last band
    must be open-ended. Nothing here knows how a band prices — that is the point of delegating to
    a `FeeSchedule` rather than to a number.
    """

    def __init__(self, bands: list[tuple[int | None, FeeSchedule]]) -> None:
        if not bands or bands[-1][0] is not None:
            raise ValueError("the last band must be open-ended (upper bound None)")
        bounds = [b for b, _ in bands[:-1]]
        if bounds != sorted(bounds) or len(set(bounds)) != len(bounds):
            raise ValueError("band bounds must be strictly ascending")
        self._bands = bands

    def fee_for(self, amount: Money) -> Money:
        for upper, schedule in self._bands:
            if upper is None or amount.minor < upper:
                return schedule.fee_for(amount)
        raise AssertionError("unreachable: the last band is open-ended")


@dataclass(frozen=True, slots=True)
class CappedFee(FeeSchedule):
    """Decorator: never charge more than `cap`, whatever the wrapped schedule says."""

    inner: FeeSchedule
    cap: Money

    def fee_for(self, amount: Money) -> Money:
        fee = self.inner.fee_for(amount)
        return self.cap if self.cap < fee else fee


def build(fees: FeeSchedule) -> tuple[Ledger, WalletService]:
    ticks = itertools.count(1_000.0, 1.0)
    ledger = Ledger(clock=lambda: next(ticks))
    wallet = WalletService(ledger, fees=fees)
    for user in ("alice", "bob"):
        wallet.open_wallet(user)
    return ledger, wallet


def main() -> None:
    schedule = TieredFee(
        [
            (50_00, FlatFee(Money(25))),  # under 50.00: a flat 0.25
            (500_00, PercentageFee(basis_points=150)),  # 50.00-499.99: 1.5%
            (None, CappedFee(PercentageFee(basis_points=75), cap=Money(5_00))),  # 0.75%, max 5.00
        ]
    )

    print("== the band boundaries price exactly ==")
    cases = [
        (Money(10_00), Money(25)),  # flat band
        (Money(49_99), Money(25)),  # last cent of the flat band
        (Money(50_00), Money(75)),  # first cent of the percentage band: 1.5% of 50.00
        (Money(200_00), Money(3_00)),  # 1.5%
        (Money(499_99), Money(7_50)),  # 1.5% of 499.99 = 749.985 -> 750 half up
        (Money(500_00), Money(3_75)),  # the cheaper top band: 0.75%
        (Money(10_000_00), Money(5_00)),  # 75.00 before the cap
    ]
    for amount, expected in cases:
        actual = schedule.fee_for(amount)
        assert actual == expected, (amount, actual, expected)
        print(f"  {str(amount):>14} -> fee {actual}")

    print("\n== the fee revenue account matches the prediction, cent for cent ==")
    ledger, wallet = build(schedule)
    wallet.deposit("alice", Money(1_000_00))
    predicted = Money(0)
    for amount in (Money(10_00), Money(200_00), Money(500_00)):
        predicted = predicted + schedule.fee_for(amount)
        wallet.transfer("alice", "bob", amount)
    assert predicted == Money(7_00), predicted
    assert ledger.balance(_FEES) == predicted, ledger.balance(_FEES)
    assert wallet.balance("alice") == Money(1_000_00) - Money(710_00) - predicted
    assert wallet.balance("bob") == Money(710_00)
    assert ledger.trial_balance() == 0
    print(f"  predicted {predicted}, ledger says {ledger.balance(_FEES)}")

    print("\n== the same traffic, two rounding rules ==")
    micro, count = Money(20), 200  # 0.20 at 2.5% is exactly 0.005 — a perfect tie, every time
    half_up = PercentageFee(basis_points=250)
    half_even = HalfEvenPercentageFee(basis_points=250)
    assert half_up.fee_for(micro) == Money(1), "half up always rounds the tie to the platform"
    assert half_even.fee_for(micro) == Money(0), "half even sends this tie to zero"
    assert half_up.fee_for(Money(60)) == half_even.fee_for(Money(60)) == Money(2), "0.015 -> 0.02"
    assert half_up.fee_for(Money(31)) == half_even.fee_for(Money(31)) == Money(1), "no tie, agree"

    collected: dict[str, Money] = {}
    for name, rule in (("half up", half_up), ("half even", half_even)):
        ledger, wallet = build(rule)
        wallet.deposit("alice", Money(1_000_00))
        for _ in range(count):
            wallet.transfer("alice", "bob", micro)
        collected[name] = ledger.balance(_FEES)
        assert wallet.balance("bob") == Money(40_00), wallet.balance("bob")
        assert ledger.trial_balance() == 0, "zero sum survives either rule"
        assert ledger.balance(_FEES) == ledger.replay_balance(_FEES)
        print(f"  {name:<10} {count} x {micro}: platform collected {collected[name]}")

    assert collected["half up"] == Money(2_00), collected
    assert collected["half even"] == Money(0), collected
    drift = collected["half up"] - collected["half even"]
    assert drift == Money(2_00)
    print(f"  identical traffic, {drift} apart — a pricing decision, not an implementation detail")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
