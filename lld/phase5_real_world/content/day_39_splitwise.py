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
  - Simplify debts (FEWER transactions via a greedy heuristic — see the deep
    dive on get_simplified_debts; this reduces transactions but does NOT
    provably minimize them)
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
    └── DebtSimplifier → greedy min-cash-flow (FEWER, not provably fewest)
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
        """Greedy debt simplification (min-cash-flow). Returns a SHORT list of
        (debtor, creditor, amount) that settles everyone — FEWER transfers than
        paying each pairwise IOU, but NOT a proven minimum. Read the walkthrough.

        =====================================================================
        WHY WE NEED THIS (the problem it solves)
        =====================================================================
        BalanceSheet stores debts pairwise: Alice owes Bob $10, Bob owes
        Charlie $10, Charlie owes Alice $10. Settling those literally is THREE
        transfers — yet everyone is square already (each owes and is owed $10),
        so ZERO transfers are actually needed. Pairwise IOUs pile up cycles and
        back-and-forth edges that cancel. We want the smallest set of real
        cash transfers that leaves every balance at zero.

        =====================================================================
        HOW IT WORKS — two steps (net, then match extremes)
        =====================================================================
        STEP 1 — NET each person to a SINGLE number.
          Collapse the whole pairwise graph into one balance per person:
          net[p] = (total p is owed) - (total p owes).
          Positive net = a CREDITOR (the group owes them money).
          Negative net = a DEBTOR (they owe the group).
          The nets always sum to 0 (every dollar owed is a dollar owned).
          After netting, WHO originally owed whom is irrelevant — a debtor can
          pay ANY creditor and the books still balance. That freedom is exactly
          what lets us drop the redundant edges. In the cycle above every net
          is 0, so the list comes back empty: zero transfers.

        STEP 2 — repeatedly MATCH the biggest creditor with the biggest debtor.
          Put creditors and debtors in two lists sorted by size (done below via
          `sorted(..., key=lambda x: -x[1])`). Take the largest creditor C and
          the largest debtor D; transfer settle = min(C_credit, D_debt).
          That single transfer ZEROES at least one of them (whichever was
          smaller), so each step removes a person from consideration. Advance
          past whoever hit ~0 and repeat. With k people who have a non-zero
          net, at most k-1 transfers settle everyone (each transfer retires one
          node, and the last two zero out together).

          Worked example — nets after step 1:
            Alice -30, Bob +50, Charlie -20 (Bob is owed 50; Alice/Charlie owe).
            biggest creditor Bob(50) vs biggest debtor Alice(30):
              Alice pays Bob 30  -> Alice done, Bob still +20
            biggest creditor Bob(20) vs biggest debtor Charlie(20):
              Charlie pays Bob 20 -> both done.
            => 2 transfers for 3 people. Paying raw pairwise IOUs could have
               been more.

        =====================================================================
        THE GOTCHA — this is a HEURISTIC, not a minimum (say this out loud)
        =====================================================================
        Greedy "match the extremes" reliably gives FEW transactions, but it is
        NOT guaranteed to give the FEWEST. Finding the provably minimum number
        of transfers is NP-hard: it is the "optimal debt settlement" problem,
        equivalent to partitioning the members into the largest possible number
        of zero-sum groups (each group settles internally with size-1 transfers)
        — a SUBSET-SUM / partition flavored search. Greedy can miss a lucky
        partition that a subset-sum solver would find.

          Counterexample where greedy is strictly suboptimal (verify by hand):
            nets: [+4, +3, -1, -3, -3]  (sum 0, five people).
            OPTIMAL = 3 transfers. There is a hidden partition into two
            zero-sum groups: {+4, -1, -3} and {+3, -3}. The first settles with
            2 transfers (the -1 and the -3 each pay the +4), the second with 1
            transfer — 3 total.
            GREEDY = 4 transfers. It grabs the extremes: +4 vs -3 (pay 3,
            leaves +1); +1 vs -3 (pay 1, leaves -2); +3 vs -2 (pay 2, leaves
            +1); +1 vs -1 (pay 1). Four transfers — it never "sees" the clean
            {+4,-1,-3} grouping, because matching the biggest debtor first
            split the +4 across two creditors.

          The minimum number of transfers = (people with non-zero net) minus
          (the MAXIMUM number of zero-sum subsets you can partition them into).
          Finding that maximum partition is the NP-hard part: it needs an
          exponential subset-sum search (or DP over 2^k bitmasks of the k
          non-zero people). Production apps (Splitwise included) ship this same
          greedy heuristic: O(k log k), transfers usually within one of optimal,
          and trivial to reason about.

        So: correct (everyone ends at zero), usually near-minimal, provably
        optimal ONLY on the easy inputs — NOT in general.

        =====================================================================
        MENTAL MODEL
        =====================================================================
        Netting turns a tangled multigraph of IOUs into one balance per person;
        then each greedy transfer is a "cancel the two most extreme balances"
        move that retires at least one person. Minimizing transfers exactly is
        the hard part we deliberately don't pay for.
        """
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
