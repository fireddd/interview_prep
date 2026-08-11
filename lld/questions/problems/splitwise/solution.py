"""
Splitwise — expense splitting, a pairwise balance graph, and debt simplification.

Central abstraction: the `BalanceGraph`, a directed multigraph of who owes whom that every
expense adds edges to. How an expense divides is a `SplitStrategy` (equal, exact, percentage,
shares); how the graph collapses into a settlement plan is a `DebtSimplifier`, with a greedy
net-and-match implementation that guarantees at most n-1 transfers. Money is integer minor units,
and every split allocates leftover cents deterministically so the parts always sum to the whole.
"""

from __future__ import annotations

import heapq
import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Mapping, Sequence

# Errors
# -----------------------------------------------------------------------------


class SplitError(Exception):
    """Base for every failure raised by this module."""


class UnknownMemberError(SplitError):
    """Someone in the expense is not in the group."""


class InvalidSplitError(SplitError):
    """The split does not add up: wrong total, bad weights, or nobody to split with."""


class CurrencyMismatchError(SplitError):
    """Arithmetic across two different currencies."""


class SelfSettlementError(SplitError):
    """A member tried to pay themselves."""


# Money — integer minor units, never float
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Money:
    """Exact amount. `minor` is cents; 3333 USD-minor is $33.33."""

    minor: int
    currency: str = "USD"

    def __post_init__(self) -> None:
        if isinstance(self.minor, bool) or not isinstance(self.minor, int):
            raise TypeError("Money.minor must be an int in minor units, never a float")

    def _same(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(f"{self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor + other.minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor - other.minor, self.currency)

    @property
    def is_positive(self) -> bool:
        return self.minor > 0

    def __str__(self) -> str:
        sign = "-" if self.minor < 0 else ""
        whole, frac = divmod(abs(self.minor), 100)
        return f"{sign}{whole}.{frac:02d} {self.currency}"

    def __format__(self, spec: str) -> str:
        return format(str(self), spec)


def allocate(amount: Money, weights: Mapping[str, int]) -> dict[str, Money]:
    """Split `amount` in proportion to integer weights, losing not one cent.

    Integer division leaves a remainder of at most len(weights)-1 minor units. Those go to the
    participants with the largest fractional part, ties broken by name so the answer is stable
    across runs and machines. This is the largest-remainder method, and it is the only part of
    expense splitting that is genuinely fiddly.
    """
    total = sum(weights.values())
    if total <= 0 or any(w < 0 for w in weights.values()):
        raise InvalidSplitError(f"weights must be non-negative and sum above zero, got {weights}")
    base = {who: amount.minor * w // total for who, w in weights.items()}
    remainder = amount.minor - sum(base.values())
    order = sorted(weights, key=lambda who: (-((amount.minor * weights[who]) % total), who))
    for who in order[:remainder]:
        base[who] += 1
    return {who: Money(minor, amount.currency) for who, minor in base.items()}


# Split strategies — the first extensibility seam
# -----------------------------------------------------------------------------


class SplitStrategy(ABC):
    """How one expense divides among its participants. New split type = new subclass."""

    @abstractmethod
    def divide(self, amount: Money, participants: Sequence[str]) -> dict[str, Money]:
        """Return each participant's share. Must sum to exactly `amount`."""

    def validate(self, shares: Mapping[str, Money], amount: Money) -> dict[str, Money]:
        total = sum(share.minor for share in shares.values())
        if total != amount.minor:
            raise InvalidSplitError(f"shares total {total} but the expense is {amount.minor}")
        return dict(shares)


class EqualSplit(SplitStrategy):
    """Everyone pays the same, give or take the odd cent."""

    def divide(self, amount: Money, participants: Sequence[str]) -> dict[str, Money]:
        if not participants:
            raise InvalidSplitError("an expense needs at least one participant")
        return self.validate(allocate(amount, {who: 1 for who in participants}), amount)


@dataclass(frozen=True, slots=True)
class ExactSplit(SplitStrategy):
    """Caller states each share in cents. Refused unless they sum to the total."""

    shares: Mapping[str, Money]

    def divide(self, amount: Money, participants: Sequence[str]) -> dict[str, Money]:
        if set(self.shares) != set(participants):
            raise InvalidSplitError("exact shares must cover exactly the participants")
        return self.validate(self.shares, amount)


@dataclass(frozen=True, slots=True)
class PercentageSplit(SplitStrategy):
    """Basis points per participant, so 33.33% is 3333 and there is no float anywhere."""

    basis_points: Mapping[str, int]

    def divide(self, amount: Money, participants: Sequence[str]) -> dict[str, Money]:
        if set(self.basis_points) != set(participants):
            raise InvalidSplitError("percentages must cover exactly the participants")
        total = sum(self.basis_points.values())
        if total != 10_000:
            whole, frac = divmod(total, 100)
            raise InvalidSplitError(f"percentages sum to {whole}.{frac:02d}%, must be 100%")
        return self.validate(allocate(amount, self.basis_points), amount)


@dataclass(frozen=True, slots=True)
class ShareSplit(SplitStrategy):
    """Relative weights that need not sum to anything in particular: 2 shares to 1."""

    weights: Mapping[str, int]

    def divide(self, amount: Money, participants: Sequence[str]) -> dict[str, Money]:
        if set(self.weights) != set(participants):
            raise InvalidSplitError("share weights must cover exactly the participants")
        return self.validate(allocate(amount, self.weights), amount)


# Expenses and settlements
# -----------------------------------------------------------------------------


class EntryKind(Enum):
    EXPENSE = "expense"
    SETTLEMENT = "settlement"


@dataclass(frozen=True, slots=True)
class Expense:
    """An immutable fact: who paid what, who consumed what, at what time."""

    id: str
    description: str
    amount: Money
    paid_by: Mapping[str, Money]
    owed_by: Mapping[str, Money]
    at: float
    kind: EntryKind = EntryKind.EXPENSE

    def __post_init__(self) -> None:
        paid = sum(m.minor for m in self.paid_by.values())
        owed = sum(m.minor for m in self.owed_by.values())
        if paid != self.amount.minor or owed != self.amount.minor:
            raise InvalidSplitError(
                f"{self.id}: paid {paid} and owed {owed} must both equal {self.amount.minor}"
            )


@dataclass(frozen=True, slots=True)
class Transfer:
    """One line of a settlement plan: `payer` should send `amount` to `payee`."""

    payer: str
    payee: str
    amount: Money

    def __str__(self) -> str:
        return f"{self.payer} pays {self.payee} {self.amount}"


# The balance graph
# -----------------------------------------------------------------------------


class BalanceGraph:
    """Directed debts, stored per unordered pair so a mutual debt nets automatically."""

    def __init__(self, currency: str = "USD") -> None:
        self._currency = currency
        # key is (lo, hi) sorted; value is what `lo` owes `hi`, which may be negative.
        self._edges: dict[tuple[str, str], int] = {}

    def add_debt(self, debtor: str, creditor: str, amount: Money) -> None:
        if debtor == creditor:
            return  # you never owe yourself; this happens whenever a payer is also a participant
        if amount.currency != self._currency:
            raise CurrencyMismatchError(f"{amount.currency} into a {self._currency} group")
        lo, hi = sorted((debtor, creditor))
        signed = amount.minor if debtor == lo else -amount.minor
        new = self._edges.get((lo, hi), 0) + signed
        if new == 0:
            self._edges.pop((lo, hi), None)
        else:
            self._edges[(lo, hi)] = new

    def pairwise(self) -> list[Transfer]:
        """Who owes whom, edge by edge, with each pair netted but nothing else."""
        out = []
        for (lo, hi), signed in sorted(self._edges.items()):
            if signed > 0:
                out.append(Transfer(lo, hi, Money(signed, self._currency)))
            elif signed < 0:
                out.append(Transfer(hi, lo, Money(-signed, self._currency)))
        return out

    def net(self) -> dict[str, Money]:
        """Positive means the group owes them; negative means they owe the group."""
        totals: dict[str, int] = {}
        for (lo, hi), signed in self._edges.items():
            totals[lo] = totals.get(lo, 0) - signed
            totals[hi] = totals.get(hi, 0) + signed
        return {who: Money(m, self._currency) for who, m in sorted(totals.items()) if m}

    @property
    def currency(self) -> str:
        return self._currency


# Debt simplification — the second extensibility seam
# -----------------------------------------------------------------------------


class DebtSimplifier(ABC):
    """Turns a balance graph into a list of transfers that clears it."""

    @abstractmethod
    def plan(self, graph: BalanceGraph) -> list[Transfer]: ...


class PairwiseSettlement(DebtSimplifier):
    """Pay back exactly who you borrowed from. Preserves provenance, maximises transfers."""

    def plan(self, graph: BalanceGraph) -> list[Transfer]:
        return graph.pairwise()


class GreedyNetSimplifier(DebtSimplifier):
    """Net everyone to one number, then repeatedly match the biggest debtor to the biggest
    creditor. Each match zeroes at least one person, so the plan is at most n-1 transfers.

    This is not guaranteed optimal — minimising the transfer count is the NP-hard subset-sum
    style partition problem — but it is optimal whenever no proper subset of members nets to
    zero, which covers essentially every real group.
    """

    def plan(self, graph: BalanceGraph) -> list[Transfer]:
        currency = graph.currency
        debtors: list[tuple[int, str]] = []
        creditors: list[tuple[int, str]] = []
        for who, balance in graph.net().items():
            if balance.minor < 0:
                heapq.heappush(debtors, (balance.minor, who))  # most negative pops first
            elif balance.minor > 0:
                heapq.heappush(creditors, (-balance.minor, who))  # largest credit pops first
        transfers: list[Transfer] = []
        while debtors and creditors:
            owed, debtor = heapq.heappop(debtors)
            due, creditor = heapq.heappop(creditors)
            paid = min(-owed, -due)
            transfers.append(Transfer(debtor, creditor, Money(paid, currency)))
            if -owed > paid:
                heapq.heappush(debtors, (owed + paid, debtor))
            if -due > paid:
                heapq.heappush(creditors, (due + paid, creditor))
        return transfers


# The group
# -----------------------------------------------------------------------------


class Group:
    """A set of members, an append-only expense log, and the balance graph derived from it."""

    def __init__(
        self,
        name: str,
        members: Iterable[str],
        currency: str = "USD",
        clock: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self.name = name
        self._members = set(members)
        self._currency = currency
        self._clock = clock
        self._log: list[Expense] = []
        self._graph = BalanceGraph(currency)
        self._ids = itertools.count(1)
        # Expenses arrive concurrently from every member's phone; the log and the graph must
        # move together or a reader sees a debt with no expense behind it.
        self._lock = threading.RLock()

    @property
    def members(self) -> frozenset[str]:
        return frozenset(self._members)

    def add_member(self, who: str) -> None:
        with self._lock:
            self._members.add(who)

    def _check_members(self, people: Iterable[str]) -> None:
        unknown = set(people) - self._members
        if unknown:
            raise UnknownMemberError(f"not in {self.name}: {sorted(unknown)}")

    def add_expense(
        self,
        description: str,
        amount: Money,
        paid_by: Mapping[str, Money] | str,
        participants: Sequence[str],
        strategy: SplitStrategy,
    ) -> Expense:
        """Record an expense. `paid_by` may be one name or a map for a split cheque."""
        if not amount.is_positive:
            raise InvalidSplitError("an expense must be positive")
        payers = {paid_by: amount} if isinstance(paid_by, str) else dict(paid_by)
        with self._lock:
            self._check_members(list(payers) + list(participants))
            owed = strategy.divide(amount, participants)
            expense = Expense(
                f"exp_{next(self._ids)}", description, amount, payers, owed, self._clock()
            )
            self._log.append(expense)
            self._apply(expense)
            return expense

    def _apply(self, expense: Expense) -> None:
        """Each participant owes the payers, in proportion to what each payer put in."""
        payer_weights = {who: money.minor for who, money in expense.paid_by.items()}
        for participant, share in expense.owed_by.items():
            if not share.is_positive:
                continue
            for payer, portion in allocate(share, payer_weights).items():
                if portion.is_positive:
                    self._graph.add_debt(participant, payer, portion)

    def settle(self, payer: str, payee: str, amount: Money) -> Expense:
        """Cash actually changed hands: record it as the mirror of a debt."""
        if payer == payee:
            raise SelfSettlementError("a member cannot settle with themselves")
        if not amount.is_positive:
            # Over-payment is allowed on purpose; a *negative* payment is not the same thing.
            # It runs `add_debt` backwards, so "b paid a -50" reads as b owing 50 more — a
            # sign slip in the caller silently doubles the debt it meant to clear.
            raise InvalidSplitError("a settlement must be positive")
        with self._lock:
            self._check_members((payer, payee))
            entry = Expense(
                f"set_{next(self._ids)}",
                f"{payer} settled with {payee}",
                amount,
                {payer: amount},
                {payee: amount},
                self._clock(),
                EntryKind.SETTLEMENT,
            )
            self._log.append(entry)
            self._graph.add_debt(payee, payer, amount)
            return entry

    # -- reads ------------------------------------------------------------
    def balances(self) -> dict[str, Money]:
        with self._lock:
            return self._graph.net()

    def who_owes_whom(self) -> list[Transfer]:
        with self._lock:
            return self._graph.pairwise()

    def settlement_plan(self, simplifier: DebtSimplifier) -> list[Transfer]:
        with self._lock:
            return simplifier.plan(self._graph)

    def history(self) -> tuple[Expense, ...]:
        with self._lock:
            return tuple(self._log)


def apply_plan(balances: Mapping[str, Money], plan: Sequence[Transfer]) -> dict[str, int]:
    """Fold a settlement plan over net balances. Every value must end at zero."""
    result = {who: money.minor for who, money in balances.items()}
    for transfer in plan:
        result[transfer.payer] = result.get(transfer.payer, 0) + transfer.amount.minor
        result[transfer.payee] = result.get(transfer.payee, 0) - transfer.amount.minor
    return result


# Demo
# -----------------------------------------------------------------------------


def demo() -> None:
    ticks = itertools.count(1.0)
    group = Group("Goa trip", ["alice", "bob", "carol", "dave"], clock=lambda: next(ticks))
    everyone = ["alice", "bob", "carol", "dave"]

    print("== equal split of an awkward number ==")
    dinner = group.add_expense("dinner", Money(100_00), "alice", everyone[:3], EqualSplit())
    print("  " + ", ".join(f"{who} {share}" for who, share in sorted(dinner.owed_by.items())))
    assert sum(s.minor for s in dinner.owed_by.values()) == 100_00, "not one cent may be lost"
    assert sorted(s.minor for s in dinner.owed_by.values()) == [3333, 3333, 3334]

    print("\n== the other three strategies ==")
    cab = group.add_expense(
        "cab", Money(60_00), "bob", everyone,
        ExactSplit({"alice": Money(20_00), "bob": Money(20_00),
                    "carol": Money(10_00), "dave": Money(10_00)}),
    )
    hotel = group.add_expense(
        "hotel", Money(455_55), "carol", everyone,
        PercentageSplit({"alice": 2_500, "bob": 2_500, "carol": 2_500, "dave": 2_500}),
    )
    rent = group.add_expense(
        "villa rooms", Money(300_00), {"dave": Money(200_00), "alice": Money(100_00)}, everyone,
        ShareSplit({"alice": 3, "bob": 2, "carol": 2, "dave": 1}),
    )
    for expense in (cab, hotel, rent):
        shares = ", ".join(f"{w} {m}" for w, m in sorted(expense.owed_by.items()))
        print(f"  {expense.description:<12} {expense.amount:>12}  -> {shares}")
        assert sum(m.minor for m in expense.owed_by.values()) == expense.amount.minor

    print("\n== the pairwise graph ==")
    pairwise = group.who_owes_whom()
    for transfer in pairwise:
        print(f"  {transfer}")
    net = group.balances()
    print("  net: " + ", ".join(f"{who} {money}" for who, money in net.items()))
    assert sum(m.minor for m in net.values()) == 0, "a closed group must net to zero"

    print("\n== simplification ==")
    naive = group.settlement_plan(PairwiseSettlement())
    simple = group.settlement_plan(GreedyNetSimplifier())
    print(f"  settling every edge: {len(naive)} transfers")
    for transfer in simple:
        print(f"  {transfer}")
    print(f"  simplified: {len(simple)} transfers")
    assert len(simple) < len(naive), "netting should beat paying every edge back"
    assert len(simple) <= len(group.members) - 1, "greedy matching is bounded by n-1"
    assert all(v == 0 for v in apply_plan(net, simple).values()), "the plan must clear everyone"
    assert all(v == 0 for v in apply_plan(net, naive).values())

    print("\n== settling up ==")
    first = simple[0]
    group.settle(first.payer, first.payee, first.amount)
    remaining = group.settlement_plan(GreedyNetSimplifier())
    print(f"  after {first}: {len(remaining)} transfers left")
    assert len(remaining) == len(simple) - 1
    for transfer in remaining:
        group.settle(transfer.payer, transfer.payee, transfer.amount)
    print(f"  everyone settled; balances now {group.balances()}")
    assert group.balances() == {}, "a fully settled group has no edges at all"

    print("\n== bad splits are refused ==")
    for label, strategy in (
        ("percentages summing to 90%", PercentageSplit({w: 2_250 for w in everyone})),
        ("exact shares off by a cent", ExactSplit({w: Money(2_500) for w in everyone[:3]}
                                                 | {"dave": Money(2_499)})),
    ):
        try:
            group.add_expense("bad", Money(100_00), "alice", everyone, strategy)
        except InvalidSplitError as exc:
            print(f"  {label}: {exc}")
    try:
        group.add_expense("ghost", Money(10_00), "alice", ["alice", "eve"], EqualSplit())
    except UnknownMemberError as exc:
        print(f"  stranger in the expense: {exc}")

    print(f"\n{len(group.history())} entries logged, nothing mutated in place")
    assert len(group.history()) == 7, "4 expenses and 3 settlements, and nothing else"
    print("all invariants held")


if __name__ == "__main__":
    demo()
