"""Extension 3 (Staff) — Cross-currency exchange, and what zero-sum stops proving.

Users hold USD and EUR in the same wallet and swap between them. Every entry stays
single-currency — `JournalEntry` refuses a mixed-currency posting set and that stays true — so an
exchange is *two* entries joined through an FX position account: the sold currency leaves the
user and lands on the desk, the bought currency leaves the desk and lands on the user.

**The tension.** The contract's headline guarantee is "`trial_balance()` is exactly `0` after every
successful call and after every rejected one. Money is never created or destroyed." With one
currency that sentence means something. With two it means almost nothing, and in two separate ways:

1. `trial_balance()` sums debit-positive minor units across *every* account regardless of currency —
   it adds cents to cents that are not the same cents. It will happily read zero while the books
   are long 100.00 USD and short 83.00 EUR, because each entry balanced within its own currency.
   The number is not wrong; it has stopped being evidence.
2. Even a per-currency trial balance cannot catch the failure that actually costs money. Book an
   exchange at a rate that is ten times too low and every entry is still balanced, every currency
   still nets to zero, and the customer has been robbed. Unit conservation and *value*
   conservation are different invariants, and double entry only gives you the first one for free.

**The resolution, stated as contract.**

- `trial_balance_by_currency()` replaces `trial_balance()` as the correctness check: every currency
  must be exactly `0` after every call. The inherited scalar is kept only because it is inherited;
  callers must not read it as proof of anything once a second currency exists.
- The value invariant is explicit and separate: `revalue(reference_rates)` prices the desk's
  position accounts at a reference rate. In steady state it must equal the accumulated rounding
  residue and nothing else. A revaluation that drifts away from that is a mispricing alarm — the
  thing per-currency zero-sum structurally cannot detect.
- Exact arithmetic is preserved, but the exactness claim is narrowed honestly. Rates are `Fraction`,
  never float, and the spread is booked as an explicit revenue posting rather than being buried in
  the rate. What *cannot* be posted is the sub-minor-unit remainder of a conversion: it is smaller
  than the smallest thing the ledger can express. It therefore stays inside the position account,
  bounded at **strictly less than one minor unit of the bought currency per exchange**, always in
  the platform's favour under the floor rule chosen here. That bound is asserted, not asserted-ish.
- The two entries of an exchange are posted under one ledger lock, so no reader can observe the
  desk having taken the USD without having paid the EUR. What that does *not* survive is a crash
  between them; in a database both entries go in one transaction, and the detection story if it
  ever happens is the per-currency position of the desk, which is exactly why the desk has its own
  accounts instead of the entries pointing straight at each other.

    python3 problems/digital-wallet/extension_3_multi_currency.py
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from fractions import Fraction

from solution import (
    AccountType,
    CurrencyMismatchError,
    JournalEntry,
    Ledger,
    LedgerError,
    Money,
    Posting,
    credit,
    debit,
)

_SPREAD_BPS = 50  # the desk keeps 0.5% of every conversion, explicitly


class RateTable:
    """Exact rates as `Fraction`. A float rate is a rounding bug with a spreadsheet in front."""

    def __init__(self) -> None:
        self._rates: dict[tuple[str, str], Fraction] = {}

    def set(self, base: str, quote: str, rate: Fraction) -> None:
        self._rates[(base, quote)] = rate
        self._rates[(quote, base)] = 1 / rate

    def get(self, base: str, quote: str) -> Fraction:
        if base == quote:
            return Fraction(1)
        return self._rates[(base, quote)]


class FxLedger(Ledger):
    """Adds a two-entry atomic post and the per-currency trial balance."""

    def post_pair(
        self, description: str, legs_a: list[Posting], legs_b: list[Posting]
    ) -> tuple[JournalEntry, JournalEntry]:
        """Both entries or neither. The lock is the same one `balance()` takes, so a reader
        cannot see the desk holding one side of an exchange."""
        with self._lock:
            entry_a = self.post(f"{description} (sell leg)", legs_a)
            try:
                entry_b = self.post(f"{description} (buy leg)", legs_b)
            except LedgerError:
                # The sell leg is already in an append-only journal, so undo means a mirror.
                self.reverse(entry_a.id, f"unwind {entry_a.id}: buy leg failed")
                raise
            return entry_a, entry_b

    def trial_balance_by_currency(self) -> dict[str, int]:
        with self._lock:
            totals: dict[str, int] = {}
            for account_id, signed in self._cache.items():
                currency = self._accounts[account_id].currency
                totals[currency] = totals.get(currency, 0) + signed
            return totals


@dataclass(frozen=True, slots=True)
class Exchange:
    sold: Money
    bought: Money
    spread: Money
    rate: Fraction
    entry_ids: tuple[str, str]


class FxDesk:
    """Multi-currency wallets plus an exchange desk, over one double-entry ledger."""

    def __init__(self, ledger: FxLedger, rates: RateTable, spread_bps: int = _SPREAD_BPS) -> None:
        self._ledger = ledger
        self._rates = rates
        self._spread_bps = spread_bps
        self._opened: set[str] = set()

    # -- account naming ---------------------------------------------------
    @staticmethod
    def wallet(user: str, currency: str) -> str:
        return f"wallet:{user}:{currency}"

    @staticmethod
    def position(currency: str) -> str:
        return f"fx:position:{currency}"

    @staticmethod
    def spread_account(currency: str) -> str:
        return f"platform:fx_spread:{currency}"

    @staticmethod
    def funding(currency: str) -> str:
        return f"bank:settlement:{currency}"

    def _ensure_currency(self, currency: str) -> None:
        if currency in self._opened:
            return
        self._opened.add(currency)
        self._ledger.open_account(self.funding(currency), AccountType.ASSET, currency, overdraft=True)
        # The desk's position is equity: what the platform is long or short in that currency.
        # It must be allowed to go negative — being short EUR is the normal state of a desk.
        self._ledger.open_account(self.position(currency), AccountType.EQUITY, currency, overdraft=True)
        self._ledger.open_account(self.spread_account(currency), AccountType.REVENUE, currency)

    def open_wallet(self, user: str, currency: str) -> None:
        self._ensure_currency(currency)
        self._ledger.open_account(self.wallet(user, currency), AccountType.LIABILITY, currency)

    def deposit(self, user: str, amount: Money) -> JournalEntry:
        return self._ledger.post(
            f"deposit {amount} for {user}",
            [debit(self.funding(amount.currency), amount), credit(self.wallet(user, amount.currency), amount)],
        )

    def balance(self, user: str, currency: str) -> Money:
        return self._ledger.balance(self.wallet(user, currency))

    # -- the exchange -----------------------------------------------------
    def exchange(self, user: str, sold: Money, to_currency: str, rate: Fraction | None = None) -> Exchange:
        """Sell `sold`, buy `to_currency` at the quoted rate less the desk spread.

        Rounding is floor on the customer's leg: the sub-unit remainder cannot be posted, so it
        stays in the position account rather than being invented into existence somewhere.
        """
        if sold.currency == to_currency:
            raise LedgerError("nothing to exchange")
        self._ensure_currency(to_currency)
        mid = self._rates.get(sold.currency, to_currency) if rate is None else rate
        gross_exact = Fraction(sold.minor) * mid
        gross = Money(int(gross_exact), to_currency)  # floor; residue < 1 minor unit stays on the desk
        customer = Money(int(gross_exact * Fraction(10_000 - self._spread_bps, 10_000)), to_currency)
        spread = gross - customer

        sell_legs = [debit(self.wallet(user, sold.currency), sold), credit(self.position(sold.currency), sold)]
        buy_legs = [debit(self.position(to_currency), gross), credit(self.wallet(user, to_currency), customer)]
        if spread.is_positive:
            buy_legs.append(credit(self.spread_account(to_currency), spread))

        entry_a, entry_b = self._ledger.post_pair(
            f"{user} sells {sold} for {customer} at {float(mid):.6f}", sell_legs, buy_legs
        )
        return Exchange(sold, customer, spread, mid, (entry_a.id, entry_b.id))

    # -- the value invariant ----------------------------------------------
    def revalue(self, reference: RateTable, base: str) -> Fraction:
        """The desk's position priced in `base`, as an exact Fraction of minor units.

        In steady state this is the accumulated sub-unit rounding residue and nothing else.
        """
        total = Fraction(0)
        for currency in self._opened:
            balance = self._ledger.balance(self.position(currency))
            total += Fraction(balance.minor) * reference.get(currency, base)
        return total


def build() -> tuple[FxLedger, FxDesk, RateTable]:
    ticks = itertools.count(1_000.0, 1.0)
    ledger = FxLedger(clock=lambda: next(ticks))
    rates = RateTable()
    rates.set("USD", "EUR", Fraction(8333, 10_000))
    return ledger, FxDesk(ledger, rates), rates


def assert_books_tie(ledger: FxLedger) -> None:
    by_currency = ledger.trial_balance_by_currency()
    assert all(total == 0 for total in by_currency.values()), by_currency
    for account_id in ledger._accounts:  # noqa: SLF001 - audit sweep
        assert ledger.balance(account_id) == ledger.replay_balance(account_id), account_id


def main() -> None:
    ledger, desk, rates = build()
    for currency in ("USD", "EUR"):
        desk.open_wallet("mira", currency)
    desk.deposit("mira", Money(100_00, "USD"))

    print("== an exchange is two single-currency entries through the desk ==")
    swap = desk.exchange("mira", Money(100_00, "USD"), "EUR")
    for entry_id in swap.entry_ids:
        entry = next(e for e in ledger.entries() if e.id == entry_id)
        print(f"  {entry.id}: {entry.description}")
        for posting in entry.postings:
            print(f"     {posting.direction.value} {posting.account_id:<28} {posting.amount}")
    assert swap.bought == Money(82_91, "EUR"), swap.bought
    assert swap.spread == Money(42, "EUR"), swap.spread
    assert desk.balance("mira", "USD") == Money(0, "USD")
    assert desk.balance("mira", "EUR") == Money(82_91, "EUR")
    assert ledger.balance(desk.spread_account("EUR")) == Money(42, "EUR")
    assert_books_tie(ledger)
    print(f"  per-currency trial balance {ledger.trial_balance_by_currency()}")

    print("\n== a mixed-currency entry is still impossible ==")
    try:
        ledger.post(
            "sloppy",
            [debit(desk.wallet("mira", "EUR"), Money(1_00, "EUR")),
             credit(desk.wallet("mira", "USD"), Money(1_00, "USD"))],
        )
        raise AssertionError("expected the entry constructor to refuse this")
    except CurrencyMismatchError as exc:
        print(f"  refused at construction: {exc}")

    print("\n== a round trip costs the spread twice, exactly ==")
    back = desk.exchange("mira", Money(82_91, "EUR"), "USD")
    assert back.bought == Money(98_99, "USD"), back.bought
    assert desk.balance("mira", "USD") == Money(98_99, "USD")
    assert desk.balance("mira", "EUR") == Money(0, "EUR")
    round_trip_cost = Money(100_00, "USD") - desk.balance("mira", "USD")
    assert round_trip_cost == Money(1_01, "USD")
    assert_books_tie(ledger)
    print(f"  100.00 USD -> {swap.bought} -> {back.bought}; cost {round_trip_cost}")

    print("\n== the rounding residue is bounded, and it is real money ==")
    ledger2, desk2, rates2 = build()
    desk2.open_wallet("otto", "USD")
    desk2.open_wallet("otto", "EUR")
    desk2.deposit("otto", Money(100_00, "USD"))
    count = 10
    for _ in range(count):
        desk2.exchange("otto", Money(10_00, "USD"), "EUR")  # 1000 x 0.8333 = 833.3 every time
    residue = desk2.revalue(rates2, "EUR")
    assert ledger2.balance(desk2.position("EUR")) == Money(-83_30, "EUR")
    assert ledger2.balance(desk2.position("USD")) == Money(100_00, "USD")
    assert residue == Fraction(3), residue  # 0.3 of a cent kept, ten times over
    assert 0 < residue < count, "strictly less than one minor unit per exchange, and non-zero"
    assert_books_tie(ledger2)
    print(f"  {count} exchanges, desk position revalues to {residue} EUR-minor of pure rounding")
    print(f"  meanwhile the per-currency trial balance is {ledger2.trial_balance_by_currency()} — it never saw it")

    print("\n== zero sum cannot detect a mispricing; revaluation can ==")
    ledger3, desk3, rates3 = build()
    desk3.open_wallet("nils", "USD")
    desk3.open_wallet("nils", "EUR")
    desk3.deposit("nils", Money(100_00, "USD"))
    fat_finger = Fraction(8333, 100_000)  # decimal point slipped: ten times too low
    desk3.exchange("nils", Money(100_00, "USD"), "EUR", rate=fat_finger)
    assert desk3.balance("nils", "EUR") == Money(8_29, "EUR"), desk3.balance("nils", "EUR")
    assert ledger3.trial_balance() == 0, "the scalar the contract promised is still zero"
    assert all(v == 0 for v in ledger3.trial_balance_by_currency().values()), "so is every currency"
    exposure = desk3.revalue(rates3, "EUR")
    expected_spread = Fraction(ledger3.balance(desk3.spread_account("EUR")).minor)
    assert exposure == Fraction(75_00), exposure
    assert exposure > expected_spread * 100, "revaluation is the only check that screams"
    print(f"  trial balance 0, every currency 0, and the desk is up {exposure} EUR-minor")
    print(f"  booked spread was only {expected_spread} EUR-minor — the difference is the customer's")
    assert_books_tie(ledger3)

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
