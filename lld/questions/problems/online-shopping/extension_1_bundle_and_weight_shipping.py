"""Extension 1 (SDE-1) — a bundle promotion and a weight-banded shipping calculator.

What this adds
--------------
Two new strategies dropped into seams the core already exposes:

* ``BundleRule`` — a ``PricingRule`` that fires when a cart contains every sku of a named
  bundle, and discounts a flat amount per complete bundle it can form.
* ``WeightBandShipping`` — a ``ShippingCalculator`` that charges by total shipped weight,
  using inclusive upper-bound bands and a flat surcharge above the top band.

Client-contract delta
---------------------
None. ``PricingRule`` and ``ShippingCalculator`` are the published extension points;
``build_service``-shaped wiring accepts these objects wherever the built-in ones go.
``Money``, ``PricingContext``, ``CheckoutService.checkout`` and ``Order`` are untouched,
and existing callers keep their exact totals. Weight is supplied by the caller as a
``sku -> grams`` table rather than a new ``Product`` field, so ``Product`` — a frozen
dataclass in the core — needs no edit either.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Mapping, Sequence

from solution import (
    AlwaysApproveGateway,
    ApplyPricingStep,
    Cart,
    Catalog,
    CheckoutService,
    CouponRule,
    Discount,
    InventoryView,
    Money,
    PercentOffCategoryRule,
    PricingContext,
    PricingEngine,
    PricingRule,
    Product,
    ShippingCalculator,
    ShippingStep,
    TaxStep,
    ValidateCartStep,
    build_service,
)

# ---------------------------------------------------------------------------
# A new promotion behind the existing PricingRule seam
# ---------------------------------------------------------------------------


class BundleRule(PricingRule):
    """Flat amount off for each complete set of the listed skus present in the cart.

    Two shirts and one lamp with a bundle of {shirt: 1, lamp: 1} forms one bundle, not two:
    the number of complete bundles is the minimum over skus of ``quantity // required``.
    """

    def __init__(self, name: str, required: Mapping[str, int], amount_off: Money) -> None:
        if not required:
            raise ValueError("a bundle needs at least one sku")
        if any(count <= 0 for count in required.values()):
            raise ValueError("bundle quantities must be positive")
        self.name = name
        self.required = dict(required)
        self.amount_off = amount_off

    def _complete_bundles(self, ctx: PricingContext) -> int:
        have = {line.sku: line.quantity for line in ctx.cart.lines}
        counts = [have.get(sku, 0) // need for sku, need in self.required.items()]
        return min(counts)

    def applies(self, ctx: PricingContext) -> bool:
        return self._complete_bundles(ctx) >= 1

    def apply(self, ctx: PricingContext) -> Discount:
        bundles = self._complete_bundles(ctx)
        return Discount(f"bundle {self.name} x{bundles}", self.amount_off * bundles)


# ---------------------------------------------------------------------------
# A new shipping strategy behind the existing ShippingCalculator seam
# ---------------------------------------------------------------------------


class WeightBandShipping(ShippingCalculator):
    """Charge by shipped weight. Bands are (inclusive max grams, price); heavier pays ``over``."""

    def __init__(
        self,
        weights_grams: Mapping[str, int],
        bands: Sequence[tuple[int, Money]],
        over: Money,
    ) -> None:
        self.weights_grams = dict(weights_grams)
        self.bands = sorted(bands, key=lambda band: band[0])
        self.over = over

    def total_grams(self, ctx: PricingContext) -> int:
        return sum(self.weights_grams.get(line.sku, 0) * line.quantity for line in ctx.cart.lines)

    def cost(self, ctx: PricingContext) -> Money:
        grams = self.total_grams(ctx)
        for limit, price in self.bands:
            if grams <= limit:
                return price
        return self.over


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------

PRODUCTS = [
    Product("TEE-01", "Cotton T-shirt", Money.of(799), "apparel"),
    Product("JNS-02", "Denim jeans", Money.of(2499), "apparel"),
    Product("MUG-03", "Ceramic mug", Money.of(299), "home"),
    Product("LMP-04", "Desk lamp", Money.of(1599), "home"),
]

WEIGHTS_GRAMS = {"TEE-01": 200, "JNS-02": 700, "MUG-03": 400, "LMP-04": 1200}

BANDS = [(500, Money.of(49)), (2000, Money.of(99)), (5000, Money.of(199))]


def main() -> None:
    catalog = Catalog(PRODUCTS)
    inventory = InventoryView({"TEE-01": 20, "JNS-02": 20, "MUG-03": 40, "LMP-04": 10})
    shipping = WeightBandShipping(WEIGHTS_GRAMS, BANDS, over=Money.of(349))

    # --- BundleRule counts complete sets, not loose items -------------------
    desk_set = BundleRule("desk-set", {"LMP-04": 1, "MUG-03": 2}, Money.of(150))

    cart = Cart("cust-101")
    cart.add(catalog.get("LMP-04"), 2)
    cart.add(catalog.get("MUG-03"), 5)
    ctx = PricingContext(cart)
    assert desk_set.applies(ctx) is True
    # 2 lamps and 5 mugs -> min(2 // 1, 5 // 2) == 2 complete bundles.
    bundle_discount = desk_set.apply(ctx)
    assert bundle_discount.amount == Money(30000), bundle_discount.amount
    assert bundle_discount.label == "bundle desk-set x2", bundle_discount.label
    print(f"bundle rule: {bundle_discount.label} -> -{bundle_discount.amount}")

    partial = Cart("cust-102")
    partial.add(catalog.get("LMP-04"), 3)
    partial.add(catalog.get("MUG-03"), 1)
    assert desk_set.applies(PricingContext(partial)) is False
    print("bundle rule: 3 lamps + 1 mug forms no complete bundle, rule stays silent")

    # --- WeightBandShipping picks the band by grams -------------------------
    light = Cart("cust-103")
    light.add(catalog.get("TEE-01"), 2)  # 400 g
    assert shipping.total_grams(PricingContext(light)) == 400
    assert shipping.cost(PricingContext(light)) == Money(4900)

    mid = Cart("cust-104")
    mid.add(catalog.get("TEE-01"), 2)
    mid.add(catalog.get("JNS-02"), 1)  # 400 + 700 = 1100 g
    assert shipping.total_grams(PricingContext(mid)) == 1100
    assert shipping.cost(PricingContext(mid)) == Money(9900)

    boundary = Cart("cust-105")
    boundary.add(catalog.get("MUG-03"), 1)  # exactly 400 g, but band edge is 500
    boundary.add(catalog.get("TEE-01"), 1)  # -> exactly 600 g, first band over 500
    assert shipping.total_grams(PricingContext(boundary)) == 600
    assert shipping.cost(PricingContext(boundary)) == Money(9900)

    heavy = Cart("cust-106")
    heavy.add(catalog.get("LMP-04"), 5)  # 6000 g, past the top band
    assert shipping.total_grams(PricingContext(heavy)) == 6000
    assert shipping.cost(PricingContext(heavy)) == Money(34900)
    print("weight bands: 400 g -> INR 49.00, 1100 g -> INR 99.00, 6000 g -> INR 349.00")

    # --- both plug into the unmodified checkout service ---------------------
    engine = PricingEngine(
        rules=[
            PercentOffCategoryRule("apparel", Decimal(10)),
            desk_set,
            CouponRule("SAVE200", Money.of(200), minimum=Money.of(1000)),
        ]
    )
    # build_service wires the stock rules; this service uses the engine that knows about bundles.
    service = CheckoutService(
        inventory,
        steps=[ValidateCartStep(), ApplyPricingStep(engine), ShippingStep(shipping), TaxStep(Decimal(18))],
        gateway=AlwaysApproveGateway(),
    )

    order_cart = Cart("cust-107")
    order_cart.add(catalog.get("LMP-04"), 1)  # 1200 g
    order_cart.add(catalog.get("MUG-03"), 2)  # 800 g -> 2000 g total, top of band 2
    order_cart.add(catalog.get("TEE-01"), 1)  # 200 g -> 2200 g, band 3

    order = service.checkout(order_cart, coupon="SAVE200")
    # subtotal: 1599 + 2*299 + 799 = 2996.00
    assert order.subtotal == Money(299600), order.subtotal
    labels = [d.label for d in order.discounts]
    assert labels == ["10% off apparel", "bundle desk-set x1", "coupon SAVE200"], labels
    amounts = [d.amount for d in order.discounts]
    assert amounts == [Money(7990), Money(15000), Money(20000)], amounts
    discount_total = Money(7990 + 15000 + 20000)
    assert order.subtotal - discount_total == Money(256610)
    assert order.shipping == Money(19900), order.shipping  # 2200 g -> band 3
    assert order.tax == Money(46190), order.tax  # 18% of 2566.10 = 461.898 -> 461.90
    assert order.total == Money(256610 + 19900 + 46190), order.total
    print(f"{order.order_id}: subtotal {order.subtotal} shipping {order.shipping} tax {order.tax} total {order.total}")

    # Nothing about the core changed: the built-in engine still prices the same cart the old way.
    plain = build_service(AlwaysApproveGateway(), shipping, inventory)
    plain_cart = Cart("cust-108")
    plain_cart.add(catalog.get("LMP-04"), 1)
    plain_cart.add(catalog.get("MUG-03"), 2)
    plain_cart.add(catalog.get("TEE-01"), 1)
    plain_order = plain.checkout(plain_cart, coupon="SAVE200")
    plain_labels = [d.label for d in plain_order.discounts]
    assert plain_labels == ["10% off apparel", "coupon SAVE200"], plain_labels
    print(f"core engine unchanged: same cart without the bundle rule -> {len(plain_labels)} discounts")

    # Stock moved for both orders, one lamp each.
    assert inventory.available("LMP-04") == 8, inventory.available("LMP-04")
    assert inventory.available("MUG-03") == 36, inventory.available("MUG-03")
    print(f"inventory: LMP-04 {inventory.available('LMP-04')}, MUG-03 {inventory.available('MUG-03')}")

    print("extension 1 ok")


if __name__ == "__main__":
    main()
