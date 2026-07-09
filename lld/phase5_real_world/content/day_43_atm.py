"""
=============================================================================
PROBLEM 9: ATM — Low Level Design
=============================================================================

REQUIREMENTS
------------
- ATM holds currency in different denominations (notes and coins)
- User can withdraw money (ATM dispenses notes/coins from inventory)
- User can deposit money (ATM accepts notes/coins and updates inventory)
- Withdraw: specify amount; ATM returns breakdown by denomination (or fails)
- Deposit: specify which denominations and how many; ATM adds to inventory

=============================================================================
LLD — KEY ENTITIES
=============================================================================

  Denomination     → Enum or value: 2000, 500, 200, 100, 50, 20, 10, 5, 2, 1 (or notes vs coins)
  CashInventory    → Maps denomination → count (how many of each)
  DispenseResult   → success, amount, breakdown {denom: count}, message
  DepositResult    → success, total added, updated inventory summary, message
  ATM              → Has CashInventory; withdraw(amount), deposit(denominations)

DESIGN DECISIONS
----------------
- Withdraw: use greedy (largest denomination first) to minimize number of notes/coins
- Inventory is updated on successful withdraw (deduct) and deposit (add)
- Amounts in integer (e.g. rupees or smallest unit) to avoid float issues
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Denomination(Enum):
    """Currency denominations (notes and coins). Value = face value."""
    NOTE_2000 = 2000
    NOTE_500 = 500
    NOTE_200 = 200
    NOTE_100 = 100
    NOTE_50 = 50
    NOTE_20 = 20
    NOTE_10 = 10
    COIN_5 = 5
    COIN_2 = 2
    COIN_1 = 1

    @property
    def value_rupees(self) -> int:
        return self.value


@dataclass
class CashInventory:
    """Holds count of each denomination. denomination -> count."""
    _counts: dict[Denomination, int] = field(default_factory=dict)

    def __post_init__(self):
        for d in Denomination:
            self._counts.setdefault(d, 0)

    def get(self, denom: Denomination) -> int:
        return self._counts.get(denom, 0)

    def set(self, denom: Denomination, count: int) -> None:
        if count < 0:
            raise ValueError(f"Count cannot be negative: {denom}")
        self._counts[denom] = count

    def add(self, denom: Denomination, count: int) -> None:
        self._counts[denom] = self.get(denom) + count

    def deduct(self, denom: Denomination, count: int) -> None:
        current = self.get(denom)
        if current < count:
            raise ValueError(f"Insufficient {denom.name}: have {current}, need {count}")
        self._counts[denom] = current - count

    def total_value(self) -> int:
        return sum(self.get(d) * d.value for d in Denomination)

    def copy(self) -> "CashInventory":
        return CashInventory(_counts=dict(self._counts))


@dataclass
class WithdrawResult:
    success: bool
    amount: int
    breakdown: dict[Denomination, int]  # denom -> count dispensed
    message: str


@dataclass
class DepositResult:
    success: bool
    total_added: int
    breakdown: dict[Denomination, int]  # denom -> count deposited
    message: str


# =============================================================================
# STATE PATTERN — ATM lifecycle: Idle → CardInserted → PinVerified → (transaction) → Idle
# =============================================================================

class ATMState(ABC):
    """Base for ATM states. Each state allows different operations.

    WHY DO WE NEED THIS?
    Which operations are legal depends entirely on where the ATM is in its
    lifecycle: you cannot withdraw before entering a PIN, or insert a card while
    one is already in. The naive build tracks a `self.status` string and opens
    every single method with `if status == "idle": ... elif ...` — so adding one
    state means editing EVERY method, and any branch you forget silently permits
    an illegal operation (withdrawing without authentication).

    The State pattern inverts that. Notice the defaults below: the base rejects
    every operation with "Invalid in current state", and each concrete state
    overrides ONLY the operations it actually permits. Illegal transitions become
    impossible by construction rather than by remembering to guard them, and a
    new state is one new subclass — the ATM core never changes (OCP).
    """

    @abstractmethod
    def name(self) -> str:
        pass

    def insert_card(self, atm: "ATM") -> str:
        return "Invalid in current state"

    def enter_pin(self, atm: "ATM", pin: str) -> str:
        return "Invalid in current state"

    def withdraw(self, atm: "ATM", amount: int) -> WithdrawResult:
        return WithdrawResult(False, amount, {}, "Invalid in current state")

    def deposit(self, atm: "ATM", breakdown: dict[Denomination, int]) -> DepositResult:
        return DepositResult(False, 0, {}, "Invalid in current state")

    def eject_card(self, atm: "ATM") -> str:
        return "Invalid in current state"


class IdleState(ATMState):
    def name(self) -> str:
        return "Idle"

    def insert_card(self, atm: "ATM") -> str:
        atm._set_state(CardInsertedState())
        return "Card inserted. Enter PIN."

    def eject_card(self, atm: "ATM") -> str:
        return "No card to eject."


class CardInsertedState(ATMState):
    def name(self) -> str:
        return "CardInserted"

    def enter_pin(self, atm: "ATM", pin: str) -> str:
        if pin == atm._expected_pin:
            atm._set_state(PinVerifiedState())
            return "PIN accepted. You may withdraw or deposit."
        return "Invalid PIN."

    def eject_card(self, atm: "ATM") -> str:
        atm._set_state(IdleState())
        return "Card ejected."


class PinVerifiedState(ATMState):
    def name(self) -> str:
        return "PinVerified"

    def withdraw(self, atm: "ATM", amount: int) -> WithdrawResult:
        return atm._do_withdraw(amount)

    def deposit(self, atm: "ATM", breakdown: dict[Denomination, int]) -> DepositResult:
        return atm._do_deposit(breakdown)

    def eject_card(self, atm: "ATM") -> str:
        atm._set_state(IdleState())
        return "Card ejected. Thank you."


class ATM:
    """
    ATM with multi-denomination cash inventory and State pattern for lifecycle.
    Lifecycle: Idle -> (insert_card) -> CardInserted -> (enter_pin) -> PinVerified -> (withdraw/deposit) -> (eject_card) -> Idle.
    Only PinVerified state allows withdraw/deposit.
    """

    def __init__(self, initial_inventory: Optional[CashInventory] = None, expected_pin: str = "1234"):
        self._inventory = initial_inventory or CashInventory()
        self._expected_pin = expected_pin
        self._state: ATMState = IdleState()

    def _set_state(self, state: ATMState) -> None:
        self._state = state

    @property
    def state(self) -> ATMState:
        return self._state

    @property
    def inventory(self) -> CashInventory:
        return self._inventory

    def get_available_balance(self) -> int:
        return self._inventory.total_value()

    def insert_card(self) -> str:
        return self._state.insert_card(self)

    def enter_pin(self, pin: str) -> str:
        return self._state.enter_pin(self, pin)

    def withdraw(self, amount: int) -> WithdrawResult:
        return self._state.withdraw(self, amount)

    def deposit(self, breakdown: dict[Denomination, int]) -> DepositResult:
        return self._state.deposit(self, breakdown)

    def eject_card(self) -> str:
        return self._state.eject_card(self)

    def _do_withdraw(self, amount: int) -> WithdrawResult:
        """Internal: perform withdraw (called only from PinVerified state)."""
        if amount <= 0:
            return WithdrawResult(False, amount, {}, "Amount must be positive")
        if amount > self._inventory.total_value():
            return WithdrawResult(
                False, amount, {},
                f"Insufficient ATM balance. Available: {self._inventory.total_value()}"
            )
        # Greedy: try to form amount using largest denominations first
        sorted_denoms = sorted(Denomination, key=lambda d: d.value, reverse=True)
        needed: dict[Denomination, int] = {}
        remaining = amount
        for d in sorted_denoms:
            available = self._inventory.get(d)
            if available <= 0 or d.value > remaining:
                continue
            count = min(available, remaining // d.value)
            if count > 0:
                needed[d] = count
                remaining -= count * d.value
        if remaining != 0:
            return WithdrawResult(
                False, amount, {},
                f"Cannot dispense exact amount: cannot form {remaining} with available denominations"
            )
        # Deduct from inventory
        for d, count in needed.items():
            self._inventory.deduct(d, count)
        return WithdrawResult(
            True, amount, needed,
            f"Dispensed {amount}: {self._format_breakdown(needed)}"
        )

    def _do_deposit(self, breakdown: dict[Denomination, int]) -> DepositResult:
        """Internal: perform deposit (called only from PinVerified state)."""
        if not breakdown:
            return DepositResult(False, 0, {}, "No currency to deposit")
        for d, count in breakdown.items():
            if count < 0:
                return DepositResult(False, 0, {}, f"Invalid count for {d.name}: {count}")
        total = sum(d.value * c for d, c in breakdown.items())
        for d, count in breakdown.items():
            self._inventory.add(d, count)
        return DepositResult(
            True, total, breakdown,
            f"Deposited {total}: {self._format_breakdown(breakdown)}"
        )

    def withdraw_unsafe(self, amount: int) -> WithdrawResult:
        """Bypass state (e.g. for admin or tests). Prefer withdraw() in normal flow."""
        return self._do_withdraw(amount)

    def deposit_unsafe(self, breakdown: dict[Denomination, int]) -> DepositResult:
        """Bypass state (e.g. for admin or tests). Prefer deposit() in normal flow."""
        return self._do_deposit(breakdown)

    @staticmethod
    def _format_breakdown(b: dict[Denomination, int]) -> str:
        parts = [f"{d.name}={c}" for d, c in sorted(b.items(), key=lambda x: -x[0].value) if c > 0]
        return ", ".join(parts)


# DESIGN PATTERNS: State (ATMState), Value objects, Encapsulation (CashInventory)

if __name__ == "__main__":
    inv = CashInventory()
    inv.set(Denomination.NOTE_500, 20)
    inv.set(Denomination.NOTE_200, 30)
    inv.set(Denomination.NOTE_100, 50)
    inv.set(Denomination.NOTE_50, 20)
    inv.set(Denomination.NOTE_20, 30)
    inv.set(Denomination.NOTE_10, 40)
    inv.set(Denomination.COIN_5, 50)
    inv.set(Denomination.COIN_2, 50)
    inv.set(Denomination.COIN_1, 100)

    atm = ATM(inv, expected_pin="1234")
    print("=== ATM LLD Demo (with State pattern) ===\n")
    print(f"State: {atm.state.name()}, Balance: {atm.get_available_balance()}")

    # Try withdraw before PIN -> rejected
    r = atm.withdraw(100)
    print(f"\nWithdraw 100 (before PIN): success={r.success}, msg={r.message}")

    # Insert card -> enter PIN -> withdraw
    print(f"\n{atm.insert_card()}")
    print(f"State: {atm.state.name()}")
    print(f"Enter wrong PIN: {atm.enter_pin('0000')}")
    print(f"Enter correct PIN: {atm.enter_pin('1234')}")
    print(f"State: {atm.state.name()}")

    r = atm.withdraw(2350)
    print(f"\nWithdraw 2350: success={r.success}")
    print(f"  {r.message}")
    if r.breakdown:
        for d, c in sorted(r.breakdown.items(), key=lambda x: -x[0].value):
            print(f"    {d.name}: {c} x {d.value} = {c * d.value}")

    dep = atm.deposit({Denomination.NOTE_100: 5, Denomination.NOTE_50: 2})
    print(f"\nDeposit: success={dep.success}, total_added={dep.total_added}")

    print(f"\n{atm.eject_card()}")
    print(f"State: {atm.state.name()}")
    print(f"Final balance: {atm.get_available_balance()}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- State: model the Idle -> CardInserted ->
#   PinVerified lifecycle as state objects
#   https://refactoring.guru/design-patterns/state
# - SourceMaking -- State: replacing invalid-in-current-state checks
#   with per-state behavior
#   https://sourcemaking.com/design_patterns/state
# =============================================================================
