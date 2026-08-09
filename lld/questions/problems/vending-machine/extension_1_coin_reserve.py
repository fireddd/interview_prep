"""Extension 1 (SDE-1) — A change strategy that keeps a working reserve of small coins.

`ExactChangeStrategy` minimises the *number* of coins paid out. That objective is not free: the
cheapest payout for 30c from a quarter, three dimes and a nickel is quarter-plus-nickel, two coins —
and it spends the machine's only nickel. Three dimes would have paid the same 30c and left the
nickel where it was. The next customer who is owed 5c then gets `ExactChangeError` on a machine
that is fully stocked and holding sixty cents.

`ReservedFloatStrategy` is a decorator over any `ChangeStrategy`. It hides a reserve of scarce
denominations from the strategy it wraps, so ordinary payouts are computed as if those coins did
not exist; if and only if the wrapped strategy cannot pay from the visible float does it retry
against the full one. Hoard when you can, never refuse a sale you could have made — the second half
matters as much as the first, because a reserve that blocks sales has traded one lost sale for
another.

`CoinBank.swap_strategy` is already public and `ChangeStrategy` is already the seam, so this costs
nothing anywhere else. If you found yourself editing `CoinBank`, `MoneyInsertedState.select` or
`DispensingState.dispense`, the Strategy seam was not being used.

Client contract delta: none. `select` still raises `ExactChangeError` exactly when the float cannot
pay, `plan_change` still returns coins the float actually holds, and refunds are untouched — they
return the inserted coins and never consult a strategy at all. What changes is *which* payable plan
gets chosen, which the contract has always left to the installed strategy.

    python3 problems/vending-machine/extension_1_coin_reserve.py
"""
from __future__ import annotations

from typing import Mapping

from solution import (
    ChangeStrategy,
    Coin,
    CoinBank,
    CoinCount,
    ExactChangeError,
    ExactChangeStrategy,
    Inventory,
    Product,
    Slot,
    VendingMachine,
    total_of,
)


class ReservedFloatStrategy(ChangeStrategy):
    """Decorator: pay from the float minus a reserve, falling back to the whole float.

    Composition rather than a fourth hand-written DP, so it wraps *any* strategy — greedy today,
    a coin-count minimiser now, a "prefer to return large coins" objective next quarter — without
    knowing how that strategy searches.
    """

    def __init__(self, inner: ChangeStrategy, reserve: Mapping[Coin, int]) -> None:
        self._inner = inner
        self._reserve = {coin: int(count) for coin, count in reserve.items() if count > 0}
        self.fallbacks = 0  # observability: how often the reserve had to be broken into

    def make_change(self, amount: int, available: Mapping[Coin, int]) -> CoinCount | None:
        visible = {
            coin: max(0, available.get(coin, 0) - self._reserve.get(coin, 0)) for coin in Coin
        }
        plan = self._inner.make_change(amount, visible)
        if plan is not None:
            return plan
        # The reserve exists to protect future sales, not to block the one in front of us.
        plan = self._inner.make_change(amount, dict(available))
        if plan is not None:
            self.fallbacks += 1
        return plan

    @property
    def name(self) -> str:
        held = ", ".join(f"{n} {c.label}" for c, n in sorted(self._reserve.items()))
        return f"Reserved[{held}]({self._inner.name})"


# ---------------------------------------------------------------------------

_SCARCE_FLOAT: dict[Coin, int] = {Coin.QUARTER: 1, Coin.DIME: 3, Coin.NICKEL: 1}


def _build(strategy: ChangeStrategy) -> VendingMachine:
    inventory = Inventory([
        Slot("A1", Product("CH-01", "Chips", 70), quantity=3),
        Slot("B1", Product("GM-01", "Gum", 20), quantity=3),
    ])
    return VendingMachine(inventory, CoinBank(strategy, dict(_SCARCE_FLOAT)))


def _two_sales(strategy: ChangeStrategy) -> tuple[CoinCount, CoinCount | None]:
    """Dollar for 70c chips (30c change), then a quarter for 20c gum (5c change)."""
    machine = _build(strategy)
    machine.insert_coin(Coin.DOLLAR)
    first = machine.select("A1").change
    machine.insert_coin(Coin.QUARTER)
    try:
        return first, machine.select("B1").change
    except ExactChangeError:
        return first, None


def main() -> None:
    exact = ExactChangeStrategy()
    reserved = ReservedFloatStrategy(ExactChangeStrategy(), {Coin.NICKEL: 1})

    # --- 1. the two objectives disagree on the same float --------------------
    assert exact.make_change(30, _SCARCE_FLOAT) == {Coin.QUARTER: 1, Coin.NICKEL: 1}, \
        exact.make_change(30, _SCARCE_FLOAT)
    assert reserved.make_change(30, _SCARCE_FLOAT) == {Coin.DIME: 3}, \
        reserved.make_change(30, _SCARCE_FLOAT)
    print(f"30c from 1 quarter + 3 dimes + 1 nickel: "
          f"{exact.name} pays quarter+nickel (2 coins), {reserved.name} pays 3 dimes (3 coins)")

    # --- 2. that disagreement is worth a whole sale --------------------------
    first_a, second_a = _two_sales(ExactChangeStrategy())
    assert first_a == {Coin.QUARTER: 1, Coin.NICKEL: 1}, first_a
    assert second_a is None, "spending the nickel must strand the 5c sale"
    print(f"min-coins:  sale 1 pays {total_of(first_a)}c as quarter+nickel -> "
          f"sale 2 (5c change) is refused with ExactChangeError")

    keeper = ReservedFloatStrategy(ExactChangeStrategy(), {Coin.NICKEL: 1})
    first_b, second_b = _two_sales(keeper)
    assert first_b == {Coin.DIME: 3}, first_b
    assert second_b == {Coin.NICKEL: 1}, second_b
    # Two, not one: the machine plans the change once in `select` to decide whether the sale is
    # possible and again in `dispense` in case the float moved. A counter on a strategy counts
    # *plans*, not sales, and that is worth knowing before it becomes a metric on a dashboard.
    assert keeper.fallbacks == 2, keeper.fallbacks
    print(f"reserved:   sale 1 pays {total_of(first_b)}c as 3 dimes -> "
          f"sale 2 pays {total_of(second_b)}c from the reserved nickel "
          f"({keeper.fallbacks} plans broke into the reserve, 1 sale)")

    # --- 3. the reserve must never cost a sale that was payable --------------
    #     If the wrapped strategy can pay from the whole float, so must the wrapper.
    floats = [
        _SCARCE_FLOAT,
        {Coin.NICKEL: 2, Coin.DIME: 1},
        {Coin.QUARTER: 3, Coin.NICKEL: 1},
        {Coin.DOLLAR: 1, Coin.DIME: 2},
        {},
    ]
    checked = 0
    for held in floats:
        for amount in range(0, 105, 5):
            if exact.make_change(amount, held) is not None:
                plan = reserved.make_change(amount, held)
                assert plan is not None, (held, amount)
                assert total_of(plan) == amount, (held, amount, plan)
                for coin, count in plan.items():
                    assert count <= held.get(coin, 0), (held, amount, plan)
                checked += 1
    print(f"no lost sales: every one of {checked} payable (float, amount) pairs is still payable, "
          f"and every payout is affordable from the float it came from")

    # --- 4. a live swap rescues a machine that has already refused -----------
    machine = _build(ExactChangeStrategy())
    machine.insert_coin(Coin.DOLLAR)
    machine.select("A1")                       # spends the nickel
    machine.insert_coin(Coin.QUARTER)
    try:
        machine.select("B1")
        raise AssertionError("5c change must be unpayable here")
    except ExactChangeError as exc:
        print(f"live machine: {exc}")
    assert machine.balance == 25, "the customer's quarter survives the refusal"
    assert machine.state_name == "MoneyInserted", machine.state_name
    machine.load_float({Coin.NICKEL: 1})       # a technician tops up small coins
    machine.bank.swap_strategy(ReservedFloatStrategy(ExactChangeStrategy(), {Coin.DIME: 2}))
    rescued = machine.select("B1")
    assert rescued.change == {Coin.NICKEL: 1}, rescued.change
    assert rescued.product.name == "Gum"
    print(f"  after a nickel top-up and a strategy swap: {rescued.product.name}, "
          f"{rescued.change_value}c change, state={machine.state_name}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
