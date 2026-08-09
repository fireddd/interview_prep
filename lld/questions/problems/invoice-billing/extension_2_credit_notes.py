"""
Extension 2 (Senior) — credit notes and partial payments, on top of an invoice nobody may edit.

Adds a `ReceivablesLedger` that sits beside `Invoice` and holds everything that happens *after*
issue: partial payments, keyed idempotently on a payment reference, and `CreditNote` documents that
reverse part of an issued invoice. An issued invoice is never edited — a correction is a new,
separately numbered document that references the original and carries negative lines.

The interesting work is the reversal arithmetic. A credit note for one of three units cannot
recompute tax from a rate: the invoice's own tax was rounded once, and re-deriving it would leave a
cent stranded. Instead each line's gross, apportioned discount and tax are split into per-unit
slices by the same largest-remainder `apportion` the builder uses, and a credit note consumes the
next slices in order. Successive partial credits therefore sum to *exactly* the original line, to
the cent, and no arrangement of partial credits can over-credit by one.

Client-contract delta (all additive; nothing in the existing contract changes):
* `register(invoice)` accepts only an `ISSUED` invoice — a draft is not yet a receivable.
  **Raises** `LedgerError`.
* `apply_payment(number, reference, amount)` is **idempotent on `reference`**, like `run_billing` is
  idempotent on `(subscription, period_start)`: a retry with the same reference and amount returns
  the original receipt and moves no money. The same reference with different details **raises**
  `PaymentError`, and so does a payment larger than the outstanding balance.
* `credit(number, {line_index: quantity}, reason)` returns a `CreditNote` whose `document` is an
  already-`ISSUED` `Invoice` with negative lines. **Raises** `CreditNoteError` for an unknown line
  or for crediting more units than remain uncredited.
* `balance(number)` is `invoice.total + credit notes - payments`; it may go **negative**, which is a
  refund owed, exposed as `refund_due(number)`.
* Status still means *payment*: a payment that clears the balance drives `ISSUED -> PAID`. A credit
  note never changes the original's status — crediting a paid invoice leaves it `PAID` and owing a
  refund, because `PAID` is terminal by design and voiding is not what happened.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Mapping, Sequence

from solution import (
    Adjustment,
    BillingError,
    CategoryRateTax,
    CurrencyMismatchError,
    Invoice,
    InvoiceBuilder,
    InvoiceStateError,
    InvoiceStatus,
    LineItem,
    LineTotal,
    Money,
    PercentageDiscount,
    apportion,
    sum_money,
)


class LedgerError(BillingError):
    """A document offered to the ledger in the wrong state."""


class PaymentError(BillingError):
    """A payment that cannot be applied: over-application, or a reused reference."""


class CreditNoteError(BillingError):
    """A credit that exceeds what is left to credit, or names a line that does not exist."""


# An injected clock, so every date in this module is a value the test chose
# -----------------------------------------------------------------------------


class Clock(ABC):
    @abstractmethod
    def today(self) -> date: ...


@dataclass
class FixedClock(Clock):
    """The whole point of injecting time: the demo picks the dates and never sleeps."""

    _today: date

    def today(self) -> date:
        return self._today

    def advance(self, days: int) -> None:
        self._today = self._today + timedelta(days=days)


# Documents
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Receipt:
    """One applied payment. `reference` is the bank's, and it is the idempotency key."""

    reference: str
    invoice_number: str
    amount: Money
    received_on: date


@dataclass(frozen=True, slots=True)
class CreditNote:
    """A separate document that reverses part of an invoice. Composition, not mutation."""

    document: Invoice
    original_number: str
    reason: str
    credited: Mapping[int, int]

    @property
    def total(self) -> Money:
        return self.document.total

    @property
    def by_original_line(self) -> dict[int, LineTotal]:
        """Which line of the original each credited line reverses. Lines are cut in index order."""
        return dict(zip(sorted(self.credited), self.document.totals))


@dataclass(frozen=True, slots=True)
class _LineSlices:
    """One original line cut into per-unit gross, discount and tax, once, at register time.

    Splitting by `apportion` rather than by division is what makes the parts sum to the whole: a
    100-minor discount over three units is 34 + 33 + 33, and the extra minor unit lands on a
    specific, reproducible unit instead of on whichever credit note happens to be cut first.
    """

    unit_price: Money
    gross: tuple[int, ...]
    discount: tuple[int, ...]
    tax: tuple[int, ...]

    @classmethod
    def of(cls, total: LineTotal) -> _LineSlices:
        units = [1] * total.line.quantity
        return cls(
            total.line.unit_price,
            tuple(total.line.unit_price.minor for _ in units),
            tuple(m.minor for m in apportion(total.discount, units)),
            tuple(m.minor for m in apportion(total.tax, units)),
        )

    def take(self, start: int, count: int) -> tuple[int, int, int]:
        stop = start + count
        return (
            sum(self.gross[start:stop]),
            sum(self.discount[start:stop]),
            sum(self.tax[start:stop]),
        )


@dataclass
class _Account:
    invoice: Invoice
    slices: tuple[_LineSlices, ...]
    credited: list[int]
    payments: list[Receipt] = field(default_factory=list)
    notes: list[CreditNote] = field(default_factory=list)


# The ledger
# -----------------------------------------------------------------------------


class ReceivablesLedger:
    """Everything that happens to an invoice after it is issued, without touching the invoice.

    The invoice itself stays exactly what the core made it: a frozen tuple of line totals and a
    status. This class holds the *later* facts — what was paid, what was credited — and derives
    the balance from them. That split is why nothing here can produce an invoice whose printed
    numbers disagree with the document the customer received.
    """

    def __init__(self, clock: Clock, note_prefix: str = "CN") -> None:
        self._clock = clock
        self._prefix = note_prefix
        self._accounts: dict[str, _Account] = {}
        self._by_reference: dict[str, Receipt] = {}
        self._numbers = itertools.count(1)
        # Payments arrive from a webhook thread while support cuts a credit note by hand; both
        # read the balance and then append to it, so they serialise on one lock.
        self._lock = threading.RLock()

    def register(self, invoice: Invoice) -> None:
        with self._lock:
            if invoice.status is not InvoiceStatus.ISSUED:
                raise LedgerError(f"{invoice.number} is {invoice.status.value}, not issued")
            if invoice.number in self._accounts:
                raise LedgerError(f"{invoice.number} is already on the ledger")
            self._accounts[invoice.number] = _Account(
                invoice,
                tuple(_LineSlices.of(t) for t in invoice.totals),
                [0] * len(invoice.totals),
            )

    def _account(self, number: str) -> _Account:
        try:
            return self._accounts[number]
        except KeyError:
            raise LedgerError(f"{number} is not on the ledger") from None

    def balance(self, number: str) -> Money:
        """Invoice total, less every credit note, less every payment. May be negative."""
        with self._lock:
            account = self._account(number)
            zero = Money(0, account.invoice.currency)
            credited = sum_money((n.total for n in account.notes), zero)
            paid = sum_money((p.amount for p in account.payments), zero)
            return account.invoice.total + credited - paid

    def refund_due(self, number: str) -> Money:
        balance = self.balance(number)
        return Money(max(0, -balance.minor), balance.currency)

    def settled(self, number: str) -> bool:
        return not self.balance(number).is_positive

    def apply_payment(self, number: str, reference: str, amount: Money) -> Receipt:
        with self._lock:
            account = self._account(number)
            seen = self._by_reference.get(reference)
            if seen is not None:
                # Idempotent on the reference, exactly like run_billing on (sub, period_start):
                # a retried webhook must not move money twice.
                if seen.invoice_number != number or seen.amount != amount:
                    raise PaymentError(f"reference {reference} already used for {seen.amount}")
                return seen
            if amount.currency != account.invoice.currency:
                raise CurrencyMismatchError(f"{amount.currency} vs {account.invoice.currency}")
            if not amount.is_positive:
                raise PaymentError(f"{reference}: a payment must be positive")
            outstanding = self.balance(number)
            if not outstanding.is_positive:
                raise PaymentError(f"{number} has nothing outstanding ({outstanding})")
            if outstanding < amount:
                raise PaymentError(f"{reference}: {amount} exceeds the {outstanding} outstanding")
            receipt = Receipt(reference, number, amount, self._clock.today())
            account.payments.append(receipt)
            self._by_reference[reference] = receipt
            if not self.balance(number).is_positive:
                account.invoice.transition_to(InvoiceStatus.PAID)
            return receipt

    def credit(self, number: str, lines: Mapping[int, int], reason: str) -> CreditNote:
        """Cut a credit note for `quantity` units of each named line of the original."""
        with self._lock:
            account = self._account(number)
            if not lines:
                raise CreditNoteError(f"{number}: a credit note must credit something")
            currency = account.invoice.currency
            totals: list[LineTotal] = []
            gross_sum = discount_sum = tax_sum = 0
            for index, quantity in sorted(lines.items()):
                if index not in range(len(account.invoice.totals)):
                    raise CreditNoteError(f"{number} has no line {index}")
                original = account.invoice.totals[index].line
                already = account.credited[index]
                if quantity <= 0:
                    raise CreditNoteError(f"{original.description}: credit a positive quantity")
                if already + quantity > original.quantity:
                    raise CreditNoteError(
                        f"{original.description}: {quantity} more than the "
                        f"{original.quantity - already} uncredited of {original.quantity}"
                    )
                gross, discount, tax = account.slices[index].take(already, quantity)
                account.credited[index] = already + quantity
                totals.append(
                    LineTotal(
                        LineItem(
                            f"credit: {original.description} ({quantity} of {original.quantity})",
                            quantity,
                            Money(-original.unit_price.minor, currency),
                            original.category,
                        ),
                        Money(-gross, currency),
                        Money(-discount, currency),
                        Money(-tax, currency),
                    )
                )
                gross_sum += gross
                discount_sum += discount
                tax_sum += tax

            adjustments = (
                Adjustment(f"reverses {number}", "credit reference", Money(0, currency)),
                Adjustment(reason, "discount reversal", Money(discount_sum, currency)),
                Adjustment(reason, "tax reversal", Money(-tax_sum, currency)),
            )
            document = Invoice(
                f"{self._prefix}-{self._clock.today().year}-{next(self._numbers):04d}",
                account.invoice.customer,
                self._clock.today(),
                tuple(totals),
                adjustments,
                currency,
            )
            document.transition_to(InvoiceStatus.ISSUED)
            note = CreditNote(document, number, reason, dict(sorted(lines.items())))
            account.notes.append(note)
            return note

    def credit_notes(self, number: str) -> tuple[CreditNote, ...]:
        with self._lock:
            return tuple(self._account(number).notes)

    def receipts(self, number: str) -> tuple[Receipt, ...]:
        with self._lock:
            return tuple(self._account(number).payments)


# Demo
# -----------------------------------------------------------------------------


def _print_document(invoice: Invoice) -> None:
    print(f"  {invoice.number}  {invoice.customer}  {invoice.issued_on}  [{invoice.status.value}]")
    for total in invoice.totals:
        print(
            f"    {total.line.description:<40} gross {total.gross:>12}"
            f"  disc {total.discount:>10}  tax {total.tax:>10}"
        )
    print(f"    {'total':<40} {invoice.total:>18}")


def _build_order(number: str, on: date) -> Invoice:
    vat = CategoryRateTax(
        "VAT", {"standard": Decimal("0.20"), "books": Decimal("0.00")}, default=Decimal("0.20")
    )
    invoice = (
        InvoiceBuilder(number, "Harbour Trust", on)
        .add_line(LineItem("Server rack", 2, Money(500_00)))
        .add_line(LineItem("Training manual", 3, Money(20_00), category="books"))
        .add_line(LineItem("Patch cable", 3, Money(3_33)))
        .with_discount(PercentageDiscount("SPRING10", Decimal("0.10")))
        .with_tax(vat)
        .build()
    )
    invoice.transition_to(InvoiceStatus.ISSUED)
    return invoice


def _slices_of(note: CreditNote) -> Sequence[tuple[int, int, int]]:
    return [(t.gross.minor, t.discount.minor, t.tax.minor) for t in note.document.totals]


def main() -> None:
    clock = FixedClock(date(2026, 3, 1))
    ledger = ReceivablesLedger(clock)
    invoice = _build_order("INV-2026-0201", clock.today())
    ledger.register(invoice)

    print("== the issued invoice ==")
    _print_document(invoice)
    assert [t.gross.minor for t in invoice.totals] == [100_000, 6_000, 999]
    assert [t.discount.minor for t in invoice.totals] == [10_000, 600, 100]
    assert [t.tax.minor for t in invoice.totals] == [18_000, 0, 180]
    assert invoice.net == Money(962_99) and invoice.tax_total == Money(181_80)
    assert invoice.total == Money(1144_79)
    assert invoice.total == invoice.net + invoice.tax_total
    assert ledger.balance("INV-2026-0201") == Money(1144_79)

    print("\n== a draft is not a receivable ==")
    draft = _build_order("INV-2026-0202", clock.today())
    draft.status = InvoiceStatus.DRAFT
    try:
        ledger.register(draft)
    except LedgerError as exc:
        print(f"  refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("the ledger accepted a draft")

    print("\n== a partial payment leaves the invoice issued ==")
    clock.advance(10)
    first = ledger.apply_payment("INV-2026-0201", "ACH-77120", Money(500_00))
    print(f"  {first.reference} {first.amount} on {first.received_on}; "
          f"balance {ledger.balance('INV-2026-0201')}, status {invoice.status.value}")
    assert first.received_on == date(2026, 3, 11)
    assert ledger.balance("INV-2026-0201") == Money(644_79)
    assert invoice.status is InvoiceStatus.ISSUED

    print("\n== the same reference twice moves no money ==")
    again = ledger.apply_payment("INV-2026-0201", "ACH-77120", Money(500_00))
    print(f"  retry returned the original receipt: {again is first}, "
          f"balance still {ledger.balance('INV-2026-0201')}")
    assert again is first
    assert ledger.balance("INV-2026-0201") == Money(644_79)
    assert len(ledger.receipts("INV-2026-0201")) == 1
    try:
        ledger.apply_payment("INV-2026-0201", "ACH-77120", Money(1_00))
    except PaymentError as exc:
        print(f"  the same reference for a different amount is a bug, not a retry: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a conflicting reuse was accepted")

    print("\n== a correction is a new document, never an edit ==")
    before = invoice.totals
    clock.advance(4)
    note = ledger.credit("INV-2026-0201", {0: 1, 2: 1}, "one rack and one cable returned")
    _print_document(note.document)
    # One of two racks: half its 500.00 gross, half its 100.00 discount, half its 180.00 tax.
    # One of three cables: the 100-minor discount split 34/33/33, so the first unit carries 34.
    assert _slices_of(note) == [(-50_000, -5_000, -9_000), (-333, -34, -60)]
    assert note.total == Money(-543_59)
    assert note.document.status is InvoiceStatus.ISSUED
    assert note.original_number == "INV-2026-0201"
    assert invoice.totals is before, "the original document was not touched"
    assert invoice.total == Money(1144_79)
    print(f"  balance after the credit note: {ledger.balance('INV-2026-0201')}")
    assert ledger.balance("INV-2026-0201") == Money(101_20)

    print("\n== you cannot credit what you already credited ==")
    try:
        ledger.credit("INV-2026-0201", {0: 2}, "both racks")
    except CreditNoteError as exc:
        print(f"  refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an over-credit was accepted")
    try:
        ledger.credit("INV-2026-0201", {9: 1}, "a line that does not exist")
    except CreditNoteError as exc:
        print(f"  refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an unknown line was accepted")

    print("\n== clearing the balance drives issued -> paid ==")
    clock.advance(1)
    ledger.apply_payment("INV-2026-0201", "ACH-77455", Money(101_20))
    print(f"  balance {ledger.balance('INV-2026-0201')}, status {invoice.status.value}")
    assert ledger.balance("INV-2026-0201") == Money(0)
    assert invoice.status is InvoiceStatus.PAID
    assert ledger.settled("INV-2026-0201") is True
    try:
        ledger.apply_payment("INV-2026-0201", "ACH-99999", Money(1_00))
    except PaymentError as exc:
        print(f"  a payment against a cleared invoice is refused: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an over-application was accepted")

    print("\n== crediting a paid invoice owes a refund; it does not un-pay it ==")
    clock.advance(20)
    rest = ledger.credit(
        "INV-2026-0201", {0: 1, 1: 3, 2: 2}, "contract cancelled, everything returned"
    )
    _print_document(rest.document)
    assert _slices_of(rest) == [(-50_000, -5_000, -9_000), (-6_000, -600, 0), (-666, -66, -120)]
    assert rest.total == Money(-601_20)
    assert invoice.status is InvoiceStatus.PAID, "PAID is terminal; a credit note is not a void"
    try:
        invoice.transition_to(InvoiceStatus.VOID)
    except InvoiceStateError as exc:
        print(f"  and it still cannot be voided: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a paid invoice was voided")

    print("\n== every cent comes back, exactly once ==")
    notes = ledger.credit_notes("INV-2026-0201")
    credited = sum_money((n.total for n in notes), Money(0))
    paid = sum_money((r.amount for r in ledger.receipts("INV-2026-0201")), Money(0))
    print(f"  {len(notes)} credit notes total {credited} against an invoice of {invoice.total}")
    print(f"  paid {paid}, balance {ledger.balance('INV-2026-0201')}, "
          f"refund due {ledger.refund_due('INV-2026-0201')}")
    assert credited == Money(-1144_79)
    assert credited + invoice.total == Money(0), "fully credited means exactly reversed"
    assert paid == Money(601_20)
    assert ledger.balance("INV-2026-0201") == Money(-601_20)
    assert ledger.refund_due("INV-2026-0201") == paid

    # Per line, and per component, the parts sum to the whole with nothing left over.
    for index, original in enumerate(invoice.totals):
        reversals = [n.by_original_line[index] for n in notes if index in n.credited]
        assert (
            sum(t.gross.minor for t in reversals),
            sum(t.discount.minor for t in reversals),
            sum(t.tax.minor for t in reversals),
        ) == (
            -original.gross.minor, -original.discount.minor, -original.tax.minor
        ), original.line.description
    print("  each line's credited gross, discount and tax reverse it to the cent")

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
