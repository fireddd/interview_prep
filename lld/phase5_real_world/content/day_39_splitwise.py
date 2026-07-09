"""
=============================================================================
PROBLEM 5: Splitwise (Expense Sharing) — Design Guide
=============================================================================

=============================================================================
REQUIREMENTS
=============================================================================

Functional:
  - Users can add expenses
  - Split types: Equal, Exact amount, Percentage
  - Track balances between users
  - Simplify debts (minimize transactions)
  - Show who owes whom and how much

Non-Functional:
  - Accurate floating-point handling
  - Extensible split strategies

=============================================================================
KEY CLASSES
=============================================================================

  SplitwiseApp (Facade)
    ├── User → id, name, email
    ├── Expense → payer, participants, amount, split_type
    ├── SplitStrategy (Strategy) → Equal, Exact, Percent
    ├── BalanceSheet → tracks all debts
    └── DebtSimplifier → minimize transactions
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from collections import defaultdict
from typing import Optional


@dataclass
class User:
    user_id: str
    name: str
    email: str = ""


# --- Split Strategies ---

class SplitStrategy(ABC):
    """
    WHY DO WE NEED THIS?
    How an expense divides is the varying part of this system — equal today,
    exact amounts and percentages now, shares/adjustments later. The naive build
    puts `if split_type == "equal": ... elif "exact": ...` inside Expense, so
    every new split type edits the one function all the others depend on. Worse,
    each split has its OWN validation and rounding rules — percentages must sum
    to 100, exact amounts must sum to the total, equal splits must park the
    leftover cent somewhere — and in an if-ladder those rules pile into a single
    branchy method. Behind this interface each rule set lives with the strategy
    that owns it, and the app just calls calculate_shares(...) and gets back
    {user_id: amount_owed}. The three implementations below are exactly that.
    """

    @abstractmethod
    def calculate_shares(self, amount: float, participants: list[User],
                        split_data: dict = None) -> dict[str, float]:
        """Returns {user_id: amount_owed}."""
        pass


class EqualSplit(SplitStrategy):
    def calculate_shares(self, amount, participants, split_data=None):
        share = round(amount / len(participants), 2)
        shares = {p.user_id: share for p in participants}
        # Handle rounding remainder
        diff = round(amount - sum(shares.values()), 2)
        if diff != 0:
            first_id = participants[0].user_id
            shares[first_id] = round(shares[first_id] + diff, 2)
        return shares


class ExactSplit(SplitStrategy):
    def calculate_shares(self, amount, participants, split_data=None):
        if not split_data:
            raise ValueError("ExactSplit requires split_data with exact amounts")
        total = sum(split_data.values())
        if abs(total - amount) > 0.01:
            raise ValueError(f"Exact amounts ({total}) don't match expense ({amount})")
        return dict(split_data)


class PercentSplit(SplitStrategy):
    def calculate_shares(self, amount, participants, split_data=None):
        if not split_data:
            raise ValueError("PercentSplit requires split_data with percentages")
        total_pct = sum(split_data.values())
        if abs(total_pct - 100) > 0.01:
            raise ValueError(f"Percentages ({total_pct}%) don't add up to 100%")
        return {uid: round(amount * pct / 100, 2) for uid, pct in split_data.items()}


# --- Expense ---

@dataclass
class Expense:
    expense_id: str
    description: str
    amount: float
    payer_id: str
    shares: dict[str, float] = field(default_factory=dict)


# --- Balance Sheet ---

class BalanceSheet:
    """Tracks net balances between users."""
    def __init__(self):
        self._balances: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    def add_expense(self, expense: Expense):
        for user_id, amount in expense.shares.items():
            if user_id != expense.payer_id:
                self._balances[user_id][expense.payer_id] += amount
                self._balances[expense.payer_id][user_id] -= amount

    def get_balance(self, user_id: str) -> dict[str, float]:
        """Returns {other_user_id: amount} — positive = user owes them."""
        return {
            uid: round(amt, 2)
            for uid, amt in self._balances.get(user_id, {}).items()
            if round(amt, 2) != 0
        }

    def get_simplified_debts(self) -> list[tuple[str, str, float]]:
        """Returns minimal list of (debtor, creditor, amount) to settle all debts."""
        net = defaultdict(float)
        for user, debts in self._balances.items():
            for other, amount in debts.items():
                if amount > 0:
                    net[user] -= amount
                    net[other] += amount

        # Remove zero balances
        net = {k: round(v, 2) for k, v in net.items() if round(v, 2) != 0}

        creditors = sorted([(uid, amt) for uid, amt in net.items() if amt > 0],
                           key=lambda x: -x[1])
        debtors = sorted([(uid, -amt) for uid, amt in net.items() if amt < 0],
                         key=lambda x: -x[1])

        result = []
        ci, di = 0, 0
        while ci < len(creditors) and di < len(debtors):
            creditor_id, credit = creditors[ci]
            debtor_id, debt = debtors[di]
            settle = min(credit, debt)
            result.append((debtor_id, creditor_id, round(settle, 2)))
            creditors[ci] = (creditor_id, credit - settle)
            debtors[di] = (debtor_id, debt - settle)
            if creditors[ci][1] < 0.01:
                ci += 1
            if debtors[di][1] < 0.01:
                di += 1

        return result


# --- Splitwise App Facade ---

class SplitwiseApp:
    def __init__(self):
        self._users: dict[str, User] = {}
        self._expenses: list[Expense] = []
        self._balance_sheet = BalanceSheet()
        self._strategies = {
            "equal": EqualSplit(),
            "exact": ExactSplit(),
            "percent": PercentSplit(),
        }
        self._expense_counter = 0

    def add_user(self, user_id: str, name: str, email: str = "") -> User:
        user = User(user_id, name, email)
        self._users[user_id] = user
        return user

    def add_expense(self, payer_id: str, amount: float, participant_ids: list[str],
                    description: str = "", split_type: str = "equal",
                    split_data: dict = None) -> Expense:
        participants = [self._users[uid] for uid in participant_ids]
        strategy = self._strategies[split_type]
        shares = strategy.calculate_shares(amount, participants, split_data)

        self._expense_counter += 1
        expense = Expense(
            expense_id=f"E-{self._expense_counter:04d}",
            description=description,
            amount=amount,
            payer_id=payer_id,
            shares=shares,
        )
        self._expenses.append(expense)
        self._balance_sheet.add_expense(expense)
        return expense

    def get_balance(self, user_id: str) -> dict[str, float]:
        return self._balance_sheet.get_balance(user_id)

    def get_simplified_debts(self) -> list[tuple[str, str, float]]:
        return self._balance_sheet.get_simplified_debts()

    def show_balances(self):
        print("\n  Balances:")
        for uid, user in self._users.items():
            balances = self.get_balance(uid)
            for other_id, amount in balances.items():
                other = self._users[other_id]
                if amount > 0:
                    print(f"    {user.name} owes {other.name}: ${amount:.2f}")


"""
=============================================================================
DESIGN PATTERNS USED
=============================================================================

  Strategy   → SplitStrategy (Equal, Exact, Percent)
  Facade     → SplitwiseApp
  Observer   → notify on new expense
  Repository → balance tracking
"""

if __name__ == "__main__":
    app = SplitwiseApp()

    app.add_user("alice", "Alice")
    app.add_user("bob", "Bob")
    app.add_user("charlie", "Charlie")

    print("=== Add Expenses ===")
    e1 = app.add_expense("alice", 300, ["alice", "bob", "charlie"],
                         "Dinner", "equal")
    print(f"  {e1.description}: ${e1.amount} paid by Alice → shares: {e1.shares}")

    e2 = app.add_expense("bob", 120, ["alice", "bob"],
                         "Movie", "equal")
    print(f"  {e2.description}: ${e2.amount} paid by Bob → shares: {e2.shares}")

    e3 = app.add_expense("charlie", 90, ["alice", "bob", "charlie"],
                         "Groceries", "percent",
                         split_data={"alice": 50, "bob": 30, "charlie": 20})
    print(f"  {e3.description}: ${e3.amount} paid by Charlie → shares: {e3.shares}")

    app.show_balances()

    print("\n  Simplified Debts:")
    for debtor, creditor, amount in app.get_simplified_debts():
        d = app._users[debtor].name
        c = app._users[creditor].name
        print(f"    {d} pays {c}: ${amount:.2f}")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Strategy: equal / exact / percent split as
#   interchangeable algorithms
#   https://refactoring.guru/design-patterns/strategy
# - SourceMaking -- Strategy: choosing a split algorithm at runtime
#   https://sourcemaking.com/design_patterns/strategy
# =============================================================================
