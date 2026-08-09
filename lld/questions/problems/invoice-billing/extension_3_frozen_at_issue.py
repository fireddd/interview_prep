"""
Extension 3 (Staff) — reproducing an invoice years later, when everything around it has changed.

An invoice is a legal document. A tax authority may ask for it in 2033 and it must come back
showing the 2026 rate, the 2026 company name and the 2026 rounding rule — even though the rate
rose to 23%, the company was acquired and renamed, and a later release could plausibly change how a
`Decimal` rate becomes cents. Nothing in the core stops that: `Invoice`'s totals are *derived on
access* from its lines, and `apply_rate`'s `ROUND_HALF_UP` is a module constant. Both are the right
call for a live document and both mean a reprint is produced by today's code.

This module draws the line and then checks it:

**Frozen at issue** — the number, the issue date, the *supply* date, the currency, the seller's
legal identity as it stood that day, the regime id, the per-line resolved tax **rate** (a `Decimal`
value, not the `TaxRule` object, because a rule is code and code changes), every per-line integer
of gross, discount and tax, and a declared rounding mode plus an executable *signature* of it. A
sha256 seal is taken over all of that.

**Looked up live** — the regime and the seller identity *for a new document*, resolved as of its
**supply date** and never as of "now", so a late invoice for a 2026 supply is still taxed at the
2026 rate; and, on a reprint, the duplicate banner, today's contact and remittance details, and
cross-references to documents (credit notes, replacements) that did not exist when this one was
issued and therefore cannot possibly have been frozen into it.

Client-contract delta:
* `issue(...)` replaces "build an invoice and hope the rules you passed were current" — the caller
  passes lines and a **supply date**, and the archive resolves the regime and seller for that date.
  **Raises** `ArchiveError` if no regime was in force then.
* `reprint(number, directory, on)` returns `(frozen_lines, live_lines)`. The frozen block is
  guaranteed byte-identical to the block printed at issue, forever; the live block is guaranteed to
  be the *only* thing that may differ.
* `verify(number)` is new and is the point of the whole extension: it re-derives the document from
  the frozen inputs and **raises** `LegalReproductionError` if the recomputation, the seal or the
  live rounding behaviour disagrees with what was issued. The core's "totals are derived, never
  cached" property is kept — and upgraded from a convenience into an audited invariant.
"""

from __future__ import annotations

import hashlib
import itertools
import threading
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Generic, Iterable, Mapping, Sequence, TypeVar

from solution import (
    BillingError,
    CategoryRateTax,
    DiscountRule,
    Invoice,
    InvoiceBuilder,
    InvoiceStatus,
    LineItem,
    Money,
    PercentageDiscount,
    TaxRule,
    apply_rate,
)


class ArchiveError(BillingError):
    """No regime or identity in force for a date, or an unknown document."""


class LegalReproductionError(BillingError):
    """An archived document no longer reproduces the numbers it was issued with."""


# Effective-dated reference data
# -----------------------------------------------------------------------------

T = TypeVar("T")


class EffectiveDated(Generic[T]):
    """A value that changes on known dates and is always read *as of* some date.

    Every lookup takes a date. There is no `current()` — the one method that would let a caller
    accidentally price a 2026 supply at a 2027 rate is simply absent from the type.
    """

    def __init__(self, name: str) -> None:
        self._name = name
        self._versions: list[tuple[date, T]] = []

    def add(self, effective_from: date, value: T) -> EffectiveDated[T]:
        self._versions.append((effective_from, value))
        self._versions.sort(key=lambda pair: pair[0])
        return self

    def as_of(self, on: date) -> T:
        chosen = [value for start, value in self._versions if start <= on]
        if not chosen:
            raise ArchiveError(f"no {self._name} in force on {on}")
        return chosen[-1]


@dataclass(frozen=True, slots=True)
class SellerIdentity:
    """Who the seller legally was on the day. Frozen onto the document, never re-resolved."""

    legal_name: str
    address: str
    tax_id: str

    def line(self) -> str:
        return f"{self.legal_name}, {self.address}, VAT {self.tax_id}"


@dataclass(frozen=True, slots=True)
class TaxRegime:
    """A dated set of tax rules plus the rounding rule they were applied under."""

    id: str
    rules: tuple[TaxRule, ...]
    rounding: str = "ROUND_HALF_UP"


@dataclass(frozen=True, slots=True)
class ContactDirectory:
    """Live, mutable-in-practice facts. Deliberately not part of the seal."""

    support_email: str
    remittance: str
    references: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    def for_document(self, number: str) -> tuple[str, ...]:
        return tuple(self.references.get(number, ()))


# What rounding actually does today, measured rather than believed
# -----------------------------------------------------------------------------


def rounding_signature() -> str:
    """Probe `apply_rate` instead of trusting its docstring.

    Half a cent is the only input that separates ROUND_HALF_UP from ROUND_HALF_EVEN, so one minor
    unit at 50% is the discriminator: 1 under half-up, 0 under bankers'. A release that changes the
    rounding mode changes this string, and every archived document notices.
    """
    probes = [(1, "0.5"), (3, "0.5"), (1, "0.005")]
    return ":".join(str(apply_rate(Money(m), Decimal(r)).minor) for m, r in probes)


# The archived document
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FrozenFacts:
    """Everything that must read the same in 2033 as it did on the day."""

    number: str
    issued_on: date
    supply_date: date
    currency: str
    seller: SellerIdentity
    regime_id: str
    rounding: str
    rounding_signature: str
    rates: tuple[str, ...]          # the resolved Decimal rate per line, as a canonical string
    gross: tuple[int, ...]
    discount: tuple[int, ...]
    tax: tuple[int, ...]

    def canonical(self, document: Invoice) -> str:
        parts = [
            self.number, str(self.issued_on), str(self.supply_date), self.currency,
            self.seller.line(), self.regime_id, self.rounding, self.rounding_signature,
        ]
        for index, total in enumerate(document.totals):
            parts.append(
                f"{total.line.description}|{total.line.quantity}|{total.line.unit_price.minor}"
                f"|{total.line.category}|{self.rates[index]}|{self.gross[index]}"
                f"|{self.discount[index]}|{self.tax[index]}"
            )
        parts.append(f"net={sum(self.gross) - sum(self.discount)};tax={sum(self.tax)}")
        return "\n".join(parts)

    def seal_of(self, document: Invoice) -> str:
        return hashlib.sha256(self.canonical(document).encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class ArchivedInvoice:
    document: Invoice
    facts: FrozenFacts
    seal: str


# The archive
# -----------------------------------------------------------------------------


class InvoiceArchive:
    """Issues invoices against dated reference data and reproduces them under audit."""

    def __init__(
        self,
        regimes: EffectiveDated[TaxRegime],
        sellers: EffectiveDated[SellerIdentity],
        currency: str = "USD",
    ) -> None:
        self._regimes = regimes
        self._sellers = sellers
        self._currency = currency
        self._records: dict[str, ArchivedInvoice] = {}
        self._sequences: dict[int, itertools.count[int]] = {}
        self._lock = threading.RLock()

    def _next_number(self, issued_on: date) -> str:
        # Per-year and gapless only because one process owns the counter; a real deployment needs a
        # database sequence, since many jurisdictions require invoice numbers with no holes.
        counter = self._sequences.setdefault(issued_on.year, itertools.count(1))
        return f"INV-{issued_on.year}-{next(counter):04d}"

    def issue(
        self,
        customer: str,
        lines: Sequence[LineItem],
        supply_date: date,
        issued_on: date,
        discounts: Iterable[DiscountRule] = (),
    ) -> ArchivedInvoice:
        """Resolve regime and seller **as of the supply date**, build, then freeze."""
        with self._lock:
            regime = self._regimes.as_of(supply_date)
            seller = self._sellers.as_of(supply_date)
            number = self._next_number(issued_on)
            builder = InvoiceBuilder(number, customer, issued_on, self._currency)
            for line in lines:
                builder.add_line(line)
            for discount in discounts:
                builder.with_discount(discount)
            for rule in regime.rules:
                builder.with_tax(rule)
            document = builder.build()
            document.transition_to(InvoiceStatus.ISSUED)

            rates = tuple(
                str(sum((r.rate_for(t.line) for r in regime.rules), Decimal("0")))
                for t in document.totals
            )
            facts = FrozenFacts(
                number, issued_on, supply_date, self._currency, seller, regime.id,
                regime.rounding, rounding_signature(), rates,
                tuple(t.gross.minor for t in document.totals),
                tuple(t.discount.minor for t in document.totals),
                tuple(t.tax.minor for t in document.totals),
            )
            record = ArchivedInvoice(document, facts, facts.seal_of(document))
            self._records[number] = record
            return record

    def record(self, number: str) -> ArchivedInvoice:
        try:
            return self._records[number]
        except KeyError:
            raise ArchiveError(f"{number} is not archived") from None

    def verify(self, number: str) -> None:
        self.check(self.record(number))

    def check(self, record: ArchivedInvoice) -> None:
        """Three checks, in the order they can fail in real life."""
        facts = record.facts
        number = facts.number

        live = rounding_signature()
        if live != facts.rounding_signature:
            raise LegalReproductionError(
                f"{number}: rounding was {facts.rounding} ({facts.rounding_signature}), "
                f"this build rounds {live}"
            )

        document = record.document
        if len(document.totals) != len(facts.gross):
            raise LegalReproductionError(f"{number}: line count changed since issue")
        for index, total in enumerate(document.totals):
            expected_tax = apply_rate(total.net, Decimal(facts.rates[index]))
            issued = (facts.gross[index], facts.discount[index], facts.tax[index])
            current = (total.gross.minor, total.discount.minor, total.tax.minor)
            if current != issued:
                raise LegalReproductionError(
                    f"{number} line {index}: issued {issued}, document now says {current}"
                )
            if expected_tax.minor != facts.tax[index]:
                raise LegalReproductionError(
                    f"{number} line {index}: {facts.rates[index]} of {total.net} recomputes to "
                    f"{expected_tax} but was issued as {Money(facts.tax[index], self._currency)}"
                )

        if facts.seal_of(document) != record.seal:
            raise LegalReproductionError(f"{number}: seal mismatch")

    def frozen_block(self, number: str) -> tuple[str, ...]:
        """The part of the printed document that must never change. Verified before it is shown."""
        self.verify(number)
        record = self.record(number)
        facts, document = record.facts, record.document
        lines = [
            f"INVOICE {facts.number}",
            f"issued {facts.issued_on}  supply {facts.supply_date}  seal {record.seal}",
            f"seller {facts.seller.line()}",
            f"regime {facts.regime_id} rounding {facts.rounding}",
            f"bill to {document.customer}",
        ]
        for index, total in enumerate(document.totals):
            lines.append(
                f"  {total.line.description:<18} {total.line.quantity:>2} x "
                f"{total.line.unit_price:>10}  net {total.net:>11}"
                f"  @{facts.rates[index]}  tax {total.tax:>10}"
            )
        lines.append(f"  {'net':<18} {document.net:>28}")
        lines.append(f"  {'tax':<18} {document.tax_total:>28}")
        lines.append(f"  {'total':<18} {document.total:>28}")
        return tuple(lines)

    def live_block(self, number: str, directory: ContactDirectory, on: date) -> tuple[str, ...]:
        """Facts that were unknowable at issue, so freezing them would have been a lie."""
        record = self.record(number)
        lines = [f"-- duplicate, reprinted {on} --", f"queries: {directory.support_email}"]
        if record.document.status is not InvoiceStatus.PAID:
            lines.append(f"remit to: {directory.remittance}")
        for reference in directory.for_document(number):
            lines.append(f"see also: {reference}")
        return tuple(lines)

    def reprint(
        self, number: str, directory: ContactDirectory, on: date
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return self.frozen_block(number), self.live_block(number, directory, on)


# Demo
# -----------------------------------------------------------------------------


def _order() -> list[LineItem]:
    return [
        LineItem("Server rack", 2, Money(500_00)),
        LineItem("Safety helmet", 4, Money(25_00), category="ppe"),
    ]


def main() -> None:
    regimes: EffectiveDated[TaxRegime] = EffectiveDated("tax regime")
    regimes.add(
        date(2024, 1, 1),
        TaxRegime(
            "vat-2024",
            (CategoryRateTax("VAT", {"standard": Decimal("0.20"), "ppe": Decimal("0.20")}),),
        ),
    )
    sellers: EffectiveDated[SellerIdentity] = EffectiveDated("seller identity")
    sellers.add(
        date(2024, 1, 1), SellerIdentity("Harbour Systems Ltd", "12 Dock Road", "GB1234567")
    )

    archive = InvoiceArchive(regimes, sellers)
    coupon = [PercentageDiscount("SPRING10", Decimal("0.10"))]
    old = archive.issue("Meridian plc", _order(), date(2026, 3, 1), date(2026, 3, 1), coupon)

    print("== issued in 2026, under the 2024 regime ==")
    for line in archive.frozen_block(old.facts.number):
        print(f"  {line}")
    assert old.facts.number == "INV-2026-0001"
    assert [t.gross.minor for t in old.document.totals] == [100_000, 10_000]
    assert [t.discount.minor for t in old.document.totals] == [10_000, 1_000]
    assert [t.tax.minor for t in old.document.totals] == [18_000, 1_800]
    assert old.facts.rates == ("0.20", "0.20")
    assert old.document.net == Money(990_00) and old.document.tax_total == Money(198_00)
    assert old.document.total == Money(1188_00)
    assert old.document.total == old.document.net + old.document.tax_total

    print("\n== the world moves on ==")
    regimes.add(
        date(2027, 1, 1),
        TaxRegime(
            "vat-2027",
            (CategoryRateTax("VAT", {"standard": Decimal("0.23"), "ppe": Decimal("0.00")}),),
        ),
    )
    sellers.add(
        date(2027, 1, 1),
        SellerIdentity("Harbour Systems (Meridian Group) Ltd", "40 Quay Street", "GB7654321"),
    )
    new = archive.issue("Meridian plc", _order(), date(2027, 3, 1), date(2027, 3, 1), coupon)
    for line in archive.frozen_block(new.facts.number):
        print(f"  {line}")
    assert new.facts.number == "INV-2027-0001"
    assert new.facts.rates == ("0.23", "0.00")
    assert new.facts.seller.legal_name == "Harbour Systems (Meridian Group) Ltd"
    assert [t.tax.minor for t in new.document.totals] == [20_700, 0]
    assert new.document.total == Money(1197_00)
    assert new.document.total == new.document.net + new.document.tax_total
    assert new.document.gross == old.document.gross, "same order, different tax world"
    assert new.document.total != old.document.total

    print("\n== a late invoice is priced by the supply date, not by today ==")
    late = archive.issue("Meridian plc", _order(), date(2026, 11, 20), date(2027, 4, 2), coupon)
    print(f"  {late.facts.number} issued {late.facts.issued_on} for supply "
          f"{late.facts.supply_date}: regime {late.facts.regime_id}, total {late.document.total}")
    assert late.facts.regime_id == "vat-2024"
    assert late.facts.seller.address == "12 Dock Road"
    assert late.document.total == Money(1188_00)
    assert late.document.total == late.document.net + late.document.tax_total
    assert late.facts.number == "INV-2027-0002", "numbered by issue year, priced by supply year"

    print("\n== reprinted in 2033: the money block is byte-identical ==")
    directory = ContactDirectory(
        "audit@meridian.example",
        "IBAN GB99 MERI 0000 1111",
        {"INV-2026-0001": ("CN-2027-0004 credits 1 x Safety helmet",)},
    )
    at_issue = archive.frozen_block("INV-2026-0001")
    frozen, live = archive.reprint("INV-2026-0001", directory, date(2033, 5, 9))
    for line in frozen + live:
        print(f"  {line}")
    assert frozen == at_issue, "the frozen block is the same characters, seven years later"
    assert "0.20" in frozen[5] and "0.23" not in "\n".join(frozen)
    assert "12 Dock Road" in frozen[2] and "40 Quay Street" not in "\n".join(frozen)
    assert live[0] == "-- duplicate, reprinted 2033-05-09 --"
    assert any("CN-2027-0004" in line for line in live)
    assert not any("CN-2027-0004" in line for line in frozen), (
        "a credit note issued in 2027 cannot have been frozen into a 2026 document"
    )
    reprinted_total = frozen[-1].split()[-2:]
    assert reprinted_total == ["1188.00", "USD"]

    print("\n== the seal is checked, not believed ==")
    archive.verify("INV-2026-0001")
    print(f"  {old.facts.number} verifies; seal {old.seal}")
    tampered = archive.record("INV-2026-0001").document
    keep = tampered.totals
    tampered.totals = keep[:1]  # `Invoice` is a plain dataclass: this assignment is legal Python
    try:
        archive.frozen_block("INV-2026-0001")
    except LegalReproductionError as exc:
        print(f"  a 'helpful correction' to the archived document is caught: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a tampered document reprinted happily")
    tampered.totals = keep
    archive.verify("INV-2026-0001")
    print("  restored, and it verifies again")

    print("\n== and so is the rounding rule ==")
    print(f"  this build rounds {rounding_signature()} (half-up on the half cent)")
    assert rounding_signature() == "1:2:0"
    # A document issued by a build that rounded bankers'-style: same money, different provenance.
    drifted = ArchivedInvoice(
        old.document, replace(old.facts, rounding_signature="0:2:0"), old.seal
    )
    try:
        archive.check(drifted)
    except LegalReproductionError as exc:
        print(f"  a document issued under a different rounding rule refuses to reprint: {exc}")
    else:  # pragma: no cover
        raise AssertionError("a rounding change went unnoticed")

    print("\n== and there is no way to ask 'what is the rate now?' ==")
    try:
        regimes.as_of(date(2023, 6, 1))
    except ArchiveError as exc:
        print(f"  a supply before any regime is an error, not a default: {exc}")
    else:  # pragma: no cover
        raise AssertionError("an ungoverned date was priced")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
