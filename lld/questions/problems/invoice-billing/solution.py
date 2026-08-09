"""
Invoice & Billing — line items, a fixed discount-then-tax pipeline, proration and recurring runs.

Central abstraction: the `InvoiceBuilder` pipeline, which turns line items plus a set of
`DiscountRule` and `TaxRule` objects into an `Invoice` by applying stages in one documented order.
Discounts are apportioned back to lines so tax is charged on the right base; proration is a
`ProrationPolicy` strategy; recurring invoices are generated idempotently per subscription period.
Amounts are integer minor units, rates are `Decimal`, and the two only meet under an explicit
ROUND_HALF_UP quantisation.
"""

from __future__ import annotations

import calendar
import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Iterable, Mapping, Sequence

# Errors
# -----------------------------------------------------------------------------


class BillingError(Exception):
    """Base for every failure raised by this module."""


class CurrencyMismatchError(BillingError):
    """Arithmetic across two different currencies."""


class InvalidInvoiceError(BillingError):
    """An invoice that cannot be built: no lines, negative quantity, bad rate."""


class InvoiceStateError(BillingError):
    """An illegal invoice status transition."""


class ProrationError(BillingError):
    """An effective date outside the billing period it is meant to prorate."""


# Money and rates
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Money:
    """Exact amount. `minor` is cents; 12999 minor units is 129.99."""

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

    def __mul__(self, count: int) -> Money:
        if not isinstance(count, int):
            raise TypeError("multiply Money by an int quantity; use apply_rate for percentages")
        return Money(self.minor * count, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._same(other)
        return self.minor < other.minor

    def clamped_to(self, ceiling: Money) -> Money:
        """A discount may never exceed what is left to discount."""
        self._same(ceiling)
        return Money(max(0, min(self.minor, ceiling.minor)), self.currency)

    @property
    def is_positive(self) -> bool:
        return self.minor > 0

    def __str__(self) -> str:
        sign = "-" if self.minor < 0 else ""
        whole, frac = divmod(abs(self.minor), 100)
        return f"{sign}{whole}.{frac:02d} {self.currency}"

    def __format__(self, spec: str) -> str:
        return format(str(self), spec)


def apply_rate(amount: Money, rate: Decimal) -> Money:
    """The single place where a Decimal rate becomes an integer number of cents.

    Rates are Decimal because 0.0825 is a real tax rate and a float cannot hold it. Amounts stay
    int because a cent is the atom of billing. Rounding is stated once, here, as ROUND_HALF_UP,
    which is what tax authorities generally expect; scattering `round()` calls through the
    pipeline is how two subsystems end up disagreeing by a cent.
    """
    cents = (Decimal(amount.minor) * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return Money(int(cents), amount.currency)


def sum_money(amounts: Iterable[Money], zero: Money) -> Money:
    """Sum with an explicit zero, because a currency-less Money(0) is not a valid identity."""
    acc = zero
    for amount in amounts:
        acc = acc + amount
    return acc


def apportion(total: Money, weights: Sequence[int]) -> list[Money]:
    """Split `total` across weights by the largest-remainder method, losing no cent."""
    weight_sum = sum(weights)
    if weight_sum <= 0:
        return [Money(0, total.currency) for _ in weights]
    base = [total.minor * w // weight_sum for w in weights]
    remainder = total.minor - sum(base)
    order = sorted(
        range(len(weights)), key=lambda i: (-((total.minor * weights[i]) % weight_sum), i)
    )
    for index in order[:remainder]:
        base[index] += 1
    return [Money(m, total.currency) for m in base]


# Line items
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineItem:
    description: str
    quantity: int
    unit_price: Money
    category: str = "standard"

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise InvalidInvoiceError(f"{self.description}: quantity must be positive")

    @property
    def gross(self) -> Money:
        return self.unit_price * self.quantity


# Rules — the two extensibility seams
# -----------------------------------------------------------------------------


class DiscountScope(Enum):
    LINE = "line"
    INVOICE = "invoice"


class DiscountRule(ABC):
    """A reduction. Line-scoped rules see one line; invoice-scoped rules see the running total."""

    label: str
    scope: DiscountScope

    @abstractmethod
    def compute(self, base: Money, line: LineItem | None = None) -> Money: ...


@dataclass(frozen=True, slots=True)
class PercentageDiscount(DiscountRule):
    label: str
    rate: Decimal
    scope: DiscountScope = DiscountScope.INVOICE

    def compute(self, base: Money, line: LineItem | None = None) -> Money:
        return apply_rate(base, self.rate)


@dataclass(frozen=True, slots=True)
class FixedAmountDiscount(DiscountRule):
    label: str
    amount: Money
    scope: DiscountScope = DiscountScope.INVOICE

    def compute(self, base: Money, line: LineItem | None = None) -> Money:
        return self.amount.clamped_to(base)


@dataclass(frozen=True, slots=True)
class VolumeDiscount(DiscountRule):
    """Line-scoped: kicks in only above a quantity threshold."""

    label: str
    minimum_quantity: int
    rate: Decimal
    scope: DiscountScope = DiscountScope.LINE

    def compute(self, base: Money, line: LineItem | None = None) -> Money:
        if line is None or line.quantity < self.minimum_quantity:
            return Money(0, base.currency)
        return apply_rate(base, self.rate)


class TaxRule(ABC):
    """Charged on the post-discount net of each line, which is why order matters."""

    label: str

    @abstractmethod
    def rate_for(self, line: LineItem) -> Decimal: ...


@dataclass(frozen=True, slots=True)
class FlatRateTax(TaxRule):
    label: str
    rate: Decimal

    def rate_for(self, line: LineItem) -> Decimal:
        return self.rate


@dataclass(frozen=True, slots=True)
class CategoryRateTax(TaxRule):
    """Different rates per product category, with a default for anything unlisted."""

    label: str
    rates: Mapping[str, Decimal]
    default: Decimal = Decimal("0")

    def rate_for(self, line: LineItem) -> Decimal:
        return self.rates.get(line.category, self.default)


@dataclass(frozen=True, slots=True)
class ReverseChargeTax(TaxRule):
    """B2B cross-border: the buyer self-accounts, so the seller charges nothing."""

    label: str = "reverse charge"

    def rate_for(self, line: LineItem) -> Decimal:
        return Decimal("0")


# The invoice
# -----------------------------------------------------------------------------


class InvoiceStatus(Enum):
    DRAFT = "draft"
    ISSUED = "issued"
    PAID = "paid"
    VOID = "void"


_LEGAL: dict[InvoiceStatus, frozenset[InvoiceStatus]] = {
    InvoiceStatus.DRAFT: frozenset({InvoiceStatus.ISSUED, InvoiceStatus.VOID}),
    InvoiceStatus.ISSUED: frozenset({InvoiceStatus.PAID, InvoiceStatus.VOID}),
    InvoiceStatus.PAID: frozenset(),
    InvoiceStatus.VOID: frozenset(),
}


@dataclass(frozen=True, slots=True)
class LineTotal:
    """The fully computed shape of one line, with every stage kept visible."""

    line: LineItem
    gross: Money
    discount: Money
    tax: Money

    @property
    def net(self) -> Money:
        return self.gross - self.discount

    @property
    def total(self) -> Money:
        return self.net + self.tax


@dataclass(frozen=True, slots=True)
class Adjustment:
    """One rule's contribution, kept for the printed invoice and for disputes."""

    label: str
    stage: str
    amount: Money


@dataclass
class Invoice:
    number: str
    customer: str
    issued_on: date
    totals: tuple[LineTotal, ...]
    adjustments: tuple[Adjustment, ...]
    currency: str = "USD"
    status: InvoiceStatus = InvoiceStatus.DRAFT

    @property
    def gross(self) -> Money:
        return self._sum_or_zero(t.gross for t in self.totals)

    @property
    def discount_total(self) -> Money:
        return self._sum_or_zero(t.discount for t in self.totals)

    @property
    def net(self) -> Money:
        return self._sum_or_zero(t.net for t in self.totals)

    @property
    def tax_total(self) -> Money:
        return self._sum_or_zero(t.tax for t in self.totals)

    @property
    def total(self) -> Money:
        return self.net + self.tax_total

    def _sum_or_zero(self, amounts: Iterable[Money]) -> Money:
        return sum_money(amounts, Money(0, self.currency))

    def transition_to(self, new: InvoiceStatus) -> None:
        if new not in _LEGAL[self.status]:
            raise InvoiceStateError(f"{self.number}: {self.status.value} -> {new.value}")
        self.status = new


class InvoiceBuilder:
    """Applies pricing stages in one fixed, documented order.

    1. gross      - quantity times unit price, exact integer arithmetic
    2. line       - line-scoped discounts, against that line's gross
    3. invoice    - invoice-scoped discounts, against the running post-line-discount net,
                    then apportioned back to the lines pro rata so each line's tax base is right
    4. tax        - per line, on the post-discount net, at the line's own rate
    5. total      - net plus tax

    The order is the entire point. Taxing before discounting overcharges the customer; applying an
    invoice-level discount without apportioning it back to lines makes per-line tax wrong whenever
    two lines have different rates.
    """

    def __init__(self, number: str, customer: str, issued_on: date, currency: str = "USD") -> None:
        self._number = number
        self._customer = customer
        self._issued_on = issued_on
        self._currency = currency
        self._lines: list[LineItem] = []
        self._discounts: list[DiscountRule] = []
        self._taxes: list[TaxRule] = []

    def add_line(self, item: LineItem) -> InvoiceBuilder:
        if item.unit_price.currency != self._currency:
            raise CurrencyMismatchError(f"{item.description} is not {self._currency}")
        self._lines.append(item)
        return self

    def with_discount(self, rule: DiscountRule) -> InvoiceBuilder:
        self._discounts.append(rule)
        return self

    def with_tax(self, rule: TaxRule) -> InvoiceBuilder:
        self._taxes.append(rule)
        return self

    def build(self) -> Invoice:
        if not self._lines:
            raise InvalidInvoiceError(f"{self._number} has no lines")
        zero = Money(0, self._currency)
        adjustments: list[Adjustment] = []

        # Stage 1 and 2: gross, then line-scoped discounts.
        gross = [line.gross for line in self._lines]
        discounts = [zero for _ in self._lines]
        for rule in (r for r in self._discounts if r.scope is DiscountScope.LINE):
            taken = zero
            for index, line in enumerate(self._lines):
                remaining = gross[index] - discounts[index]
                cut = rule.compute(remaining, line).clamped_to(remaining)
                discounts[index] = discounts[index] + cut
                taken = taken + cut
            if taken.is_positive:
                adjustments.append(Adjustment(rule.label, "line discount", taken))

        # Stage 3: invoice-scoped discounts on the running net, apportioned back to lines.
        for rule in (r for r in self._discounts if r.scope is DiscountScope.INVOICE):
            net_now = sum_money((g - d for g, d in zip(gross, discounts)), zero)
            cut = rule.compute(net_now).clamped_to(net_now)
            if not cut.is_positive:
                continue
            weights = [(g - d).minor for g, d in zip(gross, discounts)]
            for index, share in enumerate(apportion(cut, weights)):
                discounts[index] = discounts[index] + share
            adjustments.append(Adjustment(rule.label, "invoice discount", cut))

        # Stage 4: tax, per line, on the post-discount net.
        taxes = [zero for _ in self._lines]
        for rule in self._taxes:
            charged = zero
            for index, line in enumerate(self._lines):
                net = gross[index] - discounts[index]
                amount = apply_rate(net, rule.rate_for(line))
                taxes[index] = taxes[index] + amount
                charged = charged + amount
            adjustments.append(Adjustment(rule.label, "tax", charged))

        totals = tuple(
            LineTotal(line, gross[i], discounts[i], taxes[i]) for i, line in enumerate(self._lines)
        )
        return Invoice(
            self._number, self._customer, self._issued_on, totals,
            tuple(adjustments), self._currency,
        )


# Subscriptions and proration
# -----------------------------------------------------------------------------


def add_months(anchor: date, months: int) -> date:
    """Month arithmetic that clamps: 31 Jan plus one month is 28 or 29 Feb."""
    total = anchor.month - 1 + months
    year, month = anchor.year + total // 12, total % 12 + 1
    return date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True, slots=True)
class BillingPeriod:
    """Half-open [start, end). A 31-day month and a 28-day month are genuinely different."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise InvalidInvoiceError(f"empty billing period {self.start}..{self.end}")

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    def days_remaining(self, effective: date) -> int:
        if not self.start <= effective < self.end:
            raise ProrationError(f"{effective} is outside {self.start}..{self.end}")
        return (self.end - effective).days

    def next(self) -> BillingPeriod:
        return BillingPeriod(self.end, add_months(self.end, 1))


@dataclass(frozen=True, slots=True)
class Plan:
    id: str
    name: str
    price: Money


class ProrationPolicy(ABC):
    """What varies: whether a mid-cycle change is charged by the day or not at all."""

    label: str

    @abstractmethod
    def portion(self, price: Money, period: BillingPeriod, effective: date) -> Money: ...


@dataclass(frozen=True, slots=True)
class DailyProration(ProrationPolicy):
    """Charge for the days actually used. The ratio is Decimal; the result is whole cents."""

    label: str = "daily proration"

    def portion(self, price: Money, period: BillingPeriod, effective: date) -> Money:
        ratio = Decimal(period.days_remaining(effective)) / Decimal(period.days)
        return apply_rate(price, ratio)


@dataclass(frozen=True, slots=True)
class NoProration(ProrationPolicy):
    """Upgrades charge a full period immediately; downgrades wait for renewal."""

    label: str = "no proration"

    def portion(self, price: Money, period: BillingPeriod, effective: date) -> Money:
        period.days_remaining(effective)  # still validate the date is in the period
        return price


@dataclass
class Subscription:
    id: str
    customer: str
    plan: Plan
    period: BillingPeriod
    active: bool = True


class SubscriptionBiller:
    """Owns subscriptions, generates their recurring invoices, and prices plan changes."""

    def __init__(
        self,
        proration: ProrationPolicy,
        taxes: Sequence[TaxRule] = (),
        currency: str = "USD",
    ) -> None:
        self._proration = proration
        self._taxes = list(taxes)
        self._currency = currency
        self._subscriptions: dict[str, Subscription] = {}
        self._invoices: list[Invoice] = []
        self._issued: dict[tuple[str, date], Invoice] = {}
        self._numbers = itertools.count(1)
        self._ids = itertools.count(1)
        # A billing run and a customer-initiated plan change can land at the same instant; both
        # read and advance a subscription's period, so they serialise on one lock.
        self._lock = threading.RLock()

    def subscribe(self, customer: str, plan: Plan, start: date) -> Subscription:
        with self._lock:
            subscription = Subscription(
                f"sub_{next(self._ids)}", customer, plan,
                BillingPeriod(start, add_months(start, 1)),
            )
            self._subscriptions[subscription.id] = subscription
            return subscription

    def _number(self, on: date) -> str:
        return f"INV-{on.year}-{next(self._numbers):04d}"

    def _builder(self, customer: str, on: date) -> InvoiceBuilder:
        builder = InvoiceBuilder(self._number(on), customer, on, self._currency)
        for tax in self._taxes:
            builder.with_tax(tax)
        return builder

    def change_plan(self, subscription_id: str, new_plan: Plan, effective: date) -> Invoice:
        """Credit the unused remainder of the old plan, charge the remainder of the new one."""
        with self._lock:
            subscription = self._subscriptions[subscription_id]
            period = subscription.period
            credit = self._proration.portion(subscription.plan.price, period, effective)
            charge = self._proration.portion(new_plan.price, period, effective)
            builder = self._builder(subscription.customer, effective)
            builder.add_line(
                LineItem(f"{new_plan.name} ({period.days_remaining(effective)} days)", 1, charge)
            )
            if credit.is_positive:
                # A credit is a negative-priced line, not a discount: it is not subject to a
                # coupon and it carries the tax treatment of the plan it reverses.
                builder.add_line(
                    LineItem(f"unused {subscription.plan.name}", 1, Money(-credit.minor,
                                                                         credit.currency))
                )
            invoice = builder.build()
            invoice.transition_to(InvoiceStatus.ISSUED)
            subscription.plan = new_plan
            self._invoices.append(invoice)
            return invoice

    def run_billing(self, as_of: date) -> list[Invoice]:
        """Issue one invoice per elapsed period per active subscription. Safe to re-run."""
        generated: list[Invoice] = []
        with self._lock:
            for subscription in self._subscriptions.values():
                while subscription.active and subscription.period.end <= as_of:
                    key = (subscription.id, subscription.period.start)
                    if key not in self._issued:
                        invoice = self._recurring_invoice(subscription)
                        self._issued[key] = invoice
                        self._invoices.append(invoice)
                        generated.append(invoice)
                    subscription.period = subscription.period.next()
        return generated

    def _recurring_invoice(self, subscription: Subscription) -> Invoice:
        period = subscription.period
        invoice = (
            self._builder(subscription.customer, period.end)
            .add_line(
                LineItem(f"{subscription.plan.name} {period.start}..{period.end}", 1,
                         subscription.plan.price, category="subscription")
            )
            .build()
        )
        invoice.transition_to(InvoiceStatus.ISSUED)
        return invoice

    @property
    def invoices(self) -> tuple[Invoice, ...]:
        with self._lock:
            return tuple(self._invoices)


# Demo
# -----------------------------------------------------------------------------


def _print_invoice(invoice: Invoice) -> None:
    print(f"  {invoice.number}  {invoice.customer}  {invoice.issued_on}")
    for total in invoice.totals:
        cut = f"-{total.discount}" if total.discount.is_positive else ""
        print(
            f"    {total.line.description:<34} {total.gross:>12}"
            f"  {cut:>13}  tax {total.tax:>10}"
        )
    for adjustment in invoice.adjustments:
        print(f"    [{adjustment.stage:<17}] {adjustment.label:<22} {adjustment.amount:>12}")
    print(f"    {'net':<34} {invoice.net:>12}")
    print(f"    {'total':<34} {invoice.total:>12}")


def demo() -> None:
    print("== a built invoice, discounts before tax ==")
    vat = CategoryRateTax("VAT", {"standard": Decimal("0.20"), "books": Decimal("0.00")})
    invoice = (
        InvoiceBuilder("INV-2026-0001", "Acme Ltd", date(2026, 3, 1))
        .add_line(LineItem("Widget", 12, Money(9_99)))
        .add_line(LineItem("Manual", 2, Money(24_50), category="books"))
        .add_line(LineItem("Onsite install", 1, Money(150_00)))
        .with_discount(VolumeDiscount("bulk widgets 10+", 10, Decimal("0.10")))
        .with_discount(PercentageDiscount("SPRING10", Decimal("0.10")))
        .with_tax(vat)
        .build()
    )
    _print_invoice(invoice)
    assert invoice.gross == Money(119_88) + Money(49_00) + Money(150_00)
    assert invoice.total == invoice.net + invoice.tax_total
    assert invoice.discount_total == sum_money(
        (t.discount for t in invoice.totals), Money(0)
    )

    print("\n== order matters: tax is charged on the discounted base ==")
    books = next(t for t in invoice.totals if t.line.category == "books")
    widgets = next(t for t in invoice.totals if t.line.description == "Widget")
    print(f"  books line taxed at 0%: net {books.net}, tax {books.tax}")
    print(f"  widget line net {widgets.net} after bulk + coupon, tax {widgets.tax}")
    assert books.tax == Money(0), "a zero-rated line must not pick up the standard rate"
    assert widgets.tax == apply_rate(widgets.net, Decimal("0.20"))
    taxed_before_discount = apply_rate(widgets.gross, Decimal("0.20"))
    print(f"  taxing before the discount would have charged {taxed_before_discount} instead")
    assert taxed_before_discount.minor > widgets.tax.minor

    print("\n== a fixed discount cannot make an invoice negative ==")
    small = (
        InvoiceBuilder("INV-2026-0002", "Tiny Co", date(2026, 3, 1))
        .add_line(LineItem("Sticker", 1, Money(2_00)))
        .with_discount(FixedAmountDiscount("GOODWILL", Money(50_00)))
        .with_tax(FlatRateTax("sales tax", Decimal("0.0825")))
        .build()
    )
    print(f"  gross {small.gross}, discount {small.discount_total}, total {small.total}")
    assert small.total == Money(0) and small.discount_total == Money(2_00)

    print("\n== recurring subscriptions ==")
    basic = Plan("basic", "Basic", Money(30_00))
    pro = Plan("pro", "Pro", Money(90_00))
    biller = SubscriptionBiller(DailyProration(), taxes=[ReverseChargeTax()])
    subscription = biller.subscribe("Acme Ltd", basic, date(2026, 1, 1))
    issued = biller.run_billing(date(2026, 4, 15))
    print(f"  {len(issued)} invoices for Jan, Feb and Mar: "
          + ", ".join(f"{i.number} {i.total}" for i in issued))
    assert len(issued) == 3 and all(i.total == Money(30_00) for i in issued)
    assert biller.run_billing(date(2026, 4, 15)) == [], "a repeated run must issue nothing"

    print("\n== mid-cycle upgrade, prorated by the day ==")
    # The April period is 1..30 April; upgrading on the 16th leaves 15 of 30 days.
    upgrade = biller.change_plan(subscription.id, pro, date(2026, 4, 16))
    _print_invoice(upgrade)
    assert upgrade.totals[0].gross == Money(45_00), "half of Pro"
    assert upgrade.totals[1].gross == Money(-15_00), "half of Basic credited back"
    assert upgrade.total == Money(30_00)
    assert subscription.plan is pro

    print("\n== the same change under a different policy ==")
    blunt = SubscriptionBiller(NoProration())
    other = blunt.subscribe("Tiny Co", basic, date(2026, 1, 1))
    blunt.run_billing(date(2026, 4, 15))
    blunt_invoice = blunt.change_plan(other.id, pro, date(2026, 4, 16))
    print(f"  no-proration upgrade charges {blunt_invoice.total} instead of 30.00 USD")
    assert blunt_invoice.total == Money(60_00)  # full 90.00 charged, full 30.00 credited

    print("\n== invoice lifecycle ==")
    invoice.transition_to(InvoiceStatus.ISSUED)
    invoice.transition_to(InvoiceStatus.PAID)
    try:
        invoice.transition_to(InvoiceStatus.VOID)
    except InvoiceStateError as exc:
        print(f"  cannot void a paid invoice: {exc}")
    try:
        BillingPeriod(date(2026, 4, 1), date(2026, 5, 1)).days_remaining(date(2026, 6, 1))
    except ProrationError as exc:
        print(f"  proration outside the period refused: {exc}")
    print("all invariants held")


if __name__ == "__main__":
    demo()
