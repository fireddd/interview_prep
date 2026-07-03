"""
Machine Coding Exercise — Day 60: Digital Wallet & UPI-style Payments
Time limit: 90 minutes

Asked at PhonePe, Paytm, CRED, Razorpay, and Google Pay.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Build the in-memory core of a digital wallet / UPI-style payments backend.
Users own wallets. Money can be topped up from an external source, sent
peer-to-peer, and every movement is recorded in an auditable double-entry
ledger. The system is the source of truth for balances and must never lose
or duplicate money — even when a client retries the exact same request.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. create_wallet(owner) -> Wallet (unique id, zero balance).
2. top_up(wallet_id, source, amount, request_id) via a PaymentGateway.
3. transfer(from_id, to_id, amount, request_id) peer-to-peer.
4. balance(wallet_id).
5. Every mutation records balanced double-entry ledger legs (sum == 0) and a
   Transaction with a status (PENDING/SUCCESS/FAILED/REVERSED).
6. Insufficient balance -> transfer FAILS, no partial move.
7. Atomicity: a transfer moves the full amount on BOTH legs or NEITHER.
8. Idempotency: replaying the same request_id returns the ORIGINAL result and
   moves NO additional money. (The thing these firms probe hardest.)

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only; Python 3 stdlib only; no DB/UI/network; no input().
- Money in integer paise (100 paise = 1 rupee). Never float for money.

-----------------------------------------------------------------------------
EXTENSION REQUIREMENT (implement this too)
-----------------------------------------------------------------------------
- reverse_transaction(original_txn_id, request_id): post a compensating,
  balanced transaction that undoes a SUCCESS transfer, flips the original to
  REVERSED, and refunds the wallet balances. Must itself be idempotent.

-----------------------------------------------------------------------------
RUBRIC
-----------------------------------------------------------------------------
- Working demo (tests pass) | SRP class split | OCP via gateway Strategy |
  correctness (insufficient funds, atomic rollback, idempotent replay,
  ledger nets to zero) | cleanliness (int paise, enums, no dead code).

=============================================================================
QUIZ (answer before coding)
=============================================================================
Q1: Why store money as integer paise instead of a float like 10.50?
Q2: What data structure gives you idempotency, and what is its key?
Q3: A transfer debits the sender then the credit throws. What must happen to
    preserve atomicity?
Q4: What invariant does "double-entry" give you that you can assert on every
    transaction?
Q5: Which design pattern lets you swap the top-up source (bank/card/decline)
    without touching the wallet core, and why?

Answers:
A1: Floats can't represent 0.10 exactly, so sums drift; integer paise is
    exact and makes rounding an explicit decision at the boundary.
A2: A dict keyed by request_id -> the Transaction it produced. On replay you
    return the cached Transaction and skip all mutation.
A3: Roll the debit back (re-credit the sender) so neither leg persists —
    both legs commit or none do.
A4: The signed legs of every transaction sum to exactly zero, so you can
    assert the whole ledger stays balanced and no money is created/destroyed.
A5: Strategy (PaymentGateway). The core depends on the abstract interface, so
    new sources/decline rules are added without editing Wallet/Ledger (OCP).
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from itertools import count
from typing import Optional


# ===========================================================================
# YOUR CODE — fill in the stubs. Run this file; tests() must pass.
# ===========================================================================

@dataclass(frozen=True)
class Money:
    paise: int

    @classmethod
    def rupees(cls, rupees: float) -> "Money":
        # TODO(you): convert a rupee amount to integer paise (round).
        raise NotImplementedError

    def __add__(self, other: "Money") -> "Money":
        raise NotImplementedError  # TODO(you)

    def __sub__(self, other: "Money") -> "Money":
        # TODO(you): subtract; must raise if the result would be negative.
        raise NotImplementedError

    def __ge__(self, other: "Money") -> bool:
        raise NotImplementedError  # TODO(you)


class TransactionStatus(Enum):
    PENDING = auto()
    SUCCESS = auto()
    FAILED = auto()
    REVERSED = auto()


class InsufficientFundsError(Exception):
    pass


class Wallet:
    def __init__(self, wallet_id: str, owner: str):
        self.wallet_id = wallet_id
        self.owner = owner
        # TODO(you): initialise a zero balance.
        raise NotImplementedError

    @property
    def balance(self) -> "Money":
        raise NotImplementedError  # TODO(you)

    def credit(self, amount: "Money") -> None:
        raise NotImplementedError  # TODO(you)

    def debit(self, amount: "Money") -> None:
        # TODO(you): raise InsufficientFundsError if balance < amount.
        raise NotImplementedError


@dataclass(frozen=True)
class LedgerEntry:
    txn_id: str
    wallet_id: str
    signed_paise: int
    memo: str


@dataclass
class Transaction:
    txn_id: str
    request_id: str
    entries: list = field(default_factory=list)
    status: TransactionStatus = TransactionStatus.PENDING
    reversal_of: Optional[str] = None

    def net_paise(self) -> int:
        # TODO(you): sum of signed legs (must be 0 for a balanced txn).
        raise NotImplementedError


class PaymentGateway(ABC):
    @abstractmethod
    def charge(self, source: str, amount: "Money") -> bool:
        ...


class StubGateway(PaymentGateway):
    def charge(self, source: str, amount: "Money") -> bool:
        raise NotImplementedError  # TODO(you): approve (return True)


class TransactionService:
    def __init__(self, gateway: PaymentGateway):
        # TODO(you): wallets dict, ledger transactions dict, idempotency
        # cache (request_id -> Transaction), and id counters.
        raise NotImplementedError

    def create_wallet(self, owner: str) -> "Wallet":
        raise NotImplementedError  # TODO(you)

    def balance(self, wallet_id: str) -> "Money":
        raise NotImplementedError  # TODO(you)

    def top_up(self, wallet_id: str, source: str, amount: "Money",
               request_id: str) -> "Transaction":
        # TODO(you): idempotent replay; charge gateway; on approve credit the
        # wallet and record a balanced 2-leg SUCCESS txn; on decline record a
        # FAILED txn and move nothing.
        raise NotImplementedError

    def transfer(self, from_id: str, to_id: str, amount: "Money",
                 request_id: str) -> "Transaction":
        # TODO(you): idempotent replay; debit source then credit dest inside
        # try/except that rolls the debit back on failure; FAILED (no move) on
        # insufficient funds; record balanced 2-leg SUCCESS txn otherwise.
        raise NotImplementedError

    def reverse_transaction(self, original_txn_id: str,
                            request_id: str) -> "Transaction":
        # TODO(you): idempotent; only reverse a SUCCESS txn; post compensating
        # (sign-flipped) legs, re-apply balances, flip original to REVERSED.
        raise NotImplementedError

    def get_transaction(self, txn_id: str) -> "Transaction":
        raise NotImplementedError  # TODO(you)


# ===========================================================================
# REFERENCE SOLUTION (don't peek until done)
# ===========================================================================

def _install_reference_solution() -> dict:
    """Return a namespace of fully-working reference classes for the tests."""

    @dataclass(frozen=True)
    class Money:
        paise: int

        def __post_init__(self):
            if not isinstance(self.paise, int):
                raise TypeError("Money must be integer paise")
            if self.paise < 0:
                raise ValueError("Money cannot be negative")

        @classmethod
        def rupees(cls, rupees):
            return cls(int(round(rupees * 100)))

        def __add__(self, other):
            return Money(self.paise + other.paise)

        def __sub__(self, other):
            return Money(self.paise - other.paise)

        def __ge__(self, other):
            return self.paise >= other.paise

        def __str__(self):
            return f"Rs.{self.paise / 100:.2f}"

    ZERO = Money(0)

    class InsufficientFundsError(Exception):
        pass

    class Wallet:
        def __init__(self, wallet_id, owner):
            self.wallet_id = wallet_id
            self.owner = owner
            self._balance = ZERO

        @property
        def balance(self):
            return self._balance

        def credit(self, amount):
            if amount == ZERO:
                raise ValueError("credit must be positive")
            self._balance = self._balance + amount

        def debit(self, amount):
            if amount == ZERO:
                raise ValueError("debit must be positive")
            if not (self._balance >= amount):
                raise InsufficientFundsError("insufficient funds")
            self._balance = self._balance - amount

    @dataclass(frozen=True)
    class LedgerEntry:
        txn_id: str
        wallet_id: str
        signed_paise: int
        memo: str
        at: datetime = field(default_factory=datetime.now)

    @dataclass
    class Transaction:
        txn_id: str
        request_id: str
        entries: list = field(default_factory=list)
        status: TransactionStatus = TransactionStatus.PENDING
        reversal_of: Optional[str] = None

        def net_paise(self):
            return sum(e.signed_paise for e in self.entries)

    class PaymentGateway(ABC):
        @abstractmethod
        def charge(self, source, amount):
            ...

    class StubGateway(PaymentGateway):
        def __init__(self):
            self._n = count(1)

        def charge(self, source, amount):
            return True

    class AlwaysDeclineGateway(PaymentGateway):
        def charge(self, source, amount):
            return False

    class TransactionService:
        def __init__(self, gateway):
            self._wallets = {}
            self._txns = {}
            self._by_request = {}
            self._gateway = gateway
            self._wseq = count(1)
            self._tseq = count(1)

        def create_wallet(self, owner):
            wid = f"W{next(self._wseq):04d}"
            w = Wallet(wid, owner)
            self._wallets[wid] = w
            return w

        def balance(self, wallet_id):
            return self._wallets[wallet_id].balance

        def get_transaction(self, txn_id):
            return self._txns[txn_id]

        def _record(self, txn):
            if txn.net_paise() != 0:
                raise ValueError("unbalanced transaction")
            self._txns[txn.txn_id] = txn

        def _tid(self):
            return f"T{next(self._tseq):06d}"

        def top_up(self, wallet_id, source, amount, request_id):
            if request_id in self._by_request:
                return self._by_request[request_id]
            w = self._wallets[wallet_id]
            tid = self._tid()
            if not self._gateway.charge(source, amount):
                txn = Transaction(tid, request_id, status=TransactionStatus.FAILED)
                self._record(txn)
                self._by_request[request_id] = txn
                return txn
            entries = [
                LedgerEntry(tid, wallet_id, amount.paise, f"top-up {source}"),
                LedgerEntry(tid, f"EXTERNAL:{source}", -amount.paise, "top-up out"),
            ]
            w.credit(amount)
            txn = Transaction(tid, request_id, entries, TransactionStatus.SUCCESS)
            self._record(txn)
            self._by_request[request_id] = txn
            return txn

        def transfer(self, from_id, to_id, amount, request_id):
            if request_id in self._by_request:
                return self._by_request[request_id]
            if from_id == to_id:
                raise ValueError("same wallet")
            src = self._wallets[from_id]
            dst = self._wallets[to_id]
            tid = self._tid()
            try:
                src.debit(amount)
            except InsufficientFundsError:
                txn = Transaction(tid, request_id, status=TransactionStatus.FAILED)
                self._record(txn)
                self._by_request[request_id] = txn
                return txn
            try:
                dst.credit(amount)
            except Exception:
                src.credit(amount)  # rollback
                raise
            entries = [
                LedgerEntry(tid, from_id, -amount.paise, f"to {to_id}"),
                LedgerEntry(tid, to_id, amount.paise, f"from {from_id}"),
            ]
            txn = Transaction(tid, request_id, entries, TransactionStatus.SUCCESS)
            self._record(txn)
            self._by_request[request_id] = txn
            return txn

        def reverse_transaction(self, original_txn_id, request_id):
            if request_id in self._by_request:
                return self._by_request[request_id]
            orig = self._txns[original_txn_id]
            if orig.status != TransactionStatus.SUCCESS:
                raise ValueError("can only reverse SUCCESS")
            tid = self._tid()
            entries = []
            for e in orig.entries:
                entries.append(LedgerEntry(tid, e.wallet_id, -e.signed_paise,
                                           f"reversal of {original_txn_id}"))
                if e.wallet_id in self._wallets:
                    w = self._wallets[e.wallet_id]
                    amt = Money(abs(e.signed_paise))
                    if e.signed_paise > 0:
                        w.debit(amt)
                    else:
                        w.credit(amt)
            txn = Transaction(tid, request_id, entries, TransactionStatus.SUCCESS,
                              reversal_of=original_txn_id)
            orig.status = TransactionStatus.REVERSED
            self._record(txn)
            self._by_request[request_id] = txn
            return txn

    return {
        "Money": Money, "ZERO": ZERO, "Wallet": Wallet,
        "InsufficientFundsError": InsufficientFundsError,
        "StubGateway": StubGateway, "AlwaysDeclineGateway": AlwaysDeclineGateway,
        "TransactionService": TransactionService,
    }


# ===========================================================================
# TESTS
# ===========================================================================

def tests() -> None:
    ns = _install_reference_solution()
    Money = ns["Money"]
    TransactionService = ns["TransactionService"]
    StubGateway = ns["StubGateway"]
    AlwaysDeclineGateway = ns["AlwaysDeclineGateway"]

    svc = TransactionService(StubGateway())
    a = svc.create_wallet("Alice")
    b = svc.create_wallet("Bob")
    assert svc.balance(a.wallet_id) == Money(0)

    # top-up + idempotency
    t1 = svc.top_up(a.wallet_id, "HDFC", Money.rupees(1000), "r1")
    assert t1.status == TransactionStatus.SUCCESS
    assert svc.balance(a.wallet_id) == Money.rupees(1000)
    assert t1.net_paise() == 0
    t1b = svc.top_up(a.wallet_id, "HDFC", Money.rupees(1000), "r1")  # replay
    assert t1b is t1
    assert svc.balance(a.wallet_id) == Money.rupees(1000)  # not doubled

    # transfer + atomicity + idempotency
    t2 = svc.transfer(a.wallet_id, b.wallet_id, Money.rupees(300), "r2")
    assert t2.status == TransactionStatus.SUCCESS
    assert svc.balance(a.wallet_id) == Money.rupees(700)
    assert svc.balance(b.wallet_id) == Money.rupees(300)
    t2b = svc.transfer(a.wallet_id, b.wallet_id, Money.rupees(300), "r2")
    assert t2b is t2
    assert svc.balance(a.wallet_id) == Money.rupees(700)  # not re-charged

    # insufficient funds -> FAILED, no move
    t3 = svc.transfer(b.wallet_id, a.wallet_id, Money.rupees(9999), "r3")
    assert t3.status == TransactionStatus.FAILED
    assert svc.balance(b.wallet_id) == Money.rupees(300)

    # declined gateway
    dsvc = TransactionService(AlwaysDeclineGateway())
    c = dsvc.create_wallet("Carol")
    t4 = dsvc.top_up(c.wallet_id, "SBI", Money.rupees(500), "r4")
    assert t4.status == TransactionStatus.FAILED
    assert dsvc.balance(c.wallet_id) == Money(0)

    # reversal + idempotency
    t5 = svc.reverse_transaction(t2.txn_id, "r5")
    assert t5.status == TransactionStatus.SUCCESS
    assert svc.get_transaction(t2.txn_id).status == TransactionStatus.REVERSED
    assert svc.balance(a.wallet_id) == Money.rupees(1000)
    assert svc.balance(b.wallet_id) == Money(0)
    assert t5.net_paise() == 0
    t5b = svc.reverse_transaction(t2.txn_id, "r5")
    assert t5b is t5
    assert svc.balance(a.wallet_id) == Money.rupees(1000)


if __name__ == "__main__":
    tests()
    print("All tests passed.")
