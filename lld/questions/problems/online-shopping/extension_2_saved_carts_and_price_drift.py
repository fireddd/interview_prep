"""Extension 2 (Senior) — saved carts, a live price book, and price drift at checkout.

What this adds
--------------
The core cart copies ``product.price`` into the ``CartLine`` at add-time and never looks at
it again, so the price the customer saw is whatever it was the moment they clicked. That is
fine for a cart that lives for ninety seconds. It is wrong for a cart saved on Friday and
checked out on Monday.

This extension introduces:

* ``PriceBook`` — the live, versioned authority for what a sku costs right now. The catalog
  keeps describing products; the price book decides what they cost.
* ``SavedCart`` — a cart plus a *quote*: the unit prices the customer was shown, and when.
* ``PriceLockPolicy`` — the rule that reconciles quote against live price at checkout:
  a drop is always passed to the customer, a rise inside the honour window is absorbed by
  the store, a rise outside it is refused and forces a re-quote.
* ``SavedCartCheckout`` — a facade that reprices, then delegates to the unmodified
  ``CheckoutService``.

Client-contract delta
---------------------
Additive for existing callers: a plain ``Cart`` through ``CheckoutService.checkout`` behaves
exactly as before. Callers who opt into ``SavedCartCheckout`` accept three new terms:

1. ``checkout`` may now raise ``PriceChangedError`` *before* any stock or money moves. The
   caller must be prepared to re-quote and ask the customer again.
2. ``CartLine.unit_price`` is rewritten in place by repricing. Everything downstream —
   ``PercentOffCategoryRule``, ``BuyNGetOneFreeRule``, the 50% promotion cap, tax — is
   computed from the *charged* price, not the quoted one. A quoted-price line that dropped
   also shrinks the free unit that BOGO gives away.
3. The reconciliation ledger (``RepriceOutcome``) is part of the result, not a log line:
   the amount the store absorbed is money someone has to account for.

Repricing happens in the facade rather than as a ``CheckoutStep`` on purpose:
``PricingContext`` is a slots dataclass built inside ``CheckoutService`` with no field for a
quote, and inventing one would mean editing the core. Composition before the pipeline gets
the same ordering guarantee without touching it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from solution import (
    AlwaysApproveGateway,
    Cart,
    Catalog,
    CheckoutService,
    FlatRateShipping,
    InventoryView,
    Money,
    Order,
    Product,
    ShopError,
    ZERO,
    build_service,
    sum_money,
)

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class PriceChangedError(ShopError):
    """Raised when a saved cart's quote is too stale to honour a price increase."""

    def __init__(self, message: str, drifts: list[PriceDrift]) -> None:
        super().__init__(message)
        self.drifts = drifts


# ---------------------------------------------------------------------------
# Deterministic clock
# ---------------------------------------------------------------------------


class ManualClock:
    """Seconds since an arbitrary epoch, advanced explicitly. No wall clock in tests."""

    def __init__(self, start: int = 0) -> None:
        self._now = start

    def now(self) -> int:
        return self._now

    def advance(self, seconds: int) -> int:
        self._now += seconds
        return self._now


# ---------------------------------------------------------------------------
# Price book: the live authority
# ---------------------------------------------------------------------------


class PriceBook:
    """Current prices, with a version that bumps on every write.

    The version is the cheap way for a saved cart to know *whether* to bother comparing.
    """

    def __init__(self, prices: Mapping[str, Money] | None = None) -> None:
        self._prices: dict[str, Money] = dict(prices or {})
        self._version = 1

    @property
    def version(self) -> int:
        return self._version

    def price_of(self, sku: str) -> Money | None:
        return self._prices.get(sku)

    def set_price(self, sku: str, price: Money) -> int:
        if self._prices.get(sku) != price:
            self._prices[sku] = price
            self._version += 1
        return self._version

    @classmethod
    def from_catalog_products(cls, products: list[Product]) -> PriceBook:
        return cls({p.sku: p.price for p in products})


# ---------------------------------------------------------------------------
# Saved carts and the quote they carry
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PriceDrift:
    sku: str
    quoted: Money
    live: Money

    @property
    def delta(self) -> Money:
        """Positive when the live price is higher than what the customer was shown."""
        return self.live - self.quoted


@dataclass(slots=True)
class SavedCart:
    """A cart the customer parked, plus the prices they were shown when they parked it."""

    cart: Cart
    quoted_unit_price: dict[str, Money] = field(default_factory=dict)
    quoted_at: int = 0
    quoted_version: int = 0

    @classmethod
    def quote(cls, cart: Cart, book: PriceBook, clock: ManualClock) -> SavedCart:
        saved = cls(cart, {}, clock.now(), book.version)
        saved.requote(book, clock)
        return saved

    def requote(self, book: PriceBook, clock: ManualClock) -> SavedCart:
        """Re-show the customer today's prices. Lines are repriced to live immediately."""
        self.quoted_unit_price = {}
        for line in self.cart.lines:
            live = book.price_of(line.sku)
            if live is None:
                raise ShopError(f"no live price for {line.sku!r}")
            line.unit_price = live
            self.quoted_unit_price[line.sku] = live
        self.quoted_at = clock.now()
        self.quoted_version = book.version
        return self

    @property
    def quoted_subtotal(self) -> Money:
        total = ZERO
        for line in self.cart.lines:
            quoted = self.quoted_unit_price.get(line.sku, line.unit_price)
            total = total + quoted * line.quantity
        return total


# ---------------------------------------------------------------------------
# Reconciling quote against live price
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class RepriceOutcome:
    """What repricing did. Not a log line — ``absorbed`` is real money owed by the store."""

    reduced: list[PriceDrift] = field(default_factory=list)
    honoured: list[PriceDrift] = field(default_factory=list)
    fresh: list[str] = field(default_factory=list)

    @property
    def passed_to_customer(self) -> Money:
        """Total the customer saves because prices fell after they were quoted."""
        return sum_money(d.quoted - d.live for d in self.reduced)

    @property
    def absorbed(self) -> Money:
        """Total the store eats to honour a stale quote through a price rise."""
        return sum_money(d.live - d.quoted for d in self.honoured)

    @property
    def clean(self) -> bool:
        return not self.reduced and not self.honoured and not self.fresh


class PriceLockPolicy:
    """Quoted price is a promise with an expiry; a lower live price is never withheld.

    A drop and a rise are deliberately asymmetric. Charging more than the shown price is a
    consumer-law problem, so it is refused past the window rather than silently applied.
    Charging less than the shown price is never a complaint, so no window guards it.
    """

    def __init__(self, honour_window_seconds: int) -> None:
        self.honour_window_seconds = honour_window_seconds

    def reprice(self, saved: SavedCart, book: PriceBook, clock: ManualClock) -> RepriceOutcome:
        age = clock.now() - saved.quoted_at
        outcome = RepriceOutcome()
        expired: list[PriceDrift] = []

        for line in saved.cart.lines:
            live = book.price_of(line.sku)
            if live is None:
                raise ShopError(f"no live price for {line.sku!r}")
            quoted = saved.quoted_unit_price.get(line.sku)
            if quoted is None:
                # Added to the saved cart after the quote — it was never promised a price.
                outcome.fresh.append(line.sku)
                line.unit_price = live
                continue
            drift = PriceDrift(line.sku, quoted, live)
            if live < quoted:
                outcome.reduced.append(drift)
                line.unit_price = live
            elif live > quoted:
                if age <= self.honour_window_seconds:
                    outcome.honoured.append(drift)
                    line.unit_price = quoted
                else:
                    expired.append(drift)
            else:
                line.unit_price = quoted

        if expired:
            detail = ", ".join(f"{d.sku} {d.quoted} -> {d.live}" for d in expired)
            raise PriceChangedError(
                f"quote is {age}s old (window {self.honour_window_seconds}s); prices rose: {detail}",
                expired,
            )
        return outcome


@dataclass(frozen=True, slots=True)
class SavedCartOrder:
    order: Order
    reprice: RepriceOutcome


class SavedCartCheckout:
    """Reprice, then hand a plain Cart to the untouched CheckoutService."""

    def __init__(
        self,
        service: CheckoutService,
        book: PriceBook,
        policy: PriceLockPolicy,
        clock: ManualClock,
    ) -> None:
        self._service = service
        self._book = book
        self._policy = policy
        self._clock = clock

    def checkout(self, saved: SavedCart, coupon: str | None = None) -> SavedCartOrder:
        outcome = self._policy.reprice(saved, self._book, self._clock)
        order = self._service.checkout(saved.cart, coupon=coupon)
        return SavedCartOrder(order, outcome)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

PRODUCTS = [
    Product("TEE-01", "Cotton T-shirt", Money.of(799), "apparel"),
    Product("JNS-02", "Denim jeans", Money.of(2499), "apparel"),
    Product("MUG-03", "Ceramic mug", Money.of(299), "home"),
    Product("LMP-04", "Desk lamp", Money.of(1599), "home"),
]

HOUR = 3600


def main() -> None:
    catalog = Catalog(PRODUCTS)
    inventory = InventoryView({"TEE-01": 10, "JNS-02": 5, "MUG-03": 20, "LMP-04": 3})
    book = PriceBook.from_catalog_products(PRODUCTS)
    clock = ManualClock(start=0)
    policy = PriceLockPolicy(honour_window_seconds=HOUR)

    service = build_service(
        AlwaysApproveGateway(), FlatRateShipping(Money.of(99), free_above=Money.of(3000)), inventory
    )
    checkout = SavedCartCheckout(service, book, policy, clock)

    assert book.version == 1
    assert book.price_of("MUG-03") == Money(29900)

    # --- A price drop is always passed on, and it moves the promotions too ---
    cart_a = Cart("cust-201")
    cart_a.add(catalog.get("TEE-01"), 2)
    cart_a.add(catalog.get("MUG-03"), 3)
    saved_a = SavedCart.quote(cart_a, book, clock)
    assert saved_a.quoted_subtotal == Money(249500), saved_a.quoted_subtotal  # 1598 + 897
    assert saved_a.quoted_version == 1

    clock.advance(100)
    book.set_price("MUG-03", Money.of(249))
    assert book.version == 2

    result_a = checkout.checkout(saved_a)
    order_a, repriced_a = result_a.order, result_a.reprice
    assert [d.sku for d in repriced_a.reduced] == ["MUG-03"], repriced_a.reduced
    assert repriced_a.honoured == [], repriced_a.honoured
    assert repriced_a.passed_to_customer == Money(5000), repriced_a.passed_to_customer  # 50.00 x1 unit
    assert repriced_a.absorbed == ZERO
    # Charged subtotal is the live one: 1598.00 + 3 x 249.00 = 2345.00, not the quoted 2495.00.
    assert order_a.subtotal == Money(234500), order_a.subtotal
    labels_a = [d.label for d in order_a.discounts]
    assert labels_a == ["10% off apparel", "buy 2 get 1 free on MUG-03"], labels_a
    amounts_a = [d.amount for d in order_a.discounts]
    # The free mug is worth the NEW price, 249.00 — the promotion followed the reprice.
    assert amounts_a == [Money(15980), Money(24900)], amounts_a
    assert order_a.shipping == Money(9900), order_a.shipping
    assert order_a.tax == Money(34852), order_a.tax  # 18% of 1936.20
    assert order_a.total == Money(238372), order_a.total
    print(
        f"drop honoured: quoted {saved_a.quoted_subtotal} -> charged {order_a.subtotal}, "
        f"free unit now worth {amounts_a[1]}, total {order_a.total}"
    )

    # --- A rise inside the window is absorbed by the store ------------------
    cart_b = Cart("cust-202")
    cart_b.add(catalog.get("JNS-02"), 1)
    saved_b = SavedCart.quote(cart_b, book, clock)
    assert saved_b.quoted_unit_price["JNS-02"] == Money(249900)

    clock.advance(1000)  # still inside the 3600s window
    book.set_price("JNS-02", Money.of(2799))

    result_b = checkout.checkout(saved_b, coupon="SAVE200")
    order_b, repriced_b = result_b.order, result_b.reprice
    assert [d.sku for d in repriced_b.honoured] == ["JNS-02"], repriced_b.honoured
    assert repriced_b.absorbed == Money(30000), repriced_b.absorbed  # 300.00 the store eats
    assert order_b.subtotal == Money(249900), order_b.subtotal  # the shown price, not the live one
    labels_b = [d.label for d in order_b.discounts]
    assert labels_b == ["10% off apparel", "coupon SAVE200"], labels_b
    assert order_b.tax == Money(36884), order_b.tax
    assert order_b.total == Money(251694), order_b.total
    print(
        f"rise honoured inside window: live {book.price_of('JNS-02')} but charged "
        f"{order_b.subtotal}; store absorbed {repriced_b.absorbed}"
    )

    # --- A rise outside the window is refused, before stock or money move ---
    cart_c = Cart("cust-203")
    cart_c.add(catalog.get("LMP-04"), 1)
    saved_c = SavedCart.quote(cart_c, book, clock)
    lamps_before = inventory.available("LMP-04")

    clock.advance(2 * HOUR)
    book.set_price("LMP-04", Money.of(1899))

    try:
        checkout.checkout(saved_c)
        raise AssertionError("a stale quote through a price rise must not silently charge more")
    except PriceChangedError as exc:
        assert [d.sku for d in exc.drifts] == ["LMP-04"], exc.drifts
        assert exc.drifts[0].delta == Money(30000), exc.drifts[0].delta
        print(f"stale quote refused: {exc}")

    assert inventory.available("LMP-04") == lamps_before, "a refused checkout must not take stock"
    line_c = saved_c.cart.lines[0]
    assert line_c.unit_price == Money(159900), line_c.unit_price  # cart untouched, still quotable

    # --- Re-quoting is the recovery path -----------------------------------
    saved_c.requote(book, clock)
    assert saved_c.quoted_unit_price["LMP-04"] == Money(189900)
    assert saved_c.quoted_subtotal == Money(189900), saved_c.quoted_subtotal
    result_c = checkout.checkout(saved_c)
    assert result_c.reprice.clean is True, result_c.reprice
    assert result_c.order.subtotal == Money(189900), result_c.order.subtotal
    assert inventory.available("LMP-04") == lamps_before - 1
    print(f"after re-quote: charged {result_c.order.subtotal}, total {result_c.order.total}")

    # --- An item added after the quote was never promised a price ----------
    cart_d = Cart("cust-204")
    cart_d.add(catalog.get("TEE-01"), 1)
    saved_d = SavedCart.quote(cart_d, book, clock)
    book.set_price("MUG-03", Money.of(279))
    cart_d.add(catalog.get("MUG-03"), 1)  # catalog still says 299.00; the book says 279.00
    assert cart_d.lines[1].unit_price == Money(29900)

    result_d = checkout.checkout(saved_d)
    assert result_d.reprice.fresh == ["MUG-03"], result_d.reprice.fresh
    assert result_d.reprice.honoured == [] and result_d.reprice.reduced == []
    assert cart_d.lines[1].unit_price == Money(27900), cart_d.lines[1].unit_price
    assert result_d.order.subtotal == Money(79900 + 27900), result_d.order.subtotal
    print(f"post-quote addition priced live: MUG-03 at {cart_d.lines[1].unit_price}")

    # --- Repricing twice is idempotent -------------------------------------
    cart_e = Cart("cust-205")
    cart_e.add(catalog.get("TEE-01"), 2)
    saved_e = SavedCart.quote(cart_e, book, clock)
    book.set_price("TEE-01", Money.of(699))
    first = policy.reprice(saved_e, book, clock)
    second = policy.reprice(saved_e, book, clock)
    assert first.passed_to_customer == Money(10000), first.passed_to_customer
    assert second.passed_to_customer == Money(10000), second.passed_to_customer
    assert cart_e.subtotal == Money(139800), cart_e.subtotal
    print(f"reprice is idempotent: subtotal stays {cart_e.subtotal} across two passes")

    # --- Totals still reconcile exactly in minor units ---------------------
    for order in (order_a, order_b, result_c.order, result_d.order):
        expected = (
            order.subtotal
            - sum_money(d.amount for d in order.discounts)
            + order.shipping
            + order.tax
        )
        assert order.total == expected, (order.order_id, order.total, expected)
    print("all four orders reconcile exactly; no float touched a price")

    print("extension 2 ok")


if __name__ == "__main__":
    main()
