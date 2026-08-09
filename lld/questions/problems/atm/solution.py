"""
ATM — a session state machine over a cash vault that must never lie about what it dispensed.

Central abstraction: the `ATM`, a state machine (idle, card inserted, authenticated, dispensing)
whose one interesting operation is a three-party transaction across the vault, the bank and the
dispenser. Note selection is a `DispenseStrategy` — greedy first, exhaustive search as the
fallback, and a clean refusal when the amount genuinely cannot be made. Cash is reserved before
the account is debited and compensated if the hardware jams, so the two never disagree.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Mapping, Sequence

# Errors
# -----------------------------------------------------------------------------


class ATMError(Exception):
    """Base for every failure raised by this module."""


class InvalidStateError(ATMError):
    """An operation attempted from a state that does not allow it."""


class CannotDispenseError(ATMError):
    """The amount cannot be made from the notes actually in the cassettes."""


class InsufficientFundsError(ATMError):
    """The account does not have the money."""


class AuthenticationError(ATMError):
    """Wrong PIN, or a card that has been retained."""


class HardwareError(ATMError):
    """The dispenser jammed. Recoverable only by compensating the transaction."""


# Money — integer minor units, never float
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class Money:
    """Exact amount in minor units. A 500 rupee note is Money(50_000) paise."""

    minor: int
    currency: str = "INR"

    def __post_init__(self) -> None:
        if isinstance(self.minor, bool) or not isinstance(self.minor, int):
            raise TypeError("Money.minor must be an int in minor units, never a float")

    def __add__(self, other: Money) -> Money:
        return Money(self.minor + other.minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        return Money(self.minor - other.minor, self.currency)

    def __mul__(self, count: int) -> Money:
        return Money(self.minor * count, self.currency)

    @property
    def is_positive(self) -> bool:
        return self.minor > 0

    def __str__(self) -> str:
        sign = "-" if self.minor < 0 else ""
        whole, frac = divmod(abs(self.minor), 100)
        return f"{sign}{whole}.{frac:02d} {self.currency}"

    def __format__(self, spec: str) -> str:
        return format(str(self), spec)


# Note selection — the extensibility seam
# -----------------------------------------------------------------------------

Plan = dict[int, int]  # denomination in minor units -> number of notes


class DispenseStrategy(ABC):
    """Greedy first, exhaustive search as the fallback, refusal if neither works.

    Greedy is right for a canonical note system with unlimited stock and wrong the moment a
    cassette runs dry: asked for 600 from a machine holding 500s and 200s, greedy takes the 500
    and strands itself on 100 it does not have. The fallback is a depth-first search over note
    counts memoised on (denomination index, remaining), which is pseudo-polynomial and trivially
    fast for the four or five denominations a real machine holds. Subclasses choose only the
    order denominations are tried in; the greedy pass, the search and the failure are shared.
    """

    name: str

    @abstractmethod
    def order(self, denominations: Sequence[int]) -> list[int]:
        """Return the denominations in the order this strategy prefers to use them."""

    def plan(self, amount: Money, inventory: Mapping[int, int]) -> Plan:
        denominations = self.order(sorted(inventory))
        greedy = self._greedy(amount.minor, denominations, inventory)
        if greedy is not None:
            return greedy
        found = self._search(amount.minor, denominations, inventory, 0, {})
        if found is None:
            raise CannotDispenseError(
                f"cannot make {amount} from the notes on hand "
                f"({', '.join(f'{c}x{Money(d)}' for d, c in sorted(inventory.items()))})"
            )
        return found

    @staticmethod
    def _greedy(
        remaining: int, denominations: Sequence[int], stock: Mapping[int, int]
    ) -> Plan | None:
        plan: Plan = {}
        for denomination in denominations:
            take = min(stock[denomination], remaining // denomination)
            if take:
                plan[denomination] = take
                remaining -= take * denomination
        return plan if remaining == 0 else None

    def _search(
        self,
        remaining: int,
        denominations: Sequence[int],
        stock: Mapping[int, int],
        index: int,
        memo: dict[tuple[int, int], Plan | None],
    ) -> Plan | None:
        if remaining == 0:
            return {}
        if index == len(denominations):
            return None
        key = (index, remaining)
        if key in memo:
            return memo[key]
        denomination = denominations[index]
        best: Plan | None = None
        for take in range(min(stock[denomination], remaining // denomination), -1, -1):
            rest = self._search(
                remaining - take * denomination, denominations, stock, index + 1, memo
            )
            if rest is not None:
                best = {denomination: take, **rest} if take else dict(rest)
                break
        memo[key] = best
        return best


class LargestFirstDispenser(DispenseStrategy):
    """Fewest notes for the customer, which is what people expect from a cash machine."""

    name = "largest-first"

    def order(self, denominations: Sequence[int]) -> list[int]:
        return sorted(denominations, reverse=True)


class SmallestFirstDispenser(DispenseStrategy):
    """Drains small notes first. Operators use this to stop a small-note cassette from filling."""

    name = "smallest-first"

    def order(self, denominations: Sequence[int]) -> list[int]:
        return sorted(denominations)


# The cash vault
# -----------------------------------------------------------------------------


@dataclass
class Cassette:
    denomination: Money
    count: int

    @property
    def value(self) -> Money:
        return self.denomination * self.count


@dataclass(frozen=True, slots=True)
class Reservation:
    """Notes taken out of inventory but not yet handed over. The unit of vault atomicity."""

    id: str
    amount: Money
    plan: Plan


class CashVault:
    """Two-phase note handling: reserve, then either commit or release. Never a bare decrement."""

    def __init__(self, cassettes: Sequence[Cassette], strategy: DispenseStrategy) -> None:
        self._cassettes = {c.denomination.minor: c for c in cassettes}
        self._strategy = strategy
        self._reservations: dict[str, Reservation] = {}
        self._ids = itertools.count(1)
        # Two customers on one machine is not a thing, but a machine plus a replenishment
        # technician plus a monitoring poll is. Inventory is shared mutable state.
        self._lock = threading.RLock()

    @property
    def inventory(self) -> dict[int, int]:
        with self._lock:
            return {d: c.count for d, c in self._cassettes.items()}

    def total(self) -> Money:
        with self._lock:
            total = Money(0)
            for cassette in self._cassettes.values():
                total = total + cassette.value
            return total

    def plan(self, amount: Money) -> Plan:
        with self._lock:
            if not amount.is_positive:
                raise CannotDispenseError("withdrawal amount must be positive")
            return self._strategy.plan(amount, self.inventory)

    def reserve(self, amount: Money) -> Reservation:
        with self._lock:
            plan = self.plan(amount)
            for denomination, count in plan.items():
                self._cassettes[denomination].count -= count
            reservation = Reservation(f"res_{next(self._ids)}", amount, plan)
            self._reservations[reservation.id] = reservation
            return reservation

    def commit(self, reservation: Reservation) -> None:
        """The notes left the machine. Nothing to return."""
        with self._lock:
            self._reservations.pop(reservation.id, None)

    def release(self, reservation: Reservation) -> None:
        """The notes never left. Put them back, exactly as they were taken."""
        with self._lock:
            if self._reservations.pop(reservation.id, None) is None:
                return  # already committed or released; releasing twice must be harmless
            for denomination, count in reservation.plan.items():
                self._cassettes[denomination].count += count

    def refill(self, denomination: Money, count: int) -> None:
        with self._lock:
            self._cassettes[denomination.minor].count += count


# Hardware and bank ports
# -----------------------------------------------------------------------------


class Dispenser(ABC):
    """The physical note handler. Abstract so a jam is something the tests can cause."""

    @abstractmethod
    def dispense(self, plan: Plan) -> None: ...


class MechanicalDispenser(Dispenser):
    def __init__(self) -> None:
        self.dispensed: list[Plan] = []

    def dispense(self, plan: Plan) -> None:
        self.dispensed.append(dict(plan))


class JammingDispenser(MechanicalDispenser):
    """Jams on the nth call. Every ATM design has to answer for this case."""

    def __init__(self, jam_on: int) -> None:
        super().__init__()
        self._jam_on = jam_on
        self._calls = 0

    def dispense(self, plan: Plan) -> None:
        self._calls += 1
        if self._calls == self._jam_on:
            raise HardwareError("note transport jammed; cash retained in the machine")
        super().dispense(plan)


@dataclass
class BankAccount:
    id: str
    pin: str
    balance: Money
    locked: bool = False


class BankService(ABC):
    """The core banking system, on the other side of a network the ATM does not control."""

    @abstractmethod
    def authenticate(self, account_id: str, pin: str) -> bool: ...

    @abstractmethod
    def balance(self, account_id: str) -> Money: ...

    @abstractmethod
    def debit(self, account_id: str, amount: Money) -> None: ...

    @abstractmethod
    def credit(self, account_id: str, amount: Money) -> None: ...


class InMemoryBank(BankService):
    def __init__(self, accounts: Sequence[BankAccount]) -> None:
        self._accounts = {a.id: a for a in accounts}
        self._lock = threading.Lock()

    def _get(self, account_id: str) -> BankAccount:
        try:
            return self._accounts[account_id]
        except KeyError:
            raise AuthenticationError(f"no account {account_id}") from None

    def authenticate(self, account_id: str, pin: str) -> bool:
        account = self._get(account_id)
        return not account.locked and account.pin == pin

    def balance(self, account_id: str) -> Money:
        with self._lock:
            return self._get(account_id).balance

    def debit(self, account_id: str, amount: Money) -> None:
        with self._lock:
            account = self._get(account_id)
            if account.balance.minor < amount.minor:
                raise InsufficientFundsError(f"{account_id} holds {account.balance}")
            account.balance = account.balance - amount

    def credit(self, account_id: str, amount: Money) -> None:
        with self._lock:
            account = self._get(account_id)
            account.balance = account.balance + amount


# The session state machine
# -----------------------------------------------------------------------------


class ATMState(Enum):
    IDLE = "idle"
    CARD_INSERTED = "card_inserted"
    AUTHENTICATED = "authenticated"
    DISPENSING = "dispensing"
    OUT_OF_SERVICE = "out_of_service"


_LEGAL: dict[ATMState, frozenset[ATMState]] = {
    ATMState.IDLE: frozenset({ATMState.CARD_INSERTED, ATMState.OUT_OF_SERVICE}),
    ATMState.CARD_INSERTED: frozenset({ATMState.AUTHENTICATED, ATMState.IDLE}),
    ATMState.AUTHENTICATED: frozenset({ATMState.DISPENSING, ATMState.IDLE}),
    ATMState.DISPENSING: frozenset({ATMState.AUTHENTICATED, ATMState.OUT_OF_SERVICE}),
    ATMState.OUT_OF_SERVICE: frozenset({ATMState.IDLE}),
}


@dataclass(frozen=True, slots=True)
class Card:
    number: str
    account_id: str


class TxStatus(Enum):
    STARTED = "started"
    RESERVED = "reserved"
    DEBITED = "debited"
    COMPLETED = "completed"
    COMPENSATED = "compensated"
    REFUSED = "refused"


@dataclass
class Transaction:
    """The audit record. Its status says exactly how far the withdrawal got before it stopped."""

    id: str
    account_id: str
    amount: Money
    status: TxStatus = TxStatus.STARTED
    plan: Plan = field(default_factory=dict)
    note: str = ""


class ATM:
    """One machine. Owns the session state, and orchestrates vault, bank and dispenser."""

    MAX_PIN_ATTEMPTS = 3

    def __init__(
        self,
        vault: CashVault,
        bank: BankService,
        dispenser: Dispenser,
        clock: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self._vault = vault
        self._bank = bank
        self._dispenser = dispenser
        self._clock = clock
        self.state = ATMState.IDLE
        self._card: Card | None = None
        self._attempts = 0
        self.journal: list[Transaction] = []
        self.retained_cards: list[Card] = []
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    @property
    def vault(self) -> CashVault:
        return self._vault

    # -- state machine ----------------------------------------------------
    def _transition(self, new: ATMState) -> None:
        if new not in _LEGAL[self.state]:
            raise InvalidStateError(f"{self.state.value} -> {new.value} is not allowed")
        self.state = new

    def _require(self, *states: ATMState) -> None:
        if self.state not in states:
            raise InvalidStateError(
                f"machine is {self.state.value}; expected {' or '.join(s.value for s in states)}"
            )

    # -- session ----------------------------------------------------------
    def insert_card(self, card: Card) -> None:
        with self._lock:
            self._require(ATMState.IDLE)
            self._transition(ATMState.CARD_INSERTED)
            self._card = card
            self._attempts = 0

    def enter_pin(self, pin: str) -> None:
        with self._lock:
            self._require(ATMState.CARD_INSERTED)
            assert self._card is not None
            if self._bank.authenticate(self._card.account_id, pin):
                self._transition(ATMState.AUTHENTICATED)
                return
            self._attempts += 1
            if self._attempts >= self.MAX_PIN_ATTEMPTS:
                self.retained_cards.append(self._card)
                self._end_session()
                raise AuthenticationError("card retained after three incorrect PINs")
            raise AuthenticationError(
                f"incorrect PIN, {self.MAX_PIN_ATTEMPTS - self._attempts} attempts left"
            )

    def balance(self) -> Money:
        with self._lock:
            self._require(ATMState.AUTHENTICATED)
            assert self._card is not None
            return self._bank.balance(self._card.account_id)

    def eject_card(self) -> Card:
        with self._lock:
            self._require(ATMState.CARD_INSERTED, ATMState.AUTHENTICATED)
            assert self._card is not None
            card = self._card
            self._end_session()
            return card

    def _end_session(self) -> None:
        self._transition(ATMState.IDLE)
        self._card = None
        self._attempts = 0

    def service(self) -> None:
        """A technician clears the jam and returns the machine to service."""
        with self._lock:
            self._require(ATMState.OUT_OF_SERVICE)
            self._transition(ATMState.IDLE)

    # -- the one interesting operation ------------------------------------
    def withdraw(self, amount: Money) -> Transaction:
        """Reserve notes, debit the account, dispense, commit — compensating at every step.

        The order matters. Reserving first means a machine that cannot make the amount refuses
        before touching the account. Debiting before dispensing means a crash after the notes
        are out never leaves free money; the opposite order would. And a jam after the debit is
        compensated by crediting the account back, because the customer did not get the cash.
        """
        with self._lock:
            self._require(ATMState.AUTHENTICATED)
            assert self._card is not None
            transaction = Transaction(f"txn_{next(self._ids)}", self._card.account_id, amount)
            self.journal.append(transaction)
            self._transition(ATMState.DISPENSING)
            try:
                reservation = self._vault.reserve(amount)
            except CannotDispenseError as exc:
                transaction.status, transaction.note = TxStatus.REFUSED, str(exc)
                self._transition(ATMState.AUTHENTICATED)
                raise
            transaction.status, transaction.plan = TxStatus.RESERVED, reservation.plan

            try:
                self._bank.debit(transaction.account_id, amount)
            except InsufficientFundsError as exc:
                self._vault.release(reservation)
                transaction.status, transaction.note = TxStatus.REFUSED, str(exc)
                self._transition(ATMState.AUTHENTICATED)
                raise
            transaction.status = TxStatus.DEBITED

            try:
                self._dispenser.dispense(reservation.plan)
            except HardwareError as exc:
                # Compensate in the reverse order of application: notes back, money back.
                self._vault.release(reservation)
                self._bank.credit(transaction.account_id, amount)
                transaction.status, transaction.note = TxStatus.COMPENSATED, str(exc)
                self._transition(ATMState.OUT_OF_SERVICE)
                raise

            self._vault.commit(reservation)
            transaction.status = TxStatus.COMPLETED
            self._transition(ATMState.AUTHENTICATED)
            return transaction


# Demo
# -----------------------------------------------------------------------------


def _notes(plan: Plan) -> str:
    return " + ".join(
        f"{count}x{Money(d)}" for d, count in sorted(plan.items(), reverse=True) if count
    )


def build_atm(strategy: DispenseStrategy, dispenser: Dispenser, bank: BankService) -> ATM:
    vault = CashVault(
        [
            Cassette(Money(2_000_00), 2),
            Cassette(Money(500_00), 3),
            Cassette(Money(200_00), 6),
            Cassette(Money(100_00), 0),  # the hundreds cassette is empty
        ],
        strategy,
    )
    return ATM(vault, bank, dispenser)


def demo() -> None:
    bank = InMemoryBank([BankAccount("acc-1", "4321", Money(50_000_00))])
    card = Card("6011-0000-0000-0001", "acc-1")
    dispenser = MechanicalDispenser()
    atm = build_atm(LargestFirstDispenser(), dispenser, bank)

    print("== authentication ==")
    atm.insert_card(card)
    print(f"  state after card insert: {atm.state.value}")
    for pin in ("0000", "1111"):
        try:
            atm.enter_pin(pin)
        except AuthenticationError as exc:
            print(f"  PIN {pin}: {exc}")
    atm.enter_pin("4321")
    print(f"  correct PIN -> {atm.state.value}, balance {atm.balance()}")
    assert atm.state is ATMState.AUTHENTICATED

    print("\n== greedy works ==")
    txn = atm.withdraw(Money(2_700_00))
    print(f"  {txn.amount} dispensed as {_notes(txn.plan)}")
    assert txn.status is TxStatus.COMPLETED
    assert txn.plan == {2_000_00: 1, 500_00: 1, 200_00: 1}

    print("\n== greedy strands itself, the fallback finds a plan ==")
    print(f"  on hand: {_notes(atm.vault.inventory)}")
    txn = atm.withdraw(Money(600_00))
    print(f"  600.00 INR dispensed as {_notes(txn.plan)}")
    assert txn.plan == {200_00: 3}, "500 + 100 is impossible; three 200s is not"
    assert txn.status is TxStatus.COMPLETED

    print("\n== clean refusal, with nothing moved ==")
    before_cash, before_balance = atm.vault.total(), atm.balance()
    print(f"  machine holds {before_cash} as {_notes(atm.vault.inventory)}")
    for amount in (Money(250_00), Money(99_999_00)):
        try:
            atm.withdraw(amount)
        except CannotDispenseError as exc:
            print(f"  refused: {str(exc).split(' from ')[0]}")
    assert atm.vault.total() == before_cash, "a refused withdrawal must not move a single note"
    assert atm.balance() == before_balance, "and must not touch the account"
    assert atm.state is ATMState.AUTHENTICATED
    assert [t.status for t in atm.journal[-2:]] == [TxStatus.REFUSED, TxStatus.REFUSED]

    print("\n== insufficient funds releases the reservation ==")
    poor = InMemoryBank([BankAccount("acc-2", "1234", Money(100_00))])
    poor_atm = build_atm(LargestFirstDispenser(), MechanicalDispenser(), poor)
    poor_atm.insert_card(Card("6011-0000-0000-0002", "acc-2"))
    poor_atm.enter_pin("1234")
    held = poor_atm.vault.total()
    try:
        poor_atm.withdraw(Money(2_000_00))
    except InsufficientFundsError as exc:
        print(f"  {exc}")
    assert poor_atm.vault.total() == held, "notes reserved for a failed debit go straight back"
    assert poor.balance("acc-2") == Money(100_00)

    print("\n== the dispenser jams after the debit ==")
    jam_bank = InMemoryBank([BankAccount("acc-3", "9999", Money(10_000_00))])
    jam_atm = build_atm(LargestFirstDispenser(), JammingDispenser(jam_on=1), jam_bank)
    jam_atm.insert_card(Card("6011-0000-0000-0003", "acc-3"))
    jam_atm.enter_pin("9999")
    cash_before = jam_atm.vault.total()
    try:
        jam_atm.withdraw(Money(700_00))
    except HardwareError as exc:
        print(f"  {exc}")
    failed = jam_atm.journal[-1]
    print(f"  {failed.id} ended {failed.status.value}; machine is {jam_atm.state.value}")
    assert failed.status is TxStatus.COMPENSATED
    assert jam_bank.balance("acc-3") == Money(10_000_00), "the customer was made whole"
    assert jam_atm.vault.total() == cash_before, "and the notes are still in the cassettes"
    assert jam_atm.state is ATMState.OUT_OF_SERVICE

    print("\n== the state machine refuses everything else ==")
    try:
        jam_atm.withdraw(Money(100_00))
    except InvalidStateError as exc:
        print(f"  withdraw while out of service: {exc}")
    jam_atm.service()
    print(f"  after service: {jam_atm.state.value}")
    idle = build_atm(LargestFirstDispenser(), MechanicalDispenser(), bank)
    try:
        idle.withdraw(Money(500_00))
    except InvalidStateError as exc:
        print(f"  withdraw with no card: {exc}")
    for wrong in ("1", "2", "3"):
        try:
            idle.insert_card(card) if wrong == "1" else None
            idle.enter_pin(wrong)
        except AuthenticationError as exc:
            print(f"  attempt {wrong}: {exc}")
    assert idle.retained_cards == [card] and idle.state is ATMState.IDLE

    print("\n== a different note-selection policy, same machine ==")
    plans = {}
    for label, strategy in (("largest-first", LargestFirstDispenser()),
                            ("smallest-first", SmallestFirstDispenser())):
        side_bank = InMemoryBank([BankAccount(label, "1111", Money(50_000_00))])
        side = build_atm(strategy, MechanicalDispenser(), side_bank)
        side.insert_card(Card(f"6011-{label}", label))
        side.enter_pin("1111")
        plans[label] = side.withdraw(Money(1_000_00)).plan
        print(f"  {label:<15} pays 1000.00 INR as {_notes(plans[label])}")
    assert plans["largest-first"] == {500_00: 2}
    assert plans["smallest-first"] == {200_00: 5}
    for plan in plans.values():
        assert sum(d * c for d, c in plan.items()) == 1_000_00, "a plan must be exact, always"
    print("all invariants held")


if __name__ == "__main__":
    demo()
