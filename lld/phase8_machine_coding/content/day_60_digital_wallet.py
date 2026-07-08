"""
=============================================================================
Day 60 (Machine Coding): Digital Wallet & UPI-style Payments
=============================================================================

The 90-minute "machine coding" round as run by PhonePe, Paytm, CRED,
Razorpay, and Google Pay. You are handed a laptop, a blank file, and a
problem statement. You design and implement a clean, in-memory OOP solution
that RUNS, with a scripted demo proving correctness. No frameworks, no DB,
no UI — just Python and your object model.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the core of a digital wallet / UPI-style payments backend. Users own
wallets. Money can be topped up from an external source (bank / card), sent
peer-to-peer between wallets, and every rupee that moves is recorded in an
auditable ledger. The system is the single source of truth for balances, so
it must never lose or duplicate money, even when a client retries a request.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Create a wallet for a user (unique wallet id, starts at zero balance).
2. Top-up (add money) into a wallet from an external PaymentGateway source.
3. P2P transfer of money from one wallet to another.
4. Query the current balance of a wallet.
5. Transaction history / statement per wallet, with a status per txn
   (PENDING -> SUCCESS / FAILED / REVERSED).
6. Reject transfers with insufficient balance (no partial moves).
7. Atomicity: a transfer either moves the full amount on BOTH legs or moves
   nothing. No wallet is ever left half-updated.
8. Idempotency: every mutating request carries a client-supplied request_id.
   Replaying the same request_id must return the ORIGINAL result and must
   NOT charge/credit a second time. (This is THE thing these firms probe.)
9. Double-entry ledger: every money movement produces balanced debit/credit
   entries; the sum of all entries for a transaction is zero.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- In-memory only. No database, no network, no UI, no external services.
- Python 3, standard library only.
- No input(); the demo is fully scripted and unattended.
- Money is handled in integer paise (1 rupee = 100 paise) to avoid float
  rounding bugs — never use float for money.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS TO ASK IN THE ROUND
-----------------------------------------------------------------------------
- Single currency (INR) or multi-currency? (We assume single currency, paise.)
- Do we need real concurrency/threads, or is single-threaded fine as long as
  each operation is atomic? (Assume single process; keep ops atomic.)
- Is idempotency scoped per-request-id globally, or per (wallet, request-id)?
  (We scope globally — a request_id is a unique client intent.)
- Should overdraft ever be allowed (e.g. credit line)? (No — reject.)
- What statuses does a transaction go through, and who can reverse one?
- Are top-ups always successful, or can the gateway decline? (Gateway can
  decline — we model it via a Strategy so it's swappable.)

-----------------------------------------------------------------------------
OUT OF SCOPE (say this out loud so you don't over-build)
-----------------------------------------------------------------------------
- Authentication / KYC / user identity management.
- Persistence, sharding, real network calls, real bank rails.
- Interest, fees, currency conversion, limits/velocity checks (mention as
  extension points, don't build unless asked).
- True multi-threaded concurrency control (we keep operations atomic within
  one process; a lock seam is shown but not a distributed lock).

-----------------------------------------------------------------------------
LIVE EXTENSIONS the interviewer commonly adds mid-round
-----------------------------------------------------------------------------
- "Now support refund / reversal of a completed transfer."
    -> Supported: reverse_transaction() posts a compensating double-entry
       transaction and flips the original to REVERSED. Because money moves
       only through the ledger, the reversal is just another balanced txn.
- "Add a cashback / promo on top-ups."
    -> Add another PaymentGateway or a post-processing Strategy; the wallet
       core does not change (OCP).
- "Decline top-ups above a daily limit."
    -> A new PaymentGateway strategy or a decorator around it; core untouched.

-----------------------------------------------------------------------------
EVALUATION RUBRIC (how the interviewer scores you)
-----------------------------------------------------------------------------
- Working demo:            code runs, prints, and asserts pass.
- Class design & SRP:      Wallet, Ledger, TransactionService, Gateway each
                           own one responsibility.
- Extensibility & OCP:     new gateways / reversal added without editing core.
- Correctness & edge cases: insufficient funds, atomic rollback, idempotent
                           replay, double-entry balances to zero.
- Cleanliness:             money as int paise, enums for status, no dead code.

-----------------------------------------------------------------------------
DESIGN (entities + patterns and WHY)
-----------------------------------------------------------------------------
Entities:
  Money            - value object; integer paise, arithmetic that can't go
                     negative silently.
  Wallet           - owns a balance; only mutated via credit()/debit() which
                     enforce the non-negative invariant.
  LedgerEntry      - one signed leg (debit or credit) against a wallet.
  Transaction      - a group of balanced ledger entries + a status + the
                     request_id that created it.
  Ledger           - append-only store of entries; can derive a statement.
  PaymentGateway   - Strategy interface for an external top-up source; a
                     StubGateway and an AlwaysDeclineGateway implement it.
  TransactionService (Facade) - the single public entry point. Owns the
                     idempotency cache and orchestrates atomic transfers.

Patterns and why:
  - Strategy  : PaymentGateway — swap top-up sources / decline logic (OCP).
  - Facade    : TransactionService — one coherent API over wallets+ledger.
  - Value Object : Money — makes illegal money states unrepresentable.
  - State (lightweight) : TransactionStatus enum drives allowed transitions.
  - Memento-ish idempotency cache : request_id -> prior Transaction result.
  - Double-entry bookkeeping : the correctness backbone; every txn nets zero.

-----------------------------------------------------------------------------
TIME BUDGET (90 minutes)
-----------------------------------------------------------------------------
  0-10  Clarify requirements; agree on paise, idempotency, statuses.
 10-20  Sketch entities: Money, Wallet, LedgerEntry, Transaction, statuses.
 20-45  Implement Ledger + Wallet + TransactionService.create_wallet/top_up.
 45-65  Implement transfer: atomic two-leg move + rollback + idempotency.
 65-78  Balance query + statement + insufficient-funds edge cases.
 78-88  Live extension: reversal/refund.
 88-90  Run demo, walk asserts, discuss extensions.
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from itertools import count
from typing import Optional


# ---------------------------------------------------------------------------
# Value object: Money (integer paise — never float for currency)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Money:
    """Immutable money value in integer paise. 100 paise = 1 rupee."""
    paise: int

    def __post_init__(self) -> None:
        if not isinstance(self.paise, int):
            raise TypeError("Money must be an integer number of paise")
        if self.paise < 0:
            raise ValueError("Money cannot be negative")

    @classmethod
    def rupees(cls, rupees: float) -> "Money":
        # Convert a rupee amount to paise safely (round to nearest paise).
        return cls(int(round(rupees * 100)))

    def __add__(self, other: "Money") -> "Money":
        return Money(self.paise + other.paise)

    def __sub__(self, other: "Money") -> "Money":
        return Money(self.paise - other.paise)  # raises if it would go < 0

    def __ge__(self, other: "Money") -> bool:
        return self.paise >= other.paise

    def __gt__(self, other: "Money") -> bool:
        return self.paise > other.paise

    def __str__(self) -> str:
        return f"Rs.{self.paise / 100:.2f}"


ZERO = Money(0)


# ---------------------------------------------------------------------------
# Transaction status (lightweight state machine)
# ---------------------------------------------------------------------------

class TransactionStatus(Enum):
    PENDING = auto()
    SUCCESS = auto()
    FAILED = auto()
    REVERSED = auto()


class TransactionType(Enum):
    TOP_UP = auto()
    TRANSFER = auto()
    REVERSAL = auto()


# ---------------------------------------------------------------------------
# Wallet — owns its balance; the ONLY place a balance is mutated.
# ---------------------------------------------------------------------------

class Wallet:
    def __init__(self, wallet_id: str, owner: str):
        self.wallet_id = wallet_id
        self.owner = owner
        self._balance: Money = ZERO

    @property
    def balance(self) -> Money:
        return self._balance

    def credit(self, amount: Money) -> None:
        if amount == ZERO:
            raise ValueError("Credit amount must be positive")
        self._balance = self._balance + amount

    def debit(self, amount: Money) -> None:
        if amount == ZERO:
            raise ValueError("Debit amount must be positive")
        if self._balance < amount:
            raise InsufficientFundsError(
                f"Wallet {self.wallet_id} balance {self._balance} "
                f"< requested {amount}"
            )
        self._balance = self._balance - amount

    def __repr__(self) -> str:
        return f"Wallet({self.wallet_id!r}, {self.owner!r}, {self._balance})"


class InsufficientFundsError(Exception):
    """Raised when a debit would push a wallet below zero."""


# ---------------------------------------------------------------------------
# Double-entry ledger
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LedgerEntry:
    """
    One leg of a transaction against a wallet.
    signed_paise > 0 is a credit (money in), < 0 is a debit (money out).
    """
    txn_id: str
    wallet_id: str
    signed_paise: int
    memo: str
    at: datetime = field(default_factory=datetime.now)


@dataclass
class Transaction:
    txn_id: str
    txn_type: TransactionType
    request_id: str
    entries: list[LedgerEntry] = field(default_factory=list)
    status: TransactionStatus = TransactionStatus.PENDING
    reversal_of: Optional[str] = None

    def net_paise(self) -> int:
        # A well-formed double-entry transaction nets to exactly zero.
        return sum(e.signed_paise for e in self.entries)


class Ledger:
    """Append-only store of ledger entries + transactions."""

    def __init__(self) -> None:
        self._entries: list[LedgerEntry] = []
        self._transactions: dict[str, Transaction] = {}

    def record(self, txn: Transaction) -> None:
        if txn.net_paise() != 0:
            raise ValueError(
                f"Unbalanced transaction {txn.txn_id}: nets "
                f"{txn.net_paise()} paise (double-entry must sum to zero)"
            )
        self._transactions[txn.txn_id] = txn
        self._entries.extend(txn.entries)

    def get(self, txn_id: str) -> Transaction:
        return self._transactions[txn_id]

    def statement(self, wallet_id: str) -> list[LedgerEntry]:
        return [e for e in self._entries if e.wallet_id == wallet_id]

    def all_transactions(self) -> list[Transaction]:
        return list(self._transactions.values())


# ---------------------------------------------------------------------------
# Strategy: external top-up source (PaymentGateway)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GatewayResult:
    approved: bool
    reference: str
    reason: str = ""


class PaymentGateway(ABC):
    """Strategy seam for pulling money in from an external source."""

    @abstractmethod
    def charge(self, source: str, amount: Money) -> GatewayResult:
        ...


class StubGateway(PaymentGateway):
    """Always approves — stands in for a real bank/card rail."""

    def __init__(self) -> None:
        self._ref = count(1)

    def charge(self, source: str, amount: Money) -> GatewayResult:
        return GatewayResult(True, f"GW-{next(self._ref):05d}")


class AlwaysDeclineGateway(PaymentGateway):
    """Models a declined top-up (e.g. insufficient bank funds)."""

    def charge(self, source: str, amount: Money) -> GatewayResult:
        return GatewayResult(False, "GW-DECLINED", reason="bank declined")


# ---------------------------------------------------------------------------
# Facade: TransactionService — the single public API.
# Owns the idempotency cache and orchestrates atomic multi-wallet moves.
# ---------------------------------------------------------------------------

class TransactionService:
    def __init__(self, gateway: PaymentGateway):
        self._wallets: dict[str, Wallet] = {}
        self._ledger = Ledger()
        self._gateway = gateway
        # Idempotency: request_id -> the Transaction it produced.
        self._by_request: dict[str, Transaction] = {}
        self._wallet_seq = count(1)
        self._txn_seq = count(1)

    # -- wallets ------------------------------------------------------------

    def create_wallet(self, owner: str) -> Wallet:
        wid = f"W{next(self._wallet_seq):04d}"
        wallet = Wallet(wid, owner)
        self._wallets[wid] = wallet
        return wallet

    def balance(self, wallet_id: str) -> Money:
        return self._wallet(wallet_id).balance

    def statement(self, wallet_id: str) -> list[LedgerEntry]:
        self._wallet(wallet_id)  # validate existence
        return self._ledger.statement(wallet_id)

    def get_transaction(self, txn_id: str) -> Transaction:
        return self._ledger.get(txn_id)

    # -- top-up (uses the gateway Strategy) --------------------------------

    def top_up(self, wallet_id: str, source: str, amount: Money,
               request_id: str) -> Transaction:
        cached = self._replay(request_id)
        if cached is not None:
            return cached

        wallet = self._wallet(wallet_id)
        txn_id = self._new_txn_id()
        result = self._gateway.charge(source, amount)
        if not result.approved:
            txn = Transaction(txn_id, TransactionType.TOP_UP, request_id,
                              status=TransactionStatus.FAILED)
            # No money moved -> record a balanced (empty) failed txn.
            self._ledger.record(txn)
            self._by_request[request_id] = txn
            return txn

        # Double-entry: credit the wallet, debit the external "bank source".
        entries = [
            LedgerEntry(txn_id, wallet_id, amount.paise,
                        f"top-up from {source} ({result.reference})"),
            LedgerEntry(txn_id, f"EXTERNAL:{source}", -amount.paise,
                        f"top-up to {wallet_id} ({result.reference})"),
        ]
        txn = Transaction(txn_id, TransactionType.TOP_UP, request_id, entries)
        wallet.credit(amount)
        txn.status = TransactionStatus.SUCCESS
        self._ledger.record(txn)
        self._by_request[request_id] = txn
        return txn

    # -- P2P transfer (atomic, idempotent) ---------------------------------

    def transfer(self, from_id: str, to_id: str, amount: Money,
                 request_id: str) -> Transaction:
        cached = self._replay(request_id)
        if cached is not None:
            return cached

        if from_id == to_id:
            raise ValueError("Cannot transfer to the same wallet")

        src = self._wallet(from_id)
        dst = self._wallet(to_id)
        txn_id = self._new_txn_id()

        # Atomic two-leg move: debit source, then credit destination.
        # If the credit somehow fails, roll the debit back so no money is lost.
        try:
            src.debit(amount)
        except InsufficientFundsError:
            txn = Transaction(txn_id, TransactionType.TRANSFER, request_id,
                              status=TransactionStatus.FAILED)
            self._ledger.record(txn)
            self._by_request[request_id] = txn
            return txn

        try:
            dst.credit(amount)
        except Exception:
            src.credit(amount)  # rollback the debit — atomicity guarantee
            raise

        entries = [
            LedgerEntry(txn_id, from_id, -amount.paise, f"transfer to {to_id}"),
            LedgerEntry(txn_id, to_id, amount.paise, f"transfer from {from_id}"),
        ]
        txn = Transaction(txn_id, TransactionType.TRANSFER, request_id, entries)
        txn.status = TransactionStatus.SUCCESS
        self._ledger.record(txn)
        self._by_request[request_id] = txn
        return txn

    # -- live extension: reversal / refund ---------------------------------

    def reverse_transaction(self, original_txn_id: str,
                            request_id: str) -> Transaction:
        cached = self._replay(request_id)
        if cached is not None:
            return cached

        original = self._ledger.get(original_txn_id)
        if original.status != TransactionStatus.SUCCESS:
            raise ValueError(
                f"Only SUCCESS transactions can be reversed "
                f"(txn {original_txn_id} is {original.status.name})"
            )
        if original.txn_type == TransactionType.REVERSAL:
            raise ValueError("Cannot reverse a reversal")

        txn_id = self._new_txn_id()
        # Compensating entries: flip the sign of every original leg and
        # re-apply the balance movements on real wallets.
        entries: list[LedgerEntry] = []
        for e in original.entries:
            flipped = LedgerEntry(txn_id, e.wallet_id, -e.signed_paise,
                                  f"reversal of {original_txn_id}")
            entries.append(flipped)
            if e.wallet_id in self._wallets:
                w = self._wallets[e.wallet_id]
                amt = Money(abs(e.signed_paise))
                if e.signed_paise > 0:
                    # original credited this wallet -> now debit it back
                    w.debit(amt)
                else:
                    w.credit(amt)

        txn = Transaction(txn_id, TransactionType.REVERSAL, request_id,
                          entries, reversal_of=original_txn_id)
        txn.status = TransactionStatus.SUCCESS
        original.status = TransactionStatus.REVERSED
        self._ledger.record(txn)
        self._by_request[request_id] = txn
        return txn

    # -- internals ----------------------------------------------------------

    def _wallet(self, wallet_id: str) -> Wallet:
        if wallet_id not in self._wallets:
            raise KeyError(f"Unknown wallet: {wallet_id}")
        return self._wallets[wallet_id]

    def _replay(self, request_id: str) -> Optional[Transaction]:
        """Idempotency: return the prior result for a seen request_id."""
        return self._by_request.get(request_id)

    def _new_txn_id(self) -> str:
        return f"T{next(self._txn_seq):06d}"


# ---------------------------------------------------------------------------
# Driver: happy path + edge cases + live extension, all asserted.
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 70)
    print("Digital Wallet & UPI-style Payments — machine coding demo")
    print("=" * 70)

    svc = TransactionService(gateway=StubGateway())

    # --- create wallets ---
    alice = svc.create_wallet("Alice")
    bob = svc.create_wallet("Bob")
    print(f"\nCreated {alice}")
    print(f"Created {bob}")
    assert svc.balance(alice.wallet_id) == ZERO
    assert svc.balance(bob.wallet_id) == ZERO

    # --- top-up (happy path) ---
    t1 = svc.top_up(alice.wallet_id, "HDFC-****1234", Money.rupees(1000),
                    request_id="req-topup-1")
    print(f"\nTop-up {t1.txn_id}: {t1.status.name}, "
          f"Alice balance = {svc.balance(alice.wallet_id)}")
    assert t1.status == TransactionStatus.SUCCESS
    assert svc.balance(alice.wallet_id) == Money.rupees(1000)
    assert t1.net_paise() == 0  # double-entry balances to zero

    # --- IDEMPOTENCY: replay the same top-up request_id ---
    t1_again = svc.top_up(alice.wallet_id, "HDFC-****1234", Money.rupees(1000),
                          request_id="req-topup-1")
    print(f"Replay top-up req-topup-1 -> same txn {t1_again.txn_id}, "
          f"balance still {svc.balance(alice.wallet_id)}")
    assert t1_again is t1  # returned the ORIGINAL txn, no new object
    assert svc.balance(alice.wallet_id) == Money.rupees(1000)  # NOT doubled

    # --- P2P transfer (happy path, atomic) ---
    t2 = svc.transfer(alice.wallet_id, bob.wallet_id, Money.rupees(300),
                      request_id="req-xfer-1")
    print(f"\nTransfer {t2.txn_id}: Alice -> Bob Rs.300 = {t2.status.name}")
    print(f"  Alice = {svc.balance(alice.wallet_id)}, "
          f"Bob = {svc.balance(bob.wallet_id)}")
    assert t2.status == TransactionStatus.SUCCESS
    assert svc.balance(alice.wallet_id) == Money.rupees(700)
    assert svc.balance(bob.wallet_id) == Money.rupees(300)
    assert t2.net_paise() == 0

    # --- IDEMPOTENCY: replay the transfer, must NOT double-charge ---
    t2_again = svc.transfer(alice.wallet_id, bob.wallet_id, Money.rupees(300),
                            request_id="req-xfer-1")
    assert t2_again is t2
    assert svc.balance(alice.wallet_id) == Money.rupees(700)  # unchanged
    assert svc.balance(bob.wallet_id) == Money.rupees(300)
    print("Replay transfer req-xfer-1 -> no double charge (idempotent).")

    # --- EDGE: insufficient balance is rejected, no partial move ---
    t3 = svc.transfer(bob.wallet_id, alice.wallet_id, Money.rupees(10_000),
                      request_id="req-xfer-2")
    print(f"\nOverdraft transfer {t3.txn_id}: {t3.status.name} "
          f"(Bob only has {svc.balance(bob.wallet_id)})")
    assert t3.status == TransactionStatus.FAILED
    assert svc.balance(bob.wallet_id) == Money.rupees(300)  # untouched
    assert svc.balance(alice.wallet_id) == Money.rupees(700)

    # --- EDGE: declined gateway top-up ---
    decline_svc = TransactionService(gateway=AlwaysDeclineGateway())
    carol = decline_svc.create_wallet("Carol")
    t4 = decline_svc.top_up(carol.wallet_id, "SBI-****9999",
                            Money.rupees(500), request_id="req-topup-2")
    print(f"\nDeclined top-up {t4.txn_id}: {t4.status.name}, "
          f"Carol balance = {decline_svc.balance(carol.wallet_id)}")
    assert t4.status == TransactionStatus.FAILED
    assert decline_svc.balance(carol.wallet_id) == ZERO

    # --- LIVE EXTENSION: reverse / refund the Alice->Bob transfer ---
    print("\n--- Live extension: reverse the Alice -> Bob transfer ---")
    t5 = svc.reverse_transaction(t2.txn_id, request_id="req-reverse-1")
    print(f"Reversal {t5.txn_id} of {t2.txn_id}: {t5.status.name}")
    print(f"  Alice = {svc.balance(alice.wallet_id)}, "
          f"Bob = {svc.balance(bob.wallet_id)}")
    assert t5.status == TransactionStatus.SUCCESS
    assert svc.get_transaction(t2.txn_id).status == TransactionStatus.REVERSED
    assert svc.balance(alice.wallet_id) == Money.rupees(1000)  # refunded
    assert svc.balance(bob.wallet_id) == ZERO
    assert t5.net_paise() == 0

    # --- reversal is idempotent too ---
    t5_again = svc.reverse_transaction(t2.txn_id, request_id="req-reverse-1")
    assert t5_again is t5
    assert svc.balance(alice.wallet_id) == Money.rupees(1000)

    # --- statement / history for Alice ---
    print(f"\nAlice statement ({alice.wallet_id}):")
    for e in svc.statement(alice.wallet_id):
        sign = "+" if e.signed_paise > 0 else "-"
        print(f"  {e.txn_id}  {sign}Rs.{abs(e.signed_paise)/100:>8.2f}  {e.memo}")

    # --- global invariant: every recorded transaction nets to zero ---
    for txn in svc._ledger.all_transactions():  # noqa: SLF001 (demo only)
        assert txn.net_paise() == 0, f"{txn.txn_id} unbalanced!"

    print("\nAll assertions passed. Ledger is balanced and idempotent.")


if __name__ == "__main__":
    main()


"""
=============================================================================
KEY TAKEAWAYS
=============================================================================
1. Money as integer paise in a frozen value object kills float rounding bugs
   and makes negative balances impossible to construct silently.
2. Idempotency = a client request_id keyed to the Transaction it produced.
   Replays return the SAME result and move zero additional money — this is
   the #1 probe at PhonePe/Paytm/Razorpay/CRED/GPay.
3. Atomicity for a transfer = debit-then-credit inside a try/except that
   rolls the debit back on any failure. Both legs or neither.
4. Double-entry bookkeeping (every txn nets to zero) is the correctness
   backbone: reversals become "just another balanced transaction", and you
   can assert the whole ledger balances at any time.
5. Strategy (PaymentGateway) and Facade (TransactionService) keep the core
   closed for modification: new top-up sources, decline rules, cashback, and
   reversal all bolt on without editing Wallet or Ledger (OCP + SRP).
=============================================================================
"""

# =============================================================================
# FURTHER READING
# =============================================================================
# - Wikipedia: Double-entry bookkeeping — the ledger model behind correct
#   wallet balances (every debit has a credit) —
#   https://en.wikipedia.org/wiki/Double-entry_bookkeeping
# - Martin Fowler: Money pattern — why money is a value object in integer
#   minor units, never a float —
#   https://martinfowler.com/eaaCatalog/money.html
# =============================================================================
