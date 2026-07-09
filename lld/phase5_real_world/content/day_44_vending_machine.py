"""
=============================================================================
PROBLEM 10: Vending Machine — Low Level Design
=============================================================================

The vending machine is the canonical "State pattern" LLD problem. The machine's
behaviour depends entirely on *what it is currently doing*: before you put money
in, "dispense" is meaningless; once you have paid, "insert more coins" should top
up your balance; while it is dispensing, everything else should be locked out.
Modelling that as a big `if self.status == ...:` ladder rots quickly, so we make
each phase of the machine's life a first-class State object.

=============================================================================
CLARIFYING QUESTIONS (ask these in the interview)
=============================================================================

  - Which coins/notes are accepted? (We use US coins in cents: 5/10/25/100.)
  - Does the machine give change? Must it give *exact* change, and what happens
    if it cannot? (Yes — it refunds if it cannot make change.)
  - Can the user cancel and get a refund mid-transaction? (Yes.)
  - One product per transaction or a shopping cart? (One product — classic model.)
  - Is it multi-threaded (many buttons at once)? (Single controller in this
    model; the State machine already serialises operations.)

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Machine has slots; each slot holds one product type with a quantity + price.
  - User inserts coins, selects a product, and the machine either dispenses the
    product plus correct change, or rejects the request with a reason.
  - User can cancel any time before dispensing and get all inserted coins back.
  - Machine tracks its own coin float so it knows whether it can make change.
  - When every slot is empty the machine goes SOLD OUT and refuses coins.

Non-Functional:
  - Adding a new coin type or product must not touch the state logic.
  - Illegal operations (dispense before paying, etc.) must fail loudly, not
    corrupt state.

=============================================================================
STATE MACHINE
=============================================================================

           insert_coin                 select (funds OK)
  NoCoin ───────────────▶ HasCoin ───────────────────────▶ Dispensing
    ▲  ▲                    │  │                                 │
    │  │  select/dispense   │  │ select (insufficient) -> stay   │ dispense
    │  └────(rejected)──────┘  │ cancel -> refund -> NoCoin       │
    │                          └──────────────────────────────────┘
    │                                       vend + change
    └───────────────────────────────────────────────────────────┘
                 (or -> SoldOut when the last item leaves)

  NoCoinState      : idle, waiting for money. Only insert_coin advances.
  HasCoinState     : holds a running balance. insert_coin tops up; select
                     validates stock + funds + change; cancel refunds.
  DispensingState  : brief committed state; dispense() vends and settles change.
  SoldOutState     : no stock anywhere; rejects coins until restocked.

DESIGN PATTERNS
  State     -> VendingState hierarchy drives all behaviour.
  Strategy  -> ChangeMaker is a pluggable change-making policy (greedy here).
  Facade    -> VendingMachine is the single object the caller talks to.
  Value obj -> Coin (enum), Product / Slot (dataclasses), DispenseResult.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# --- Value objects -----------------------------------------------------------

class Coin(Enum):
    """Accepted coins. Value = worth in cents (avoid float money bugs)."""
    NICKEL = 5
    DIME = 10
    QUARTER = 25
    DOLLAR = 100


@dataclass
class Product:
    code: str          # e.g. "A1"
    name: str          # e.g. "Cola"
    price: int         # in cents


@dataclass
class Slot:
    """A physical slot: one product type, a quantity, arranged by code."""
    product: Product
    quantity: int

    @property
    def is_empty(self) -> bool:
        return self.quantity <= 0


@dataclass
class DispenseResult:
    success: bool
    product: Optional[Product]
    change: dict            # Coin -> count returned to the user
    message: str


# --- Change-making strategy --------------------------------------------------

class ChangeMaker(ABC):
    """Policy for turning an amount of change into physical coins.

    WHY DO WE NEED THIS?
    Change-making looks trivial and isn't, which is exactly why it belongs behind
    a seam. Greedy (largest coin first) is optimal only for CANONICAL coin systems
    like US coins; give it a set such as {1, 3, 4} and asking for 6 it takes 4+1+1
    (three coins) when 3+3 (two) is better — and a real machine that has RUN OUT
    of a denomination can make greedy fail outright even when exact change is
    possible. Fixing that means a different algorithm (dynamic programming), not a
    tweak. Keeping the policy behind make_change() lets the machine swap greedy
    for DP without touching the coin inventory or the state machine, and lets you
    unit-test the algorithm on its own. GreedyChangeMaker below is the simple
    default; note the contract returns None when it cannot make exact change.
    """

    @abstractmethod
    def make_change(self, amount: int, float_counts: dict) -> Optional[dict]:
        """Return {Coin: count} summing to `amount`, or None if impossible.

        `float_counts` maps Coin -> available count. Must not mutate it."""
        raise NotImplementedError


class GreedyChangeMaker(ChangeMaker):
    """Largest-coin-first. Optimal for canonical coin systems like US coins."""

    def make_change(self, amount: int, float_counts: dict) -> Optional[dict]:
        if amount < 0:
            return None
        result: dict = {}
        remaining = amount
        for coin in sorted(Coin, key=lambda c: c.value, reverse=True):
            if remaining <= 0:
                break
            available = float_counts.get(coin, 0)
            use = min(available, remaining // coin.value)
            if use > 0:
                result[coin] = use
                remaining -= use * coin.value
        return result if remaining == 0 else None


# --- State pattern -----------------------------------------------------------

class VendingState(ABC):
    """Base state. Every operation is illegal by default; states allow a subset."""

    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    def insert_coin(self, machine: "VendingMachine", coin: Coin) -> str:
        return f"Cannot insert coins in {self.name()} state."

    def select(self, machine: "VendingMachine", code: str) -> str:
        return f"Cannot select in {self.name()} state."

    def dispense(self, machine: "VendingMachine") -> DispenseResult:
        return DispenseResult(False, None, {}, f"Cannot dispense in {self.name()} state.")

    def cancel(self, machine: "VendingMachine") -> dict:
        return {}


class NoCoinState(VendingState):
    def name(self) -> str:
        return "NO_COIN"

    def insert_coin(self, machine, coin):
        machine._add_balance(coin)
        machine._set_state(HasCoinState())
        return f"Inserted {coin.name} ({coin.value}c). Balance: {machine.balance}c."

    def select(self, machine, code):
        return "Insert coins before selecting a product."


class HasCoinState(VendingState):
    def name(self) -> str:
        return "HAS_COIN"

    def insert_coin(self, machine, coin):
        machine._add_balance(coin)
        return f"Inserted {coin.name} ({coin.value}c). Balance: {machine.balance}c."

    def select(self, machine, code):
        slot = machine._slots.get(code)
        if slot is None:
            return f"No such product: {code}."
        if slot.is_empty:
            return f"{slot.product.name} is out of stock."
        if machine.balance < slot.product.price:
            short = slot.product.price - machine.balance
            return (f"Insufficient funds for {slot.product.name} "
                    f"({slot.product.price}c). Need {short}c more.")
        # Funds OK — verify we could make change *before* committing.
        change_due = machine.balance - slot.product.price
        projected = machine._float_with_inserted()
        if machine._change_maker.make_change(change_due, projected) is None:
            return (f"Cannot make {change_due}c change — select a cheaper item "
                    f"or press cancel for a refund.")
        machine._pending = slot
        machine._set_state(DispensingState())
        return f"Selected {slot.product.name}. Press dispense."

    def cancel(self, machine):
        refund = machine._refund_balance()
        machine._set_state(machine._idle_or_soldout())
        return refund


class DispensingState(VendingState):
    def name(self) -> str:
        return "DISPENSING"

    def dispense(self, machine):
        slot = machine._pending
        assert slot is not None, "Dispensing with no pending selection"
        change_due = machine.balance - slot.product.price

        # Commit the inserted coins into the float, then carve out change.
        machine._commit_inserted_to_float()
        change = machine._change_maker.make_change(change_due, machine._float)
        assert change is not None, "change was pre-validated in HasCoin state"
        for coin, count in change.items():
            machine._float[coin] -= count

        slot.quantity -= 1
        product = slot.product
        machine._reset_balance()
        machine._pending = None
        machine._set_state(machine._idle_or_soldout())
        return DispenseResult(
            True, product, change,
            f"Dispensed {product.name}. Change: {machine.format_coins(change) or 'none'}.",
        )

    def cancel(self, machine):
        # Refund everything; nothing has been committed to the float yet.
        refund = machine._refund_balance()
        machine._pending = None
        machine._set_state(machine._idle_or_soldout())
        return refund


class SoldOutState(VendingState):
    def name(self) -> str:
        return "SOLD_OUT"

    def insert_coin(self, machine, coin):
        return "Machine is sold out — coin returned."

    def select(self, machine, code):
        return "Machine is sold out."


# --- Machine (Facade) --------------------------------------------------------

class VendingMachine:
    """Coin-operated vending machine driven by the State pattern."""

    def __init__(self, slots: list[Slot], initial_float: Optional[dict] = None,
                 change_maker: Optional[ChangeMaker] = None):
        self._slots: dict[str, Slot] = {s.product.code: s for s in slots}
        self._float: dict = {c: 0 for c in Coin}
        if initial_float:
            for coin, count in initial_float.items():
                self._float[coin] += count
        self._change_maker = change_maker or GreedyChangeMaker()
        self._inserted: list[Coin] = []      # coins for the current transaction
        self._pending: Optional[Slot] = None
        self._state: VendingState = self._idle_or_soldout()

    # -- state helpers --
    def _set_state(self, state: VendingState) -> None:
        self._state = state

    def _idle_or_soldout(self) -> VendingState:
        return NoCoinState() if any(not s.is_empty for s in self._slots.values()) else SoldOutState()

    @property
    def state_name(self) -> str:
        return self._state.name()

    # -- balance / float helpers --
    @property
    def balance(self) -> int:
        return sum(c.value for c in self._inserted)

    def _add_balance(self, coin: Coin) -> None:
        self._inserted.append(coin)

    def _reset_balance(self) -> None:
        self._inserted = []

    def _refund_balance(self) -> dict:
        refund: dict = {}
        for coin in self._inserted:
            refund[coin] = refund.get(coin, 0) + 1
        self._inserted = []
        return refund

    def _float_with_inserted(self) -> dict:
        """Float as it *would* look after the inserted coins are committed."""
        projected = dict(self._float)
        for coin in self._inserted:
            projected[coin] = projected.get(coin, 0) + 1
        return projected

    def _commit_inserted_to_float(self) -> None:
        for coin in self._inserted:
            self._float[coin] += 1

    # -- public API (delegates to current state) --
    def insert_coin(self, coin: Coin) -> str:
        return self._state.insert_coin(self, coin)

    def select(self, code: str) -> str:
        return self._state.select(self, code)

    def dispense(self) -> DispenseResult:
        return self._state.dispense(self)

    def cancel(self) -> dict:
        return self._state.cancel(self)

    # -- display --
    @staticmethod
    def format_coins(coins: dict) -> str:
        parts = [f"{count}x{coin.name}" for coin, count in
                 sorted(coins.items(), key=lambda kv: -kv[0].value) if count > 0]
        return ", ".join(parts)

    def show_inventory(self) -> None:
        print(f"  [{self.state_name}] float={self.format_coins(self._float) or 'empty'}")
        for code, slot in self._slots.items():
            print(f"    {code}: {slot.product.name:<8} {slot.product.price:>4}c  qty={slot.quantity}")


# =============================================================================
# DEMO
# =============================================================================

if __name__ == "__main__":
    print("=== Vending Machine LLD Demo (State pattern) ===\n")

    machine = VendingMachine(
        slots=[
            Slot(Product("A1", "Cola", 60), quantity=2),
            Slot(Product("A2", "Water", 45), quantity=1),
            Slot(Product("B1", "Chips", 100), quantity=1),
        ],
        # Float so the machine can make change: plenty of nickels/dimes/quarters.
        initial_float={Coin.NICKEL: 10, Coin.DIME: 10, Coin.QUARTER: 10},
    )

    print("Initial inventory:")
    machine.show_inventory()

    # --- 1) A successful purchase with change ---
    print("\n--- Purchase Cola (60c) paying 75c ---")
    print(" ", machine.insert_coin(Coin.QUARTER))   # 25
    print(" ", machine.insert_coin(Coin.QUARTER))   # 50
    print(" ", machine.insert_coin(Coin.QUARTER))   # 75
    print(" ", machine.select("A1"))
    result = machine.dispense()
    print("  =>", result.message)
    assert result.success and result.product.name == "Cola"
    assert sum(c.value * n for c, n in result.change.items()) == 15  # 75 - 60

    # --- 2) Insufficient funds ---
    print("\n--- Try Chips (100c) paying only 50c ---")
    print(" ", machine.insert_coin(Coin.QUARTER))   # 25
    print(" ", machine.insert_coin(Coin.QUARTER))   # 50
    msg = machine.select("B1")
    print(" ", msg)
    assert "Insufficient funds" in msg
    refund = machine.cancel()
    print("  Cancelled, refunded:", machine.format_coins(refund))
    assert sum(c.value * n for c, n in refund.items()) == 50

    # --- 3) Drive a slot to empty, then hit SOLD OUT ---
    print("\n--- Buy the last Water (45c), then last Chips, then last Cola ---")
    machine.insert_coin(Coin.QUARTER)
    machine.insert_coin(Coin.QUARTER)               # 50 -> Water 45, 5c change
    machine.select("A2")
    r = machine.dispense()
    print("  Water:", r.message)

    for _ in range(4):
        machine.insert_coin(Coin.QUARTER)           # 100 -> Chips 100, no change
    machine.select("B1")
    r = machine.dispense()
    print("  Chips:", r.message)

    machine.insert_coin(Coin.QUARTER)
    machine.insert_coin(Coin.QUARTER)
    machine.insert_coin(Coin.DIME)                  # 60 -> last Cola
    machine.select("A1")
    r = machine.dispense()
    print("  Cola: ", r.message)

    print("\nAll slots now empty. State:", machine.state_name)
    assert machine.state_name == "SOLD_OUT"
    print(" ", machine.insert_coin(Coin.QUARTER))
    print(" ", machine.select("A1"))

    print("\nFinal inventory:")
    machine.show_inventory()
    print("\nAll assertions passed.")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- State: the canonical vending-machine example
#   of state-driven behavior
#   https://refactoring.guru/design-patterns/state
# - SourceMaking -- State: NoCoin / HasCoin / Dispensing transitions
#   https://sourcemaking.com/design_patterns/state
# - GoF, "Design Patterns" -- State chapter (no stable URL)
# =============================================================================
