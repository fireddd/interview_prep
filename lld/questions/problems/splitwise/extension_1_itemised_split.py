"""Extension 1 (SDE-1) — Split an itemised restaurant bill, with tax and tip.

Nobody wants to split a restaurant bill equally when one person had the wine. The receipt has
line items with named consumers, then tax and tip on top, and the fair answer is: you pay for what
you ate, plus your proportional share of the tax and tip.

This is a fifth `SplitStrategy` and nothing else. Each item is divided among its own consumers with
the same `allocate` the other strategies use, everyone's item subtotal is summed, and then tax and
tip are apportioned with one more `allocate` call weighted by those subtotals. `Group.add_expense`,
`BalanceGraph` and `SplitStrategy.validate` are untouched — the base class's `validate` is what
catches you if the arithmetic slips.

Note that `allocate` is used *twice per bill*, which is where the residue could go wrong. The
per-item allocations each sum exactly to their item, the tax-and-tip allocation sums exactly to
tax + tip, so the totals sum to exactly the bill. Rounding each person's tax share independently —
`share * tax // subtotal` per person, no remainder pass — is the bug this avoids, and it is the
same bug the equal split has when you forget the leftover cent.

Client contract delta: none. Shares still sum to exactly the expense total, the residue still goes
to the largest fractional remainders with ties broken by name, and a participant who ate nothing
gets an explicit zero share rather than being dropped from the expense.

    python3 problems/splitwise/extension_1_itemised_split.py
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Mapping, Sequence

from solution import (
    EqualSplit,
    Group,
    InvalidSplitError,
    Money,
    SplitStrategy,
    allocate,
)


@dataclass(frozen=True, slots=True)
class LineItem:
    name: str
    price: Money
    consumers: tuple[str, ...]


class ItemisedSplit(SplitStrategy):
    """Per-item consumption, then tax and tip in proportion to each person's item subtotal."""

    def __init__(self, items: Sequence[LineItem], tax: Money, tip: Money) -> None:
        if not items:
            raise InvalidSplitError("an itemised bill needs at least one line item")
        self._items = tuple(items)
        self._tax = tax
        self._tip = tip

    def divide(self, amount: Money, participants: Sequence[str]) -> dict[str, Money]:
        people = set(participants)
        subtotals: dict[str, int] = {who: 0 for who in people}
        for item in self._items:
            if not item.consumers:
                raise InvalidSplitError(f"{item.name!r} has no consumers")
            strangers = set(item.consumers) - people
            if strangers:
                raise InvalidSplitError(f"{item.name!r} lists non-participants {sorted(strangers)}")
            for who, share in allocate(item.price, {c: 1 for c in item.consumers}).items():
                subtotals[who] += share.minor

        items_total = sum(subtotals.values())
        surcharge = self._tax + self._tip
        if items_total + surcharge.minor != amount.minor:
            raise InvalidSplitError(
                f"items {items_total} + tax/tip {surcharge.minor} != expense {amount.minor}"
            )

        shares = {who: Money(minor, amount.currency) for who, minor in subtotals.items()}
        if surcharge.is_positive:
            # One allocation over the whole surcharge, weighted by consumption. Rounding each
            # person's slice on its own is how the cent goes missing.
            for who, extra in allocate(surcharge, subtotals).items():
                shares[who] = shares[who] + extra
        return self.validate(shares, amount)

    def subtotals(self, participants: Sequence[str]) -> Mapping[str, int]:
        """Exposed for the demo: what each person consumed, before tax and tip."""
        totals: dict[str, int] = {who: 0 for who in participants}
        for item in self._items:
            for who, share in allocate(item.price, {c: 1 for c in item.consumers}).items():
                totals[who] += share.minor
        return totals


def main() -> None:
    ticks = itertools.count(1.0)
    everyone = ["alice", "bob", "carol", "dave"]
    group = Group("Dinner", everyone, clock=lambda: next(ticks))

    bill = ItemisedSplit(
        items=[
            LineItem("pizza", Money(30_01), ("alice", "bob", "carol")),  # 30.01 three ways
            LineItem("salad", Money(12_50), ("bob", "dave")),
            LineItem("wine", Money(45_00), ("alice", "dave")),
        ],
        tax=Money(8_75),
        tip=Money(15_00),
    )
    total = Money(111_26)

    print("== consumption before tax and tip ==")
    subtotals = bill.subtotals(everyone)
    for who in everyone:
        print(f"  {who:<6} {Money(subtotals[who])}")
    assert subtotals == {"alice": 32_51, "bob": 16_25, "carol": 10_00, "dave": 28_75}
    assert sum(subtotals.values()) == 87_51, "the odd cent on the pizza went to alice, by name"

    print("\n== the whole bill, tax and tip apportioned by consumption ==")
    expense = group.add_expense("Trattoria", total, "carol", everyone, bill)
    for who in everyone:
        share = expense.owed_by[who]
        surcharge = share - Money(subtotals[who])
        print(f"  {who:<6} {share}  (consumption {Money(subtotals[who])} + share of tax/tip {surcharge})")
    assert expense.owed_by == {
        "alice": Money(41_33),
        "bob": Money(20_66),
        "carol": Money(12_72),
        "dave": Money(36_55),
    }, expense.owed_by
    assert sum(s.minor for s in expense.owed_by.values()) == total.minor, "the parts equal the whole"

    print("\n== the residue rule is the same one, and it is stable ==")
    again = ItemisedSplit(
        items=[
            LineItem("pizza", Money(30_01), ("alice", "bob", "carol")),
            LineItem("salad", Money(12_50), ("bob", "dave")),
            LineItem("wine", Money(45_00), ("alice", "dave")),
        ],
        tax=Money(8_75),
        tip=Money(15_00),
    ).divide(total, everyone)
    assert again == expense.owed_by, "two computations of the same bill must be identical"
    print("  recomputed the bill from scratch: identical, cent for cent")

    print("\n== somebody who only watched still appears, at zero ==")
    watcher = ItemisedSplit(
        items=[LineItem("coffee", Money(9_00), ("alice", "bob"))], tax=Money(0), tip=Money(0)
    ).divide(Money(9_00), ["alice", "bob", "carol"])
    assert watcher == {"alice": Money(4_50), "bob": Money(4_50), "carol": Money(0)}
    print(f"  {watcher['carol']} for carol, explicitly — not silently dropped")

    print("\n== a receipt that does not add up is refused, and writes nothing ==")
    before = len(group.history())
    wrong = ItemisedSplit(
        items=[LineItem("pizza", Money(30_00), ("alice", "bob"))], tax=Money(2_00), tip=Money(0)
    )
    try:
        group.add_expense("bad receipt", Money(33_00), "alice", everyone, wrong)
        raise AssertionError("expected the totals check to fire")
    except InvalidSplitError as exc:
        print(f"  refused: {exc}")
    try:
        ItemisedSplit(
            items=[LineItem("pizza", Money(30_00), ("alice", "eve"))], tax=Money(0), tip=Money(0)
        ).divide(Money(30_00), everyone)
        raise AssertionError("expected the non-participant check to fire")
    except InvalidSplitError as exc:
        print(f"  refused: {exc}")
    assert len(group.history()) == before, "a rejected expense leaves the log untouched"

    print("\n== the group still nets to zero ==")
    group.add_expense("nightcap", Money(20_00), "dave", everyone, EqualSplit())
    balances = group.balances()
    for who, money in balances.items():
        print(f"  {who:<6} {money}")
    assert sum(m.minor for m in balances.values()) == 0
    assert balances["carol"] == Money(111_26) - Money(12_72) - Money(5_00), balances["carol"]

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
