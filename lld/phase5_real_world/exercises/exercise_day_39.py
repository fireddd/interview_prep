"""
Phase 5, Problem 5: Splitwise (Expense Sharing)
Key Patterns: Strategy, Observer, Facade

Design an expense splitting system that:
- Users can add expenses
- Multiple split strategies: equal, exact, percentage
- Tracks balances between users
- Notifies users of new expenses
"""

# ============================================================================
# SOLUTION
# ============================================================================
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from collections import defaultdict
from typing import Protocol


@dataclass
class User:
    user_id: str
    name: str
    email: str
    notifications: list = field(default_factory=list)

    def notify(self, message):
        self.notifications.append(message)
        print(f"  [Notify] {self.name}: {message}")


class SplitStrategy(ABC):
    @abstractmethod
    def split(self, amount, paid_by, participants, split_details=None):
        pass


class EqualSplit(SplitStrategy):
    def split(self, amount, paid_by, participants, split_details=None):
        share = amount / len(participants)
        splits = {}
        for user in participants:
            if user != paid_by:
                splits[user] = share
        return splits


class ExactSplit(SplitStrategy):
    def split(self, amount, paid_by, participants, split_details=None):
        if not split_details or abs(sum(split_details.values()) - amount) > 0.01:
            raise ValueError("Exact amounts must sum to total")
        splits = {}
        for user, exact_amount in split_details.items():
            if user != paid_by:
                splits[user] = exact_amount
        return splits


class PercentageSplit(SplitStrategy):
    def split(self, amount, paid_by, participants, split_details=None):
        if not split_details or abs(sum(split_details.values()) - 100) > 0.01:
            raise ValueError("Percentages must sum to 100")
        splits = {}
        for user, pct in split_details.items():
            if user != paid_by:
                splits[user] = amount * pct / 100
        return splits


STRATEGIES = {
    "equal": EqualSplit(),
    "exact": ExactSplit(),
    "percentage": PercentageSplit(),
}


@dataclass
class Expense:
    expense_id: str
    description: str
    amount: float
    paid_by: str
    splits: dict


class Splitwise:
    def __init__(self):
        self._users = {}
        self._expenses = []
        self._balances = defaultdict(lambda: defaultdict(float))
        self._expense_counter = 0

    def add_user(self, user_id, name, email):
        user = User(user_id, name, email)
        self._users[user_id] = user
        return user

    def add_expense(self, description, amount, paid_by, participants, strategy="equal", split_details=None):
        splitter = STRATEGIES.get(strategy)
        if not splitter:
            raise ValueError(f"Unknown strategy: {strategy}")

        splits = splitter.split(amount, paid_by, participants, split_details)

        self._expense_counter += 1
        expense = Expense(
            expense_id=f"EXP-{self._expense_counter:04d}",
            description=description,
            amount=amount,
            paid_by=paid_by,
            splits=splits,
        )
        self._expenses.append(expense)

        for user_id, owed_amount in splits.items():
            self._balances[user_id][paid_by] += owed_amount
            self._balances[paid_by][user_id] -= owed_amount

        payer = self._users[paid_by]
        for uid in participants:
            if uid != paid_by:
                user = self._users[uid]
                share = splits.get(uid, 0)
                user.notify(f"{payer.name} paid ${amount:.2f} for '{description}'. You owe ${share:.2f}")

        return expense

    def get_balance(self, user_id):
        balances = {}
        for other_id, amount in self._balances[user_id].items():
            if abs(amount) > 0.01:
                balances[self._users[other_id].name] = round(amount, 2)
        return balances

    def simplify_debts(self):
        net = defaultdict(float)
        for user_id in self._users:
            for other_id, amount in self._balances[user_id].items():
                net[user_id] += amount

        debtors = [(uid, amt) for uid, amt in net.items() if amt > 0]
        creditors = [(uid, -amt) for uid, amt in net.items() if amt < 0]

        debtors.sort(key=lambda x: -x[1])
        creditors.sort(key=lambda x: -x[1])

        transactions = []
        i, j = 0, 0
        while i < len(debtors) and j < len(creditors):
            debtor_id, debt = debtors[i]
            creditor_id, credit = creditors[j]
            amount = min(debt, credit)
            if amount > 0.01:
                transactions.append((debtor_id, creditor_id, round(amount, 2)))
            debtors[i] = (debtor_id, debt - amount)
            creditors[j] = (creditor_id, credit - amount)
            if debtors[i][1] < 0.01:
                i += 1
            if creditors[j][1] < 0.01:
                j += 1
        return transactions


def _verify():
    """Self-verifying asserts of Splitwise split/balance logic vs spec."""
    app = Splitwise()
    for uid in ("a", "b", "c"):
        app.add_user(uid, uid.upper(), f"{uid}@x.com")

    # Equal split: payer excluded, others owe equal share; shares sum to
    # the non-payer portion of the total.
    exp = app.add_expense("Dinner", 300, "a", ["a", "b", "c"])
    assert exp.splits == {"b": 100.0, "c": 100.0}, exp.splits
    assert abs(sum(exp.splits.values()) - 200.0) < 1e-9
    # Each non-payer was notified.
    assert len(app._users["b"].notifications) == 1

    # Balances are antisymmetric: b owes a 100, a is owed 100 by b.
    assert app._balances["b"]["a"] == 100.0
    assert app._balances["a"]["b"] == -100.0
    assert app.get_balance("b") == {"A": 100.0}
    assert app.get_balance("a") == {"B": -100.0, "C": -100.0}

    # Percentage split: b pays; a owes 40% (=80), c owes 60% (=120) of 200.
    app.add_expense("Trip", 200, "b", ["a", "b", "c"],
                    strategy="percentage", split_details={"a": 40, "b": 0, "c": 60})
    # a's ledger toward b: -100 from dinner (b owed a) + 80 now owed to b = -20.
    assert abs(app._balances["a"]["b"] - (-100.0 + 80.0)) < 1e-9, app._balances["a"]["b"]

    # Exact split must sum to the total, else ValueError.
    try:
        app.add_expense("Bad", 100, "a", ["a", "b"],
                        strategy="exact", split_details={"b": 40})
        raise AssertionError("expected ValueError: exact split must sum to total")
    except ValueError:
        pass
    # Percentages must sum to 100.
    try:
        app.add_expense("Bad2", 100, "a", ["a", "b"],
                        strategy="percentage", split_details={"b": 40})
        raise AssertionError("expected ValueError: percentages must sum to 100")
    except ValueError:
        pass
    # Unknown strategy rejected.
    try:
        app.add_expense("Bad3", 10, "a", ["a", "b"], strategy="nope")
        raise AssertionError("expected ValueError: unknown strategy")
    except ValueError:
        pass

    # Debt simplification conserves money: total settled == total owed,
    # and each transaction is positive.
    app2 = Splitwise()
    for uid in ("x", "y", "z"):
        app2.add_user(uid, uid.upper(), f"{uid}@x.com")
    app2.add_expense("A", 90, "x", ["x", "y", "z"])   # y,z each owe x 30
    txns = app2.simplify_debts()
    total_settled = sum(amt for _d, _c, amt in txns)
    assert abs(total_settled - 60.0) < 1e-6, txns
    assert all(amt > 0 for _d, _c, amt in txns)
    # Everyone pays the single creditor x.
    assert all(cred == "x" for _d, cred, _a in txns)


if __name__ == "__main__":
    print("=== Splitwise System ===\n")
    app = Splitwise()

    app.add_user("alice", "Alice", "alice@email.com")
    app.add_user("bob", "Bob", "bob@email.com")
    app.add_user("charlie", "Charlie", "charlie@email.com")

    print("Expense 1: Dinner (equal split)")
    app.add_expense("Dinner", 300, "alice", ["alice", "bob", "charlie"])

    print("\nExpense 2: Taxi (exact split)")
    app.add_expense("Taxi", 100, "bob", ["alice", "bob", "charlie"],
                     strategy="exact", split_details={"alice": 30, "bob": 40, "charlie": 30})

    print("\nExpense 3: Hotel (percentage split)")
    app.add_expense("Hotel", 500, "charlie", ["alice", "bob", "charlie"],
                     strategy="percentage", split_details={"alice": 40, "bob": 30, "charlie": 30})

    print("\n--- Balances ---")
    for uid in ["alice", "bob", "charlie"]:
        print(f"  {app._users[uid].name}: {app.get_balance(uid)}")

    print("\n--- Simplified Debts ---")
    for debtor, creditor, amount in app.simplify_debts():
        print(f"  {app._users[debtor].name} pays {app._users[creditor].name}: ${amount:.2f}")

    _verify()
    print("[OK] exercise_day_39.py verification passed")
