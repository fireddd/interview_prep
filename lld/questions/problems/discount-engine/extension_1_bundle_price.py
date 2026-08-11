"""Extension 1 (SDE-1) — Bundle ("meal deal") pricing.

Merchandising wants "any espresso + any mug + two croissants for 30.00". That is not a percentage,
not a flat amount off, and not buy-X-get-Y: the *bundle* has a price, and the discount is whatever
the components would otherwise have cost minus that price, repeated for every complete bundle the
cart can form.

The whole point of this extension is that it costs you nothing in `DiscountEngine`. `Promotion` is
already the seam — one `compute(cart, base) -> list[Money]` — and bundles are just another rule
that fills it in. If you found yourself adding a `bundle` branch to `quote`, or teaching the engine
what a component is, the Strategy seam was not being used. The engine still ranks it, still lets
`StackingPolicy` decide whether it may combine, still clamps it per line and against the cap.

Two decisions worth defending, both made inside the rule and invisible outside it:

* **Bundle count is taken from quantities, not from the running balances.** A cart with two
  espressos forms two bundles even if an earlier promotion already zeroed the espresso line; the
  engine's per-line clamp then stops the bundle from taking money that is no longer there. The
  alternative — recounting bundles against the remaining balance — makes the number of bundles a
  function of which promotions ran first, which is exactly the order-dependence the README warns
  about.
* **The saving is apportioned across the component lines by list value**, not dumped on the first
  component. That is what keeps `refund_for` honest when one croissant comes back.

Client contract delta: none. `register(BundlePrice(...))` and every guarantee in `## Client
contract` still holds — per-line splits sum exactly to `discount_total`, the cap still binds, the
skip trail still explains a bundle that could not be formed.

    python3 problems/discount-engine/extension_1_bundle_price.py
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from solution import (
    Cart,
    CartLine,
    DiscountCap,
    DiscountEngine,
    FakeClock,
    InvalidPromotionError,
    Money,
    PercentageOff,
    Promotion,
    TaggedLines,
    apportion,
    sum_money,
)


@dataclass(frozen=True, kw_only=True)
class BundlePrice(Promotion):
    """N components at a fixed bundle price; the reduction is list value minus that price.

    `components` is ((sku, units_per_bundle), ...) — a tuple rather than a dict so the promotion
    stays a frozen, hashable value object like every other rule in the catalogue.
    """

    components: tuple[tuple[str, int], ...]
    bundle_price: Money

    def __post_init__(self) -> None:
        if not self.components:
            raise InvalidPromotionError(f"{self.id}: a bundle needs at least one component")
        if any(units <= 0 for _, units in self.components):
            raise InvalidPromotionError(f"{self.id}: component counts must be positive")
        if len({sku for sku, _ in self.components}) != len(self.components):
            raise InvalidPromotionError(f"{self.id}: a SKU may appear once per bundle")
        if self.bundle_price.minor < 0:
            raise InvalidPromotionError(f"{self.id}: bundle price must not be negative")

    def bundles_in(self, cart: Cart) -> int:
        """How many complete bundles the cart can form. Zero if any component is missing."""
        counts: dict[str, int] = {}
        for line in cart.lines:
            counts[line.sku] = counts.get(line.sku, 0) + line.quantity
        return min((counts.get(sku, 0) // units for sku, units in self.components), default=0)

    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        bundles = self.bundles_in(cart)
        if bundles == 0:
            return [cart.zero for _ in base]

        required = dict(self.components)
        # Value each line contributes to the bundles at list price. A line only contributes the
        # units the bundles actually consume, never its whole quantity.
        weights = [0] * len(cart.lines)
        for index, line in enumerate(cart.lines):
            units = required.get(line.sku)
            if units is not None:
                consumed = min(line.quantity, units * bundles)
                weights[index] = line.unit_price.minor * consumed

        list_value = Money(sum(weights), cart.currency)
        cost = self.bundle_price * bundles
        if list_value <= cost:
            return [cart.zero for _ in base]  # bundle is not a saving on this cart; skip trail says so
        return apportion(list_value - cost, weights)


def _cart(**overrides: object) -> Cart:
    lines = (
        CartLine("ESP-01", "Espresso beans 1kg", 2, Money(18_50), frozenset({"coffee"})),
        CartLine("MUG-07", "Ceramic mug", 4, Money(9_00), frozenset({"merch"})),
        CartLine("CRO-02", "Croissant", 6, Money(3_20), frozenset({"bakery"})),
    )
    return Cart(id="cart-1", lines=lines, **overrides)  # type: ignore[arg-type]


def main() -> None:
    clock = FakeClock()
    breakfast = BundlePrice(
        id="bundle-breakfast",
        label="Breakfast kit: beans + mug + 2 croissants for 30.00",
        components=(("ESP-01", 1), ("MUG-07", 1), ("CRO-02", 2)),
        bundle_price=Money(30_00),
        priority=10,
    )
    engine = DiscountEngine(clock=clock).register(breakfast)

    cart = _cart()
    quote = engine.quote(cart)

    # 2 complete bundles (espresso is the binding component). List value of the consumed units is
    # 2x1850 + 2x900 + 4x320 = 6780; the bundles cost 6000; the saving is 780.
    assert breakfast.bundles_in(cart) == 2
    assert quote.subtotal == Money(92_20), quote.subtotal
    assert quote.discount_total == Money(7_80), quote.discount_total
    assert quote.total == Money(84_40), quote.total

    award = quote.awards[0]
    assert award.promotion_id == "bundle-breakfast"
    assert award.per_line == (Money(4_26), Money(2_07), Money(1_47)), award.per_line
    # Largest remainder: the split is exact, not proportional-and-hope.
    assert sum_money(award.per_line, cart.zero) == award.amount == Money(7_80)

    print("bundle x2")
    for line in quote.lines:
        print(f"    {line.line.name:<22} gross {line.gross:>12}  -{line.discount:>10}  net {line.net:>12}")
    print(f"    total {quote.total}")

    # Refunds still reconcile: three croissants out of six come back at their discounted share.
    assert quote.refund_for("CRO-02", 3) == Money(8_88), quote.refund_for("CRO-02", 3)
    whole_order = sum_money(
        (quote.refund_for(line.line.sku, line.line.quantity) for line in quote.lines), cart.zero
    )
    assert whole_order == quote.total == Money(84_40), whole_order
    print(f"    refund 3 croissants {quote.refund_for('CRO-02', 3)}; refund everything {whole_order}")

    # Stacking: the bundle runs first (priority 10), then 10% off bakery applies to what is *left*
    # of the croissant line, not to its gross. The engine does that; the rule knows nothing of it.
    bakery = PercentageOff(
        id="bakery-10",
        label="10% off bakery",
        rate=Decimal("0.10"),
        selector=TaggedLines("bakery"),
        priority=5,
    )
    stacked = DiscountEngine(clock=clock).register(breakfast).register(bakery)
    q2 = stacked.quote(cart)
    croissants = q2.line_for("CRO-02")
    # 1920 gross - 147 bundle share = 1773 remaining; 10% of that is 177 (ROUND_HALF_UP), not 192.
    assert croissants.discount == Money(1_47) + Money(1_77) == Money(3_24), croissants.discount
    assert q2.discount_total == Money(7_80) + Money(1_77) == Money(9_57), q2.discount_total
    print(f"stacked with 10% bakery: croissant line -{croissants.discount}, order -{q2.discount_total}")

    # The cap still governs a bundle like any other award: scaled proportionally, never dropped.
    capped = DiscountEngine(clock=clock, cap=DiscountCap(max_amount=Money(5_00)))
    capped.register(breakfast)
    q3 = capped.quote(cart)
    assert q3.discount_total == Money(5_00), q3.discount_total
    assert sum_money(q3.awards[0].per_line, cart.zero) == Money(5_00)
    print(f"capped at 5.00: order -{q3.discount_total} split {[str(m) for m in q3.awards[0].per_line]}")

    # A cart that cannot form a bundle is a skip with a readable reason, not a zero-value award.
    thin = Cart(id="cart-2", lines=(CartLine("CRO-02", "Croissant", 6, Money(3_20)),))
    q4 = engine.quote(thin)
    assert q4.awards == ()
    assert q4.skipped[0].reason == "no qualifying items", q4.skipped[0].reason
    assert q4.total == Money(19_20), q4.total
    print(f"no espresso, no mug: {q4.skipped[0].label!r} skipped — {q4.skipped[0].reason}")

    # Money never becomes a float anywhere in the pipeline.
    for line in quote.lines:
        assert isinstance(line.discount.minor, int) and isinstance(line.net.minor, int)
    assert isinstance(quote.total.minor, int)

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
