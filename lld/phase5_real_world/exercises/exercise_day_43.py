"""
Phase 5, Problem 9: ATM Cash Dispenser
Key Patterns: State (ATM lifecycle), Value objects (CashInventory)

Design the cash-dispensing core of an ATM that:
- Holds notes in denominations (2000/500/200/100) tracked as counts
- Withdraws an amount by dispensing the FEWEST notes (greedy, largest first)
- Fails cleanly (without touching inventory) if it cannot form the exact amount
- Deposits notes back into inventory

============================================================================
QUIZ
============================================================================
Q1: To dispense the fewest notes for an amount, which note do you try first?
    A) Smallest    B) Largest that fits and is in stock    C) Random    D) 100 always

Q2: The ATM has only 500 and 200 notes. A user asks for 300. What happens?
    A) Dispense 200 + 100    B) Fail: 300 cannot be formed from {500,200}
    C) Dispense 500 and owe change    D) Dispense one 200 and round

Q3: Why compute the full breakdown BEFORE deducting from inventory?
    A) Speed    B) So a failure leaves inventory unchanged (atomicity)
    C) To use less memory    D) No reason

Q4: Why represent money as integers (whole rupees), not floats?
    A) Floats are slower    B) To avoid floating-point rounding errors on money
    C) Integers use less RAM    D) It doesn't matter

Answers: Q1-B, Q2-B, Q3-B, Q4-B

============================================================================
YOUR TASK
============================================================================
Implement the methods marked `# --- YOUR CODE HERE ---`:
  1) ATM.withdraw(amount) -> WithdrawResult   (greedy, atomic, exact-or-fail)
  2) ATM.deposit(breakdown) -> total added, updating inventory

Reference solution shown below each stub. `tests()` validates behaviour.
"""

from dataclasses import dataclass
from enum import Enum


class Denomination(Enum):
    NOTE_2000 = 2000
    NOTE_500 = 500
    NOTE_200 = 200
    NOTE_100 = 100


@dataclass
class WithdrawResult:
    success: bool
    amount: int
    breakdown: dict   # Denomination -> count dispensed
    message: str


# ============================================================================
# REFERENCE SOLUTION
# ============================================================================

class ATM:
    def __init__(self, inventory: dict):
        self._inv = {d: 0 for d in Denomination}
        for d, n in inventory.items():
            self._inv[d] += n

    def total_cash(self) -> int:
        return sum(d.value * n for d, n in self._inv.items())

    def count(self, d: Denomination) -> int:
        return self._inv[d]

    def withdraw(self, amount: int) -> WithdrawResult:
        """Dispense `amount` using the fewest notes; exact-or-fail; atomic."""
        # --- YOUR CODE HERE ---
        if amount <= 0:
            return WithdrawResult(False, amount, {}, "Amount must be positive")
        if amount > self.total_cash():
            return WithdrawResult(False, amount, {}, "Insufficient ATM balance")
        needed: dict = {}
        remaining = amount
        for d in sorted(Denomination, key=lambda x: x.value, reverse=True):
            if remaining <= 0:
                break
            use = min(self._inv[d], remaining // d.value)
            if use > 0:
                needed[d] = use
                remaining -= use * d.value
        if remaining != 0:
            return WithdrawResult(False, amount, {},
                                  f"Cannot dispense exact amount (short {remaining})")
        for d, n in needed.items():
            self._inv[d] -= n
        return WithdrawResult(True, amount, needed, f"Dispensed {amount}")

    def deposit(self, breakdown: dict) -> int:
        """Add notes to inventory; return total value deposited."""
        # --- YOUR CODE HERE ---
        for d, n in breakdown.items():
            if n < 0:
                raise ValueError(f"Negative count for {d.name}")
        total = sum(d.value * n for d, n in breakdown.items())
        for d, n in breakdown.items():
            self._inv[d] += n
        return total


# ============================================================================
# TESTS
# ============================================================================

def tests() -> None:
    atm = ATM({
        Denomination.NOTE_2000: 2,
        Denomination.NOTE_500: 5,
        Denomination.NOTE_100: 10,
    })
    start = atm.total_cash()   # 2*2000 + 5*500 + 10*100 = 7500

    # Greedy fewest-notes: 2700 = 2000 + 500 + 2*100.
    r = atm.withdraw(2700)
    assert r.success
    assert r.breakdown == {Denomination.NOTE_2000: 1, Denomination.NOTE_500: 1,
                           Denomination.NOTE_100: 2}
    assert atm.total_cash() == start - 2700

    # Cannot form 50 from available notes -> fail, inventory unchanged.
    before = atm.total_cash()
    r = atm.withdraw(50)
    assert not r.success and atm.total_cash() == before

    # More than balance -> fail.
    assert not atm.withdraw(999999).success

    # Deposit adds to inventory.
    added = atm.deposit({Denomination.NOTE_500: 3})
    assert added == 1500
    assert atm.count(Denomination.NOTE_500) == 4 + 3   # 5 -1 used +3

    print("All tests passed.")


if __name__ == "__main__":
    print("=== Exercise: ATM Cash Dispenser ===\n")
    tests()
