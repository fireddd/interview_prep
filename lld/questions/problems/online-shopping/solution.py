"""Online Shopping — catalog, cart, and a checkout pipeline with pluggable pricing rules.

Central abstraction: `CheckoutService`, which orchestrates an ordered list of `CheckoutStep`s
(validate stock, price, promote, tax, ship, pay, place) over a mutable `PricingContext`. Pricing
itself is a chain of `PricingRule`s so a new promotion is a new class, never an edit.

Patterns: Strategy (PricingRule, ShippingCalculator, PaymentGateway), Chain of Responsibility
(the checkout pipeline), State machine (OrderStatus), Builder-ish immutable Money value object.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ShopError(Exception):
    """Base class for storefront failures."""


class ProductNotFoundError(ShopError):
    """Raised when a sku is not in the catalog."""


class OutOfStockError(ShopError):
    """Raised when the requested quantity exceeds available inventory."""


class EmptyCartError(ShopError):
    """Raised when checkout is attempted on a cart with no lines."""


class PaymentDeclinedError(ShopError):
    """Raised when the payment gateway refuses the charge."""


class OrderStateError(ShopError):
    """Raised on an illegal order state transition."""


# ---------------------------------------------------------------------------
# Money — integer minor units, because floats do not belong in a checkout
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, order=True)
class Money:
    minor: int  # paise / cents
    currency: str = "INR"

    @classmethod
    def of(cls, major: str | int | float, currency: str = "INR") -> Money:
        quantised = (Decimal(str(major)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return cls(int(quantised), currency)

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor + other.minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.minor - other.minor, self.currency)

    def __mul__(self, factor: int) -> Money:
        return Money(self.minor * factor, self.currency)

    def percent(self, pct: Decimal) -> Money:
        """Rounded half-up, once, at the point of application. Never chain percentages."""
        value = (Decimal(self.minor) * pct / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return Money(int(value), self.currency)

    def _same(self, other: Money) -> None:
        if self.currency != other.currency:
            raise ShopError(f"currency mismatch: {self.currency} vs {other.currency}")

    def __str__(self) -> str:
        return f"{self.currency} {self.minor / 100:.2f}"


ZERO = Money(0)

# Module-level so order ids stay unique and deterministic even across several service instances.
_ORDER_IDS = itertools.count(1)


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Product:
    sku: str
    title: str
    price: Money
    category: str


class Catalog:
    """Read-mostly product store with a trivial category index."""

    def __init__(self, products: Iterable[Product] = ()) -> None:
        self._by_sku: dict[str, Product] = {}
        self._by_category: dict[str, list[str]] = {}
        for product in products:
            self.add(product)

    def add(self, product: Product) -> None:
        self._by_sku[product.sku] = product
        self._by_category.setdefault(product.category, []).append(product.sku)

    def get(self, sku: str) -> Product:
        try:
            return self._by_sku[sku]
        except KeyError:
            raise ProductNotFoundError(f"no product {sku!r}") from None

    def in_category(self, category: str) -> list[Product]:
        return [self._by_sku[s] for s in self._by_category.get(category, ())]


class InventoryView:
    """Just enough inventory for checkout: available counts and an atomic decrement.

    Thread safety: the lock exists because two carts can check out the last unit at the same
    time. Check-and-decrement must be one critical section or the store oversells.
    """

    def __init__(self, counts: dict[str, int] | None = None) -> None:
        self._counts: dict[str, int] = dict(counts or {})
        self._lock = threading.Lock()

    def available(self, sku: str) -> int:
        with self._lock:
            return self._counts.get(sku, 0)

    def restock(self, sku: str, quantity: int) -> None:
        with self._lock:
            self._counts[sku] = self._counts.get(sku, 0) + quantity

    def take(self, lines: Sequence[CartLine]) -> None:
        """All-or-nothing decrement across every line in the order."""
        with self._lock:
            for line in lines:
                have = self._counts.get(line.sku, 0)
                if have < line.quantity:
                    raise OutOfStockError(f"{line.sku}: wanted {line.quantity}, {have} in stock")
            for line in lines:
                self._counts[line.sku] -= line.quantity


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class CartLine:
    sku: str
    title: str
    unit_price: Money
    quantity: int
    category: str

    @property
    def subtotal(self) -> Money:
        return self.unit_price * self.quantity


class Cart:
    """Per-customer line items. Not shared across threads, so no lock here on purpose."""

    def __init__(self, customer_id: str) -> None:
        self.customer_id = customer_id
        self._lines: dict[str, CartLine] = {}

    def add(self, product: Product, quantity: int = 1) -> CartLine:
        if quantity <= 0:
            raise ShopError("quantity must be positive")
        line = self._lines.get(product.sku)
        if line is None:
            line = self._lines[product.sku] = CartLine(
                product.sku, product.title, product.price, 0, product.category
            )
        line.quantity += quantity
        return line

    def remove(self, sku: str) -> bool:
        return self._lines.pop(sku, None) is not None

    @property
    def lines(self) -> list[CartLine]:
        return list(self._lines.values())

    @property
    def subtotal(self) -> Money:
        total = ZERO
        for line in self._lines.values():
            total = total + line.subtotal
        return total

    def __len__(self) -> int:
        return len(self._lines)


# ---------------------------------------------------------------------------
# Pricing: the variation point
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Discount:
    label: str
    amount: Money


@dataclass(slots=True)
class PricingContext:
    """Mutable accumulator threaded through the pipeline. Each step writes its own field only."""

    cart: Cart
    coupon: str | None = None
    discounts: list[Discount] = field(default_factory=list)
    shipping: Money = ZERO
    tax: Money = ZERO

    @property
    def subtotal(self) -> Money:
        return self.cart.subtotal

    @property
    def discount_total(self) -> Money:
        total = ZERO
        for discount in self.discounts:
            total = total + discount.amount
        return total

    @property
    def taxable_base(self) -> Money:
        return self.subtotal - self.discount_total

    @property
    def total(self) -> Money:
        return self.taxable_base + self.shipping + self.tax


class PricingRule(ABC):
    """One promotion. Rules are ordered and each sees the discounts already applied."""

    @abstractmethod
    def applies(self, ctx: PricingContext) -> bool: ...

    @abstractmethod
    def apply(self, ctx: PricingContext) -> Discount: ...

    @property
    def label(self) -> str:
        return type(self).__name__


class PercentOffCategoryRule(PricingRule):
    """Seasonal category sale: N percent off every line in one category."""

    def __init__(self, category: str, percent: Decimal) -> None:
        self.category = category
        self.percent = percent

    def applies(self, ctx: PricingContext) -> bool:
        return any(line.category == self.category for line in ctx.cart.lines)

    def apply(self, ctx: PricingContext) -> Discount:
        base = ZERO
        for line in ctx.cart.lines:
            if line.category == self.category:
                base = base + line.subtotal
        return Discount(f"{self.percent}% off {self.category}", base.percent(self.percent))


class BuyNGetOneFreeRule(PricingRule):
    """Cheapest-unit-free mechanics on a single sku, applied per group of N."""

    def __init__(self, sku: str, group_size: int = 3) -> None:
        self.sku = sku
        self.group_size = group_size

    def _line(self, ctx: PricingContext) -> CartLine | None:
        return next((l for l in ctx.cart.lines if l.sku == self.sku), None)

    def applies(self, ctx: PricingContext) -> bool:
        line = self._line(ctx)
        return line is not None and line.quantity >= self.group_size

    def apply(self, ctx: PricingContext) -> Discount:
        line = self._line(ctx)
        assert line is not None  # guarded by applies()
        free_units = line.quantity // self.group_size
        return Discount(f"buy {self.group_size - 1} get 1 free on {self.sku}", line.unit_price * free_units)


class CouponRule(PricingRule):
    """Flat amount off, gated on a coupon code and a minimum spend."""

    def __init__(self, code: str, amount: Money, minimum: Money) -> None:
        self.code = code
        self.amount = amount
        self.minimum = minimum

    def applies(self, ctx: PricingContext) -> bool:
        return ctx.coupon == self.code and ctx.taxable_base >= self.minimum

    def apply(self, ctx: PricingContext) -> Discount:
        return Discount(f"coupon {self.code}", self.amount)


class PricingEngine:
    """Applies rules in order, stopping non-stackable ones from compounding.

    Order matters and is explicit: a percent-off rule that ran after a flat coupon would
    discount a discounted number. Keeping the sequence in one place makes that reviewable.
    """

    def __init__(self, rules: Sequence[PricingRule], max_discount_percent: Decimal = Decimal(50)) -> None:
        self._rules = list(rules)
        self._cap = max_discount_percent

    def price(self, ctx: PricingContext) -> None:
        for rule in self._rules:
            if rule.applies(ctx):
                ctx.discounts.append(rule.apply(ctx))
        # Guard rail: stacked promotions must never make an order absurdly cheap.
        cap = ctx.subtotal.percent(self._cap)
        if ctx.discount_total > cap:
            ctx.discounts.append(Discount("promotion cap", cap - ctx.discount_total))


# ---------------------------------------------------------------------------
# Shipping and payment strategies
# ---------------------------------------------------------------------------


class ShippingCalculator(ABC):
    @abstractmethod
    def cost(self, ctx: PricingContext) -> Money: ...


class FlatRateShipping(ShippingCalculator):
    def __init__(self, rate: Money, free_above: Money) -> None:
        self.rate = rate
        self.free_above = free_above

    def cost(self, ctx: PricingContext) -> Money:
        return ZERO if ctx.taxable_base >= self.free_above else self.rate


class PerItemShipping(ShippingCalculator):
    def __init__(self, per_item: Money) -> None:
        self.per_item = per_item

    def cost(self, ctx: PricingContext) -> Money:
        return self.per_item * sum(line.quantity for line in ctx.cart.lines)


@dataclass(frozen=True, slots=True)
class PaymentResult:
    approved: bool
    transaction_id: str
    reason: str = ""


class PaymentGateway(ABC):
    @abstractmethod
    def charge(self, customer_id: str, amount: Money) -> PaymentResult: ...


class AlwaysApproveGateway(PaymentGateway):
    def __init__(self) -> None:
        self._ids = itertools.count(1)

    def charge(self, customer_id: str, amount: Money) -> PaymentResult:
        return PaymentResult(True, f"TXN-{next(self._ids):05d}")


class LimitGateway(PaymentGateway):
    """Second implementation: declines above a per-transaction ceiling."""

    def __init__(self, ceiling: Money) -> None:
        self.ceiling = ceiling
        self._ids = itertools.count(9000)

    def charge(self, customer_id: str, amount: Money) -> PaymentResult:
        if amount > self.ceiling:
            return PaymentResult(False, "", f"amount {amount} exceeds limit {self.ceiling}")
        return PaymentResult(True, f"TXN-{next(self._ids):05d}")


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


class OrderStatus(Enum):
    PLACED = "placed"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


_LEGAL_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PLACED: frozenset({OrderStatus.SHIPPED, OrderStatus.CANCELLED}),
    OrderStatus.SHIPPED: frozenset({OrderStatus.DELIVERED}),
    OrderStatus.DELIVERED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}


@dataclass(slots=True)
class Order:
    order_id: str
    customer_id: str
    lines: list[CartLine]
    discounts: list[Discount]
    subtotal: Money
    shipping: Money
    tax: Money
    total: Money
    transaction_id: str
    status: OrderStatus = OrderStatus.PLACED

    def transition_to(self, target: OrderStatus) -> None:
        if target not in _LEGAL_TRANSITIONS[self.status]:
            raise OrderStateError(f"cannot move order {self.order_id} from {self.status.value} to {target.value}")
        self.status = target


# ---------------------------------------------------------------------------
# Checkout pipeline (Chain of Responsibility)
# ---------------------------------------------------------------------------


class CheckoutStep(ABC):
    """One stage of checkout. Steps run in order and mutate the shared context."""

    @abstractmethod
    def run(self, ctx: PricingContext) -> None: ...

    @property
    def name(self) -> str:
        return type(self).__name__


class ValidateCartStep(CheckoutStep):
    def run(self, ctx: PricingContext) -> None:
        if len(ctx.cart) == 0:
            raise EmptyCartError("cannot check out an empty cart")


class ApplyPricingStep(CheckoutStep):
    def __init__(self, engine: PricingEngine) -> None:
        self._engine = engine

    def run(self, ctx: PricingContext) -> None:
        self._engine.price(ctx)


class ShippingStep(CheckoutStep):
    def __init__(self, calculator: ShippingCalculator) -> None:
        self._calculator = calculator

    def run(self, ctx: PricingContext) -> None:
        ctx.shipping = self._calculator.cost(ctx)


class TaxStep(CheckoutStep):
    def __init__(self, percent: Decimal) -> None:
        self.percent = percent

    def run(self, ctx: PricingContext) -> None:
        ctx.tax = ctx.taxable_base.percent(self.percent)


class CheckoutService:
    """Runs the pipeline, then reserves stock and charges — in that order, deliberately."""

    def __init__(
        self,
        inventory: InventoryView,
        steps: Sequence[CheckoutStep],
        gateway: PaymentGateway,
    ) -> None:
        self._inventory = inventory
        self._steps = list(steps)
        self._gateway = gateway
        self._orders: dict[str, Order] = {}
        self._lock = threading.Lock()

    def checkout(self, cart: Cart, coupon: str | None = None) -> Order:
        ctx = PricingContext(cart, coupon=coupon)
        for step in self._steps:
            step.run(ctx)

        # Stock first, money second: an unpaid order is recoverable, an unshippable one is not.
        self._inventory.take(cart.lines)
        result = self._gateway.charge(cart.customer_id, ctx.total)
        if not result.approved:
            for line in cart.lines:  # compensating action; see README on why this is not atomic
                self._inventory.restock(line.sku, line.quantity)
            raise PaymentDeclinedError(result.reason)

        with self._lock:
            order = Order(
                order_id=f"ORD-{next(_ORDER_IDS):05d}",
                customer_id=cart.customer_id,
                lines=cart.lines,
                discounts=list(ctx.discounts),
                subtotal=ctx.subtotal,
                shipping=ctx.shipping,
                tax=ctx.tax,
                total=ctx.total,
                transaction_id=result.transaction_id,
            )
            self._orders[order.order_id] = order
        return order

    def order(self, order_id: str) -> Order:
        with self._lock:
            return self._orders[order_id]


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

PRODUCTS = [
    Product("TEE-01", "Cotton T-shirt", Money.of(799), "apparel"),
    Product("JNS-02", "Denim jeans", Money.of(2499), "apparel"),
    Product("MUG-03", "Ceramic mug", Money.of(299), "home"),
    Product("LMP-04", "Desk lamp", Money.of(1599), "home"),
]


def build_service(gateway: PaymentGateway, shipping: ShippingCalculator, inventory: InventoryView) -> CheckoutService:
    engine = PricingEngine(
        rules=[
            PercentOffCategoryRule("apparel", Decimal(10)),
            BuyNGetOneFreeRule("MUG-03", group_size=3),
            CouponRule("SAVE200", Money.of(200), minimum=Money.of(1000)),
        ]
    )
    return CheckoutService(
        inventory,
        steps=[ValidateCartStep(), ApplyPricingStep(engine), ShippingStep(shipping), TaxStep(Decimal(18))],
        gateway=gateway,
    )


def demo() -> None:
    catalog = Catalog(PRODUCTS)
    inventory = InventoryView({"TEE-01": 10, "JNS-02": 2, "MUG-03": 12, "LMP-04": 1})
    service = build_service(AlwaysApproveGateway(), FlatRateShipping(Money.of(99), free_above=Money.of(3000)), inventory)

    cart = Cart("cust-7")
    cart.add(catalog.get("TEE-01"), 2)
    cart.add(catalog.get("JNS-02"), 1)
    cart.add(catalog.get("MUG-03"), 3)
    print(f"cart for {cart.customer_id}: {len(cart)} lines, subtotal {cart.subtotal}")

    order = service.checkout(cart, coupon="SAVE200")
    for discount in order.discounts:
        print(f"  discount: {discount.label:<32} -{discount.amount}")
    print(f"  subtotal {order.subtotal} | shipping {order.shipping} | tax {order.tax} | total {order.total}")

    # Three independent rules all fired on one cart, which is the point of the chain.
    labels = [d.label for d in order.discounts]
    assert len(labels) == 3, labels
    assert any("apparel" in l for l in labels) and any("free" in l for l in labels) and any("SAVE200" in l for l in labels)
    print(f"{order.order_id}: {len(labels)} independent pricing rules stacked cleanly")

    # Arithmetic must close exactly: no float drift anywhere.
    expected = order.subtotal - sum_money(d.amount for d in order.discounts) + order.shipping + order.tax
    assert order.total == expected, f"{order.total} != {expected}"
    print(f"totals reconcile exactly in minor units: {order.total.minor} paise")

    # Stock actually moved.
    assert inventory.available("JNS-02") == 1, "one pair of jeans left"
    print(f"inventory after checkout: JNS-02 {inventory.available('JNS-02')}, MUG-03 {inventory.available('MUG-03')}")

    # --- order state machine ---------------------------------------------
    order.transition_to(OrderStatus.SHIPPED)
    order.transition_to(OrderStatus.DELIVERED)
    assert order.status is OrderStatus.DELIVERED
    print(f"{order.order_id} placed -> shipped -> delivered")

    try:
        order.transition_to(OrderStatus.CANCELLED)
        raise AssertionError("cancelling a delivered order must fail")
    except OrderStateError as exc:
        print(f"illegal transition blocked: {exc}")

    # --- edge case: last unit contention ----------------------------------
    greedy = Cart("cust-9")
    greedy.add(catalog.get("LMP-04"), 2)
    try:
        service.checkout(greedy)
        raise AssertionError("overselling the single lamp must fail")
    except OutOfStockError as exc:
        print(f"oversell blocked: {exc}")
    assert inventory.available("LMP-04") == 1, "a failed checkout must not consume stock"

    # --- edge case: declined payment rolls the stock back ------------------
    strict = build_service(LimitGateway(Money.of(1000)), PerItemShipping(Money.of(49)), inventory)
    rich = Cart("cust-3")
    rich.add(catalog.get("LMP-04"), 1)
    before = inventory.available("LMP-04")
    try:
        strict.checkout(rich)
        raise AssertionError("gateway ceiling should decline this")
    except PaymentDeclinedError as exc:
        print(f"payment declined: {exc}")
    assert inventory.available("LMP-04") == before, "declined payment must restock"
    print(f"compensating restock ran: LMP-04 back to {inventory.available('LMP-04')}")

    # --- edge case: empty cart --------------------------------------------
    try:
        service.checkout(Cart("cust-0"))
        raise AssertionError("empty cart should not reach pricing")
    except EmptyCartError as exc:
        print(f"empty cart rejected at step 1: {exc}")

    # --- swapping the shipping strategy changes the bill, nothing else ----
    per_item = build_service(AlwaysApproveGateway(), PerItemShipping(Money.of(49)), inventory)
    cart2 = Cart("cust-8")
    cart2.add(catalog.get("MUG-03"), 4)
    order2 = per_item.checkout(cart2)
    assert order2.shipping == Money.of(49) * 4, order2.shipping
    print(f"{order2.order_id} with PerItemShipping: shipping {order2.shipping}, total {order2.total}")

    print("all checkout invariants hold")


def sum_money(amounts: Iterable[Money]) -> Money:
    total = ZERO
    for amount in amounts:
        total = total + amount
    return total


if __name__ == "__main__":
    demo()
