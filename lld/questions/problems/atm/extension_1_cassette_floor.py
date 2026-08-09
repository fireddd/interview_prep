"""Extension 1 (SDE-1) — Cassette reserve floors.

Operators want a floor under a cassette: "never let the 200s drop below four notes, they are the
only thing that can pay a 600 when the 100 cassette is dry". A machine that empties its small-note
cassette on one 6,000 withdrawal spends the rest of the day refusing everyone who wants an odd
amount.

The point of this extension is that it costs the machine *nothing*. `DispenseStrategy` already
takes the inventory as an argument, so a floor is a strategy that wraps another strategy and hands
the planner a reduced inventory. `CashVault`, `ATM` and `withdraw` are untouched. If you found
yourself editing `CashVault.reserve` or adding a `if count - floor < 0` check inside the vault, the
Strategy seam was not being used — and worse, the refusal message would then lie, because the
planner would have been shown notes it was never allowed to spend.

Client contract delta: none. `withdraw` still returns a `Transaction`, still refuses with
`CannotDispenseError`, and the refusal still names the notes the planner actually had. The floor
simply makes the set of impossible amounts larger. Every plan still satisfies
`sum(denomination * count) == amount` exactly.

    python3 problems/atm/extension_1_cassette_floor.py
"""

from __future__ import annotations

from typing import Mapping, Sequence

from solution import (
    BankAccount,
    Card,
    CannotDispenseError,
    DispenseStrategy,
    InMemoryBank,
    LargestFirstDispenser,
    MechanicalDispenser,
    Money,
    Plan,
    TxStatus,
    build_atm,
)


class FloorProtected(DispenseStrategy):
    """Decorator: hide the floor notes from the planner, then delegate ordering to `inner`.

    Composition rather than inheritance, so it wraps *any* DispenseStrategy — largest-first today,
    even-spread next quarter — and inherits the greedy pass, the memoised fallback and the refusal
    from the base class for free.

    Subtracting the floor before planning rather than after is what keeps the refusal honest: the
    planner never sees a note it may not spend, so it can never propose a plan it must then
    retract, and the `CannotDispenseError` message quotes the inventory the decision was actually
    made from.
    """

    def __init__(self, inner: DispenseStrategy, floors: Mapping[int, int]) -> None:
        self._inner = inner
        self._floors = dict(floors)

    @property
    def name(self) -> str:  # type: ignore[override]
        return f"FloorProtected({self._inner.name})"

    def set_floor(self, denomination: Money, count: int) -> None:
        """The operator raises or drops a floor between customers. No vault surgery involved."""
        if count < 0:
            raise ValueError("a floor cannot be negative")
        self._floors[denomination.minor] = count

    def floor(self, denomination: Money) -> int:
        return self._floors.get(denomination.minor, 0)

    def order(self, denominations: Sequence[int]) -> list[int]:
        return self._inner.order(denominations)

    def plan(self, amount: Money, inventory: Mapping[int, int]) -> Plan:
        usable = {d: max(0, c - self._floors.get(d, 0)) for d, c in inventory.items()}
        return super().plan(amount, usable)


def _notes(plan: Mapping[int, int]) -> str:
    return " + ".join(f"{c}x{Money(d)}" for d, c in sorted(plan.items(), reverse=True) if c)


def _open(strategy: DispenseStrategy):
    bank = InMemoryBank([BankAccount("acc-1", "4321", Money(50_000_00))])
    atm = build_atm(strategy, MechanicalDispenser(), bank)
    atm.insert_card(Card("6011-0000-0000-0001", "acc-1"))
    atm.enter_pin("4321")
    return atm


def main() -> None:
    two_hundred = Money(200_00)

    # Control: no floor. The base solution's fallback finds three 200s for a 600.
    plain = _open(LargestFirstDispenser())
    txn = plain.withdraw(Money(600_00))
    assert txn.plan == {200_00: 3}, txn.plan
    assert txn.status is TxStatus.COMPLETED
    print(f"no floor      600.00 INR -> {_notes(txn.plan)}")

    # Same machine, same amount, four 200s held back for the rest of the day.
    strategy = FloorProtected(LargestFirstDispenser(), {200_00: 4})
    atm = _open(strategy)
    assert strategy.name == "FloorProtected(largest-first)"
    print(f"machine holds {_notes(atm.vault.inventory)}, floor of 4 on {two_hundred}")

    before_cash, before_balance = atm.vault.total(), atm.balance()
    try:
        atm.withdraw(Money(600_00))
        raise AssertionError("600 should be unmakeable with only two spendable 200s")
    except CannotDispenseError as exc:
        message = str(exc)
    assert "2x200.00 INR" in message, message
    assert atm.vault.inventory[200_00] == 6, "the floor notes are real notes, still in the cassette"
    assert atm.vault.total() == before_cash, "a refusal moves nothing"
    assert atm.balance() == before_balance, "and touches no account"
    assert atm.journal[-1].status is TxStatus.REFUSED
    print("floor 4       600.00 INR -> refused, planner saw only 2 spendable 200s")

    # Amounts that do not need the protected cassette are unaffected.
    txn = atm.withdraw(Money(2_500_00))
    assert txn.plan == {2_000_00: 1, 500_00: 1}, txn.plan
    print(f"floor 4     2,500.00 INR -> {_notes(txn.plan)}")

    # Spend the two notes above the floor, then watch the floor hold the line.
    txn = atm.withdraw(Money(400_00))
    assert txn.plan == {200_00: 2}, txn.plan
    assert atm.vault.inventory[200_00] == 4, "drained exactly down to the floor, never through it"
    print(f"floor 4       400.00 INR -> {_notes(txn.plan)}, 200s now at the floor")

    try:
        atm.withdraw(Money(200_00))
        raise AssertionError("the floor must refuse even a single note below it")
    except CannotDispenseError:
        pass
    assert atm.vault.inventory[200_00] == 4
    print("floor 4       200.00 INR -> refused, 4 notes still protected")

    # The operator drops the floor at cash-out time; the previously impossible amount is now fine.
    strategy.set_floor(two_hundred, 0)
    txn = atm.withdraw(Money(600_00))
    assert txn.plan == {200_00: 3}, txn.plan
    assert atm.vault.inventory[200_00] == 1
    print(f"floor 0       600.00 INR -> {_notes(txn.plan)}")

    # Money stays exact: every completed plan sums to its amount, to the paisa.
    completed = [t for t in atm.journal if t.status is TxStatus.COMPLETED]
    assert len(completed) == 3
    for t in completed:
        assert sum(d * c for d, c in t.plan.items()) == t.amount.minor, t
    spent = sum(t.amount.minor for t in completed)
    assert atm.balance() == Money(50_000_00) - Money(spent)
    assert atm.vault.total() == before_cash - Money(spent)
    print(f"exactness     {len(completed)} plans sum to {Money(spent)}, balance and vault agree")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
