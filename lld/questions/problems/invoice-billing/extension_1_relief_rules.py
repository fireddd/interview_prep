"""
Extension 1 (SDE-1) — a relief tax and two capped/windowed discounts, through the existing seams.

Adds three rules and no core changes:

* `ExemptionTax` wraps any `TaxRule` and zero-rates whole categories — a customer who has filed an
  exemption certificate for protective equipment still pays the ordinary rate on everything else.
* `CappedPercentageDiscount` is a percentage with a ceiling: "10% off, up to 50.00".
* `WindowedDiscount` wraps any `DiscountRule` and only lets it fire when the invoice's issue date
  falls inside a promotion window. The date is injected, never read from a clock.

Two of the three are decorators over rules that already exist, which is the point: the seams take
composition, so a relief and a promotion window are not new hierarchies.

Client-contract delta: none. `ExemptionTax` is a `TaxRule`, the other two are `DiscountRule`s, and
they enter the pipeline through `with_tax` / `with_discount` like every built-in rule. Every
guarantee in the contract still holds unchanged: the stage order, the apportionment of an
invoice-scoped discount back onto each line's tax base, `total == net + tax_total`, and clamping so
nothing on the document goes negative. A `WindowedDiscount` that does not fire contributes nothing
and therefore leaves no `Adjustment`, which is the documented behaviour for any rule that computes
a non-positive cut.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import AbstractSet

from solution import (
    Adjustment,
    CategoryRateTax,
    DiscountRule,
    DiscountScope,
    InvoiceBuilder,
    LineItem,
    Money,
    PercentageDiscount,
    TaxRule,
    apply_rate,
    sum_money,
)


# New rules
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExemptionTax(TaxRule):
    """Zero-rates named categories; everything else keeps the wrapped rule's rate.

    An exemption is not a rate, it is a fact about the buyer, so it composes with whatever rate
    table the jurisdiction happens to use rather than forking it.
    """

    label: str
    inner: TaxRule
    exempt_categories: frozenset[str]

    @classmethod
    def certificate(cls, label: str, inner: TaxRule, categories: AbstractSet[str]) -> ExemptionTax:
        return cls(label, inner, frozenset(categories))

    def rate_for(self, line: LineItem) -> Decimal:
        if line.category in self.exempt_categories:
            return Decimal("0")
        return self.inner.rate_for(line)


@dataclass(frozen=True, slots=True)
class CappedPercentageDiscount(DiscountRule):
    """A rate off the base, but never more than `cap`.

    The clamp is `Money.clamped_to`, the same helper the pipeline uses to stop a discount exceeding
    its base — so the cap cannot introduce a rounding rule of its own.
    """

    label: str
    rate: Decimal
    cap: Money
    scope: DiscountScope = DiscountScope.INVOICE

    def compute(self, base: Money, line: LineItem | None = None) -> Money:
        return apply_rate(base, self.rate).clamped_to(self.cap)


class WindowedDiscount(DiscountRule):
    """Lets an inner rule fire only when `issued_on` falls inside `[start, end)`.

    Half-open, like `BillingPeriod`, and the issue date is passed in at construction: a promotion
    that reads the wall clock cannot be tested and cannot be re-run against a historical invoice.
    """

    def __init__(
        self,
        inner: DiscountRule,
        start: date,
        end: date,
        issued_on: date,
        label: str | None = None,
    ) -> None:
        self.inner = inner
        self.start = start
        self.end = end
        self.issued_on = issued_on
        self.label = label or f"{inner.label} ({start}..{end})"
        self.scope = inner.scope

    @property
    def active(self) -> bool:
        return self.start <= self.issued_on < self.end

    def compute(self, base: Money, line: LineItem | None = None) -> Money:
        if not self.active:
            return Money(0, base.currency)
        return self.inner.compute(base, line)


# Demo
# -----------------------------------------------------------------------------


def _labels(adjustments: tuple[Adjustment, ...]) -> list[tuple[str, str, int]]:
    return [(a.label, a.stage, a.amount.minor) for a in adjustments]


def main() -> None:
    issued_on = date(2026, 3, 1)
    vat = CategoryRateTax(
        "VAT",
        {"standard": Decimal("0.20"), "books": Decimal("0.00"), "ppe": Decimal("0.20")},
        default=Decimal("0.20"),
    )
    relief = ExemptionTax.certificate("VAT (PPE certificate)", vat, {"ppe"})
    spring = WindowedDiscount(
        PercentageDiscount("SPRING10", Decimal("0.10")),
        date(2026, 4, 1),
        date(2026, 5, 1),
        issued_on,
    )

    invoice = (
        InvoiceBuilder("INV-2026-0101", "Harbour Trust", issued_on)
        .add_line(LineItem("Server rack", 2, Money(500_00)))
        .add_line(LineItem("Training manual", 3, Money(20_00), category="books"))
        .add_line(LineItem("Safety helmet", 4, Money(25_00), category="ppe"))
        .with_discount(CappedPercentageDiscount("BIGSPEND", Decimal("0.10"), Money(50_00)))
        .with_discount(spring)
        .with_tax(relief)
        .build()
    )

    print("== a capped coupon, apportioned onto three different tax bases ==")
    for total in invoice.totals:
        print(
            f"  {total.line.description:<18} gross {total.gross:>12}"
            f"  discount {total.discount:>10}  net {total.net:>12}  tax {total.tax:>10}"
        )
    print(f"  gross {invoice.gross}, discount {invoice.discount_total}, "
          f"net {invoice.net}, tax {invoice.tax_total}, total {invoice.total}")

    # 10% of 1160.00 is 116.00; the cap holds it at exactly 50.00.
    assert invoice.gross == Money(1160_00)
    assert invoice.discount_total == Money(50_00)
    assert apply_rate(invoice.gross, Decimal("0.10")) == Money(116_00)

    # Largest remainder over the line grosses [100000, 6000, 10000]: 4310 + 259 + 431 = 5000.
    assert [t.discount.minor for t in invoice.totals] == [4310, 259, 431]
    assert sum(t.discount.minor for t in invoice.totals) == 50_00
    assert [t.net.minor for t in invoice.totals] == [95690, 5741, 9569]

    # The relief zero-rates the helmets; the manuals were already zero-rated by the rate table.
    assert [t.tax.minor for t in invoice.totals] == [19138, 0, 0]
    assert relief.rate_for(invoice.totals[2].line) == Decimal("0")
    assert vat.rate_for(invoice.totals[2].line) == Decimal("0.20")
    assert invoice.tax_total == Money(191_38)
    assert invoice.net == Money(1110_00)
    assert invoice.total == Money(1301_38)
    assert invoice.total == invoice.net + invoice.tax_total
    assert isinstance(invoice.total.minor, int) and not isinstance(invoice.total.minor, bool)

    # Without the certificate the helmets would have carried 20% of their 95.69 net.
    assert apply_rate(invoice.totals[2].net, Decimal("0.20")) == Money(19_14)

    print("\n== a promotion outside its window leaves no trace ==")
    print(f"  SPRING10 active on {issued_on}? {spring.active}")
    for label, stage, minor in _labels(invoice.adjustments):
        print(f"    [{stage:<17}] {label:<26} {minor:>8} minor")
    assert spring.active is False
    assert _labels(invoice.adjustments) == [
        ("BIGSPEND", "invoice discount", 50_00),
        ("VAT (PPE certificate)", "tax", 191_38),
    ]

    print("\n== the same rule, inside its window ==")

    def rack_invoice(on: date) -> tuple[Money, Money, Money]:
        promo = WindowedDiscount(
            PercentageDiscount("SPRING10", Decimal("0.10")),
            date(2026, 4, 1),
            date(2026, 5, 1),
            on,
        )
        built = (
            InvoiceBuilder(f"INV-{on}", "Harbour Trust", on)
            .add_line(LineItem("Server rack", 2, Money(500_00)))
            .with_discount(promo)
            .with_tax(vat)
            .build()
        )
        return built.discount_total, built.tax_total, built.total

    before = rack_invoice(date(2026, 3, 31))
    during = rack_invoice(date(2026, 4, 15))
    after = rack_invoice(date(2026, 5, 1))
    print(f"  31 Mar: discount {before[0]}, tax {before[1]}, total {before[2]}")
    print(f"  15 Apr: discount {during[0]}, tax {during[1]}, total {during[2]}")
    print(f"  01 May: discount {after[0]}, tax {after[1]}, total {after[2]}")
    assert before == (Money(0), Money(200_00), Money(1200_00))
    assert during == (Money(100_00), Money(180_00), Money(1080_00))
    assert after == before, "the window is half-open, so 1 May is already outside it"

    print("\n== the cap binds only when the percentage exceeds it ==")
    small = (
        InvoiceBuilder("INV-2026-0102", "Tiny Co", issued_on)
        .add_line(LineItem("Sticker", 3, Money(2_00)))
        .with_discount(CappedPercentageDiscount("BIGSPEND", Decimal("0.10"), Money(50_00)))
        .with_tax(vat)
        .build()
    )
    print(f"  gross {small.gross}, discount {small.discount_total}, total {small.total}")
    assert small.gross == Money(6_00) and small.discount_total == Money(60)
    assert small.total == Money(6_48)  # 5.40 net + 1.08 tax
    assert small.total == small.net + small.tax_total
    assert small.discount_total == sum_money((t.discount for t in small.totals), Money(0))

    print("\n== amounts stay integer minor units ==")
    try:
        Money(12.5)  # type: ignore[arg-type]
    except TypeError as exc:
        print(f"  a float amount is refused, not rounded: {exc}")
    else:  # pragma: no cover - the guard is in solution.Money
        raise AssertionError("Money accepted a float")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
