"""
Digital Wallet — a double-entry ledger with holds and reversals.

Central abstraction: the `JournalEntry`, an append-only set of balanced `Posting`s. Nothing in
this system "sets a balance": a balance is derived by folding postings, so the ledger is the
truth and the cached number is only an optimisation you can always re-derive. Fees are a
Strategy, holds are a two-step transfer through a held-funds account, and a reversal is a mirror
entry rather than a delete. Money is integer minor units; float money is a rounding bug in waiting.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Sequence

# Errors
# -----------------------------------------------------------------------------


class LedgerError(Exception):
    """Base for every failure raised by this module."""


class UnbalancedEntryError(LedgerError):
    """Debits did not equal credits, so the entry was refused."""


class CurrencyMismatchError(LedgerError):
    """Postings or accounts in more than one currency."""


class UnknownAccountError(LedgerError):
    """No account with that id."""


class InsufficientFundsError(LedgerError):
    """The entry would drive a non-overdraftable account negative."""


class HoldStateError(LedgerError):
    """A hold was captured or released twice, or is not active."""


# Money — integer minor units, never float
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Money:
    """Exact amount. `minor` is cents; 12345 USD-minor is $123.45."""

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

    def __lt__(self, other: Money) -> bool:
        self._same(other)
        return self.minor < other.minor

    @property
    def is_positive(self) -> bool:
        return self.minor > 0

    def __str__(self) -> str:
        sign = "-" if self.minor < 0 else ""
        whole, frac = divmod(abs(self.minor), 100)
        return f"{sign}{whole}.{frac:02d} {self.currency}"


# Accounts and postings
# -----------------------------------------------------------------------------


class Direction(Enum):
    DEBIT = "Dr"
    CREDIT = "Cr"


class AccountType(Enum):
    """Determines which side increases the account. This is the whole of accounting."""

    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    REVENUE = "revenue"
    EXPENSE = "expense"


_NORMAL_SIDE: dict[AccountType, Direction] = {
    AccountType.ASSET: Direction.DEBIT,
    AccountType.EXPENSE: Direction.DEBIT,
    AccountType.LIABILITY: Direction.CREDIT,
    AccountType.EQUITY: Direction.CREDIT,
    AccountType.REVENUE: Direction.CREDIT,
}


@dataclass(frozen=True, slots=True)
class Account:
    """Immutable account metadata. It deliberately holds no balance field."""

    id: str
    type: AccountType
    currency: str = "USD"
    allow_negative: bool = False

    @property
    def normal_side(self) -> Direction:
        return _NORMAL_SIDE[self.type]

    def to_money(self, signed_minor: int) -> Money:
        """Turn a debit-positive running total into a balance in this account's own sign."""
        sign = 1 if self.normal_side is Direction.DEBIT else -1
        return Money(sign * signed_minor, self.currency)


@dataclass(frozen=True, slots=True)
class Posting:
    """One leg of an entry. Amount is always positive; direction carries the sign."""

    account_id: str
    direction: Direction
    amount: Money

    def __post_init__(self) -> None:
        if not self.amount.is_positive:
            raise LedgerError("a posting amount must be positive; use the other direction instead")

    @property
    def signed_minor(self) -> int:
        return self.amount.minor if self.direction is Direction.DEBIT else -self.amount.minor

    def mirror(self) -> Posting:
        flipped = Direction.CREDIT if self.direction is Direction.DEBIT else Direction.DEBIT
        return Posting(self.account_id, flipped, self.amount)


def debit(account_id: str, amount: Money) -> Posting:
    return Posting(account_id, Direction.DEBIT, amount)


def credit(account_id: str, amount: Money) -> Posting:
    return Posting(account_id, Direction.CREDIT, amount)


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """An atomic, balanced, immutable fact. The only thing the ledger stores."""

    id: str
    description: str
    postings: tuple[Posting, ...]
    at: float
    reverses: str | None = None

    def __post_init__(self) -> None:
        if len(self.postings) < 2:
            raise UnbalancedEntryError("an entry needs at least two postings")
        if len({p.amount.currency for p in self.postings}) != 1:
            raise CurrencyMismatchError("all postings in an entry must share a currency")
        total = sum(p.signed_minor for p in self.postings)
        if total != 0:
            raise UnbalancedEntryError(f"{self.id}: debits minus credits is {total}, must be 0")

    def mirror_postings(self) -> tuple[Posting, ...]:
        """The legs that undo this entry. Still balanced, by construction."""
        return tuple(p.mirror() for p in self.postings)


# The ledger
# -----------------------------------------------------------------------------


class Ledger:
    """Append-only journal plus a derived-balance cache that can always be re-derived."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._accounts: dict[str, Account] = {}
        self._journal: list[JournalEntry] = []
        self._cache: dict[str, int] = {}  # account id -> debit-positive running total
        self._ids = itertools.count(1)
        # One lock. Reading a balance while an entry is half-applied would expose a state in
        # which debits and credits do not tie out, so post() and balance() share it.
        self._lock = threading.RLock()

    def open_account(
        self, account_id: str, type_: AccountType, currency: str = "USD", *, overdraft: bool = False
    ) -> Account:
        with self._lock:
            if account_id in self._accounts:
                raise LedgerError(f"account {account_id} already exists")
            account = Account(account_id, type_, currency, allow_negative=overdraft)
            self._accounts[account_id] = account
            self._cache[account_id] = 0
            return account

    def account(self, account_id: str) -> Account:
        try:
            return self._accounts[account_id]
        except KeyError:
            raise UnknownAccountError(account_id) from None

    def post(
        self, description: str, postings: Sequence[Posting], *, reverses: str | None = None
    ) -> JournalEntry:
        """Validate and commit atomically: either every posting lands or none does."""
        with self._lock:
            entry = JournalEntry(
                f"je_{next(self._ids)}", description, tuple(postings), self._clock(), reverses
            )
            # Compute the prospective state first, then check every invariant, then commit.
            prospective: dict[str, int] = {}
            for posting in entry.postings:
                account = self.account(posting.account_id)
                if account.currency != posting.amount.currency:
                    raise CurrencyMismatchError(
                        f"{account.id} is {account.currency}, posting is {posting.amount.currency}"
                    )
                prospective[account.id] = (
                    prospective.get(account.id, self._cache[account.id]) + posting.signed_minor
                )
            for account_id, signed in prospective.items():
                account = self._accounts[account_id]
                balance = account.to_money(signed)
                if balance.minor < 0 and not account.allow_negative:
                    raise InsufficientFundsError(
                        f"{account_id} would go to {balance}; entry rejected"
                    )
            self._cache.update(prospective)
            self._journal.append(entry)
            return entry

    def reverse(self, entry_id: str, description: str | None = None) -> JournalEntry:
        """Corrections are new entries, never edits. The journal is append-only."""
        with self._lock:
            original = next((e for e in self._journal if e.id == entry_id), None)
            if original is None:
                raise LedgerError(f"no entry {entry_id}")
            if any(e.reverses == entry_id for e in self._journal):
                raise LedgerError(f"{entry_id} has already been reversed")
            note = description or f"reversal of {entry_id}"
            return self.post(note, original.mirror_postings(), reverses=entry_id)

    # -- derivation -------------------------------------------------------
    def balance(self, account_id: str) -> Money:
        """O(1) read off the cache."""
        with self._lock:
            return self.account(account_id).to_money(self._cache[account_id])

    def replay_balance(self, account_id: str) -> Money:
        """O(entries) fold over the journal. The cache is only valid if this agrees."""
        with self._lock:
            account = self.account(account_id)
            total = sum(
                p.signed_minor
                for entry in self._journal
                for p in entry.postings
                if p.account_id == account_id
            )
            return account.to_money(total)

    def trial_balance(self) -> int:
        """Sum of every debit-positive total. Must be exactly zero, always."""
        with self._lock:
            return sum(self._cache.values())

    def entries(self) -> tuple[JournalEntry, ...]:
        with self._lock:
            return tuple(self._journal)

    def statement(self, account_id: str) -> list[tuple[str, Direction, Money]]:
        with self._lock:
            self.account(account_id)
            return [
                (entry.id, p.direction, p.amount)
                for entry in self._journal
                for p in entry.postings
                if p.account_id == account_id
            ]


# Fee policy — the strategy seam
# -----------------------------------------------------------------------------


class FeeSchedule(ABC):
    """What varies here is pricing. New pricing = new subclass, no service changes."""

    @abstractmethod
    def fee_for(self, amount: Money) -> Money: ...


class NoFee(FeeSchedule):
    def fee_for(self, amount: Money) -> Money:
        return Money(0, amount.currency)


@dataclass(frozen=True, slots=True)
class FlatFee(FeeSchedule):
    fee: Money

    def fee_for(self, amount: Money) -> Money:
        return self.fee


@dataclass(frozen=True, slots=True)
class PercentageFee(FeeSchedule):
    """Basis points, rounded half-up in integer arithmetic. 250 bps = 2.5%."""

    basis_points: int
    minimum: int = 0

    def fee_for(self, amount: Money) -> Money:
        raw = (amount.minor * self.basis_points + 5_000) // 10_000
        return Money(max(raw, self.minimum), amount.currency)


# Holds
# -----------------------------------------------------------------------------


class HoldStatus(Enum):
    ACTIVE = "active"
    CAPTURED = "captured"
    RELEASED = "released"


@dataclass
class Hold:
    id: str
    owner: str
    amount: Money
    status: HoldStatus = HoldStatus.ACTIVE
    entry_ids: list[str] = field(default_factory=list)


# The wallet service
# -----------------------------------------------------------------------------

_FUNDING = "bank:settlement"
_FEES = "platform:fee_revenue"


class WalletService:
    """Wallet vocabulary (deposit, transfer, hold) expressed as balanced journal entries."""

    def __init__(self, ledger: Ledger, fees: FeeSchedule, currency: str = "USD") -> None:
        self._ledger = ledger
        self._fees = fees
        self._currency = currency
        self._holds: dict[str, Hold] = {}
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        ledger.open_account(_FUNDING, AccountType.ASSET, currency, overdraft=True)
        ledger.open_account(_FEES, AccountType.REVENUE, currency)

    @staticmethod
    def available(user: str) -> str:
        return f"wallet:{user}:available"

    @staticmethod
    def held(user: str) -> str:
        return f"wallet:{user}:held"

    def open_wallet(self, user: str) -> None:
        # A user wallet is a LIABILITY: the platform owes the customer their balance.
        self._ledger.open_account(self.available(user), AccountType.LIABILITY, self._currency)
        self._ledger.open_account(self.held(user), AccountType.LIABILITY, self._currency)

    def deposit(self, user: str, amount: Money) -> JournalEntry:
        """Cash arrives: the platform's bank asset grows and so does what it owes the user."""
        return self._ledger.post(
            f"deposit {amount} for {user}",
            [debit(_FUNDING, amount), credit(self.available(user), amount)],
        )

    def transfer(self, sender: str, recipient: str, amount: Money) -> JournalEntry:
        fee = self._fees.fee_for(amount)
        postings = [
            debit(self.available(sender), amount + fee),
            credit(self.available(recipient), amount),
        ]
        if fee.is_positive:
            postings.append(credit(_FEES, fee))
        return self._ledger.post(f"{sender} -> {recipient} {amount} (fee {fee})", postings)

    def place_hold(self, user: str, amount: Money) -> Hold:
        """Move funds from available to held. Same total liability, different bucket."""
        with self._lock:
            entry = self._ledger.post(
                f"hold {amount} on {user}",
                [debit(self.available(user), amount), credit(self.held(user), amount)],
            )
            hold = Hold(f"hold_{next(self._ids)}", user, amount, entry_ids=[entry.id])
            self._holds[hold.id] = hold
            return hold

    def capture_hold(self, hold_id: str, recipient: str) -> JournalEntry:
        with self._lock:
            hold = self._require_active(hold_id)
            entry = self._ledger.post(
                f"capture {hold.id} to {recipient}",
                [
                    debit(self.held(hold.owner), hold.amount),
                    credit(self.available(recipient), hold.amount),
                ],
            )
            hold.status = HoldStatus.CAPTURED
            hold.entry_ids.append(entry.id)
            return entry

    def release_hold(self, hold_id: str) -> JournalEntry:
        with self._lock:
            hold = self._require_active(hold_id)
            entry = self._ledger.post(
                f"release {hold.id}",
                [
                    debit(self.held(hold.owner), hold.amount),
                    credit(self.available(hold.owner), hold.amount),
                ],
            )
            hold.status = HoldStatus.RELEASED
            hold.entry_ids.append(entry.id)
            return entry

    def _require_active(self, hold_id: str) -> Hold:
        hold = self._holds.get(hold_id)
        if hold is None:
            raise HoldStateError(f"no hold {hold_id}")
        if hold.status is not HoldStatus.ACTIVE:
            raise HoldStateError(f"{hold_id} is already {hold.status.value}")
        return hold

    def balance(self, user: str) -> Money:
        return self._ledger.balance(self.available(user))

    def on_hold(self, user: str) -> Money:
        return self._ledger.balance(self.held(user))


# Demo
# -----------------------------------------------------------------------------


def demo() -> None:
    ticks = itertools.count(1_000.0, 1.0)
    ledger = Ledger(clock=lambda: next(ticks))
    wallet = WalletService(ledger, fees=PercentageFee(basis_points=250, minimum=1))
    for user in ("alice", "bob"):
        wallet.open_wallet(user)

    print("== funding ==")
    wallet.deposit("alice", Money(100_00))
    print(f"alice available {wallet.balance('alice')}, bank asset {ledger.balance(_FUNDING)}")
    assert wallet.balance("alice") == Money(100_00)
    assert ledger.trial_balance() == 0, "every entry must leave the books tied out"

    print("\n== transfer with a 2.5% fee ==")
    entry = wallet.transfer("alice", "bob", Money(40_00))
    print(f"{entry.id}: {entry.description}")
    for posting in entry.postings:
        print(f"   {posting.direction.value} {posting.account_id:<24} {posting.amount}")
    assert wallet.balance("alice") == Money(59_00)  # 100.00 - 40.00 - 1.00 fee
    assert wallet.balance("bob") == Money(40_00)
    assert ledger.balance(_FEES) == Money(1_00)
    assert ledger.trial_balance() == 0

    print("\n== overdraft is refused atomically ==")
    before = len(ledger.entries())
    try:
        wallet.transfer("bob", "alice", Money(500_00))
    except InsufficientFundsError as exc:
        print(f"rejected: {exc}")
    assert len(ledger.entries()) == before, "a rejected transfer must write nothing at all"
    assert wallet.balance("bob") == Money(40_00)

    print("\n== holds ==")
    hold = wallet.place_hold("alice", Money(25_00))
    print(f"{hold.id}: available {wallet.balance('alice')}, held {wallet.on_hold('alice')}")
    assert wallet.balance("alice") == Money(34_00) and wallet.on_hold("alice") == Money(25_00)
    wallet.capture_hold(hold.id, "bob")
    print(f"captured -> bob {wallet.balance('bob')}, alice held {wallet.on_hold('alice')}")
    assert wallet.balance("bob") == Money(65_00) and wallet.on_hold("alice") == Money(0)
    try:
        wallet.release_hold(hold.id)
    except HoldStateError as exc:
        print(f"double-spend of a hold blocked: {exc}")

    released = wallet.place_hold("bob", Money(5_00))
    wallet.release_hold(released.id)
    assert wallet.balance("bob") == Money(65_00) and wallet.on_hold("bob") == Money(0)
    print("released hold returned the funds to bob's available balance")

    print("\n== reversal, not deletion ==")
    entries_before = len(ledger.entries())
    reversal = ledger.reverse(entry.id, "chargeback on the 40.00 transfer")
    print(f"{reversal.id} reverses {reversal.reverses}; alice back to {wallet.balance('alice')}")
    assert reversal.reverses == entry.id
    assert len(ledger.entries()) == entries_before + 1, "reversal appends, it does not delete"
    assert wallet.balance("alice") == Money(75_00)  # 34.00 + 40.00 + 1.00 fee returned
    try:
        ledger.reverse(entry.id)
    except LedgerError as exc:
        print(f"double reversal blocked: {exc}")

    print("\n== unbalanced entries cannot exist ==")
    try:
        ledger.post("sloppy", [debit(wallet.available("alice"), Money(10_00)),
                               credit(wallet.available("bob"), Money(9_99))])
    except UnbalancedEntryError as exc:
        print(f"rejected: {exc}")

    print("\n== the cache is only an optimisation ==")
    for account_id in (wallet.available("alice"), wallet.available("bob"), _FEES, _FUNDING):
        cached, replayed = ledger.balance(account_id), ledger.replay_balance(account_id)
        assert cached == replayed, (account_id, cached, replayed)
    print(f"all {len(ledger.entries())} entries replay to the cached balances; "
          f"trial balance {ledger.trial_balance()}")
    assert ledger.trial_balance() == 0
    print("all invariants held")


if __name__ == "__main__":
    demo()
