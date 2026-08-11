"""
Discount Engine — composable promotions, a stacking policy, a hard cap, exact apportionment.

Central abstraction: `Promotion.compute(cart, base) -> list[Money]`, a per-line reduction. The
engine evaluates every promotion in one deterministic order, asks a `StackingPolicy` which of the
candidate offers may combine, then applies the survivors against the *remaining* line balances,
clamped by a `DiscountCap`. Every award carries its per-line split, so a refund of one unit is
exact and the parts always sum to the whole.

Patterns: Strategy (Promotion, LineSelector, StackingPolicy), Specification (LineSelector),
value objects for Money in integer minor units, and an injected clock for promotion windows.
"""

from __future__ import annotations

import math
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Callable, Iterable, Sequence

# Errors
# -----------------------------------------------------------------------------


class PricingError(Exception):
    """Base for every failure raised by this module."""


class CurrencyMismatchError(PricingError):
    """Arithmetic across two different currencies."""


class InvalidCartError(PricingError):
    """A cart that cannot be priced: no lines, non-positive quantity, mixed currencies."""


class InvalidPromotionError(PricingError):
    """A promotion configured with nonsensical parameters."""


class DuplicatePromotionError(PricingError):
    """Two promotions registered under the same id."""


class RefundError(PricingError):
    """A refund for a line or a quantity the quote does not contain."""


# Money — integer minor units, never float
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Money:
    """Exact amount. `minor` is cents; 1250 USD-minor is $12.50."""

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
        if not isinstance(count, int) or isinstance(count, bool):
            raise TypeError("multiply Money by an int quantity; use apply_rate for percentages")
        return Money(self.minor * count, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._same(other)
        return self.minor < other.minor

    def __le__(self, other: Money) -> bool:
        self._same(other)
        return self.minor <= other.minor

    def clamped_to(self, ceiling: Money) -> Money:
        """A discount may never exceed what is left to discount, nor go negative."""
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

    Rates are Decimal because 0.175 is a real promotion rate and a float cannot hold it. Amounts
    stay int because a cent is the atom of pricing. Rounding is stated once, here, as
    ROUND_HALF_UP; scattering `round()` through the pipeline is how the cart total and the refund
    end up a cent apart.
    """
    cents = (Decimal(amount.minor) * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return Money(int(cents), amount.currency)


def sum_money(amounts: Iterable[Money], zero: Money) -> Money:
    """Sum with an explicit zero, because a currency-less Money(0) is not a valid identity."""
    total = zero
    for amount in amounts:
        total = total + amount
    return total


def apportion(total: Money, weights: Sequence[int]) -> list[Money]:
    """Split `total` across `weights` by the largest-remainder method, losing no cent.

    This is the function that makes refunds correct. An order-level discount that is not pushed
    back down to the lines cannot be reversed proportionally when one item is returned.
    """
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


# Cart
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CartLine:
    """One SKU at one price. Tags are what promotions select on."""

    sku: str
    name: str
    quantity: int
    unit_price: Money
    tags: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise InvalidCartError(f"{self.sku}: quantity must be positive")
        if self.unit_price.minor < 0:
            raise InvalidCartError(f"{self.sku}: unit price must not be negative")

    @property
    def gross(self) -> Money:
        return self.unit_price * self.quantity


@dataclass(frozen=True, slots=True)
class Cart:
    """The priced-against input: lines, who the customer is, and the codes they typed in."""

    id: str
    lines: tuple[CartLine, ...]
    customer_tier: str = "standard"
    coupon_codes: frozenset[str] = frozenset()
    currency: str = "USD"

    def __post_init__(self) -> None:
        if not self.lines:
            raise InvalidCartError(f"cart {self.id} has no lines")
        for line in self.lines:
            if line.unit_price.currency != self.currency:
                raise InvalidCartError(f"{line.sku} is not priced in {self.currency}")

    @property
    def zero(self) -> Money:
        return Money(0, self.currency)

    @property
    def subtotal(self) -> Money:
        return sum_money((line.gross for line in self.lines), self.zero)


# Line selectors — the "which items does this promotion touch" seam
# -----------------------------------------------------------------------------


class LineSelector(ABC):
    """A specification over cart lines. Promotions delegate eligibility to one of these."""

    @abstractmethod
    def matches(self, line: CartLine) -> bool: ...

    @property
    def label(self) -> str:
        return type(self).__name__


@dataclass(frozen=True, slots=True)
class AnyLine(LineSelector):
    """Whole-cart promotions."""

    def matches(self, line: CartLine) -> bool:
        return True

    @property
    def label(self) -> str:
        return "any item"


@dataclass(frozen=True, slots=True)
class TaggedLines(LineSelector):
    """Category promotions: 20% off anything tagged `bakery`."""

    tag: str

    def matches(self, line: CartLine) -> bool:
        return self.tag in line.tags

    @property
    def label(self) -> str:
        return f"items tagged {self.tag!r}"


@dataclass(frozen=True, slots=True)
class SkuIn(LineSelector):
    """A hand-picked set of products."""

    skus: frozenset[str]

    def matches(self, line: CartLine) -> bool:
        return line.sku in self.skus

    @property
    def label(self) -> str:
        return f"SKUs {sorted(self.skus)}"


# Promotions — the pricing-rule seam
# -----------------------------------------------------------------------------


class Stacking(Enum):
    """Whether a promotion tolerates company."""

    STACKABLE = "stackable"
    EXCLUSIVE = "exclusive"  # applies alone or not at all


@dataclass(frozen=True, kw_only=True)
class Promotion(ABC):
    """One rule. `compute` returns a per-line reduction against the supplied base.

    The base is passed in rather than read from the cart so the engine can call the same rule
    twice: once against gross to rank candidate offers, once against the remaining balances to
    actually apply it. Windows are compared against an injected clock, never `time.time()`.
    """

    id: str
    label: str
    priority: int = 0  # higher runs first; ties broken by id, so the order is total
    stacking: Stacking = Stacking.STACKABLE
    group: str | None = None  # at most one promotion per group survives selection
    coupon_code: str | None = None  # None means automatic
    active_from: float = -math.inf
    active_until: float = math.inf

    def is_active(self, now: float) -> bool:
        return self.active_from <= now < self.active_until

    @abstractmethod
    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        """Per-line reduction, same length as `base`. The engine clamps; rules need not."""


@dataclass(frozen=True, kw_only=True)
class PercentageOff(Promotion):
    """N% off every matching line, rounded once per line."""

    rate: Decimal
    selector: LineSelector = field(default_factory=AnyLine)

    def __post_init__(self) -> None:
        if not (Decimal(0) < self.rate <= Decimal(1)):
            raise InvalidPromotionError(f"{self.id}: rate must be in (0, 1]")

    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        return [
            apply_rate(amount, self.rate) if self.selector.matches(line) else cart.zero
            for line, amount in zip(cart.lines, base)
        ]


@dataclass(frozen=True, kw_only=True)
class AmountOff(Promotion):
    """A flat sum off the matching lines, apportioned across them by remaining value.

    Typically coupon-gated. Apportioning rather than taking it all off the first line is what
    keeps a partial refund honest.
    """

    amount: Money
    selector: LineSelector = field(default_factory=AnyLine)

    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        weights = [
            amount.minor if self.selector.matches(line) else 0
            for line, amount in zip(cart.lines, base)
        ]
        eligible = Money(sum(weights), cart.currency)
        return apportion(self.amount.clamped_to(eligible), weights)


@dataclass(frozen=True, slots=True)
class SpendTier:
    """Spend at least `minimum` and earn `rate` off."""

    minimum: Money
    rate: Decimal


@dataclass(frozen=True, kw_only=True)
class TieredSpendDiscount(Promotion):
    """Threshold pricing: 5% over 100, 10% over 250. The best qualifying tier wins.

    Thresholds are tested against the cart subtotal, not the remaining balance, so an earlier
    promotion cannot silently knock the customer out of the tier they qualified for at checkout.
    """

    tiers: tuple[SpendTier, ...]
    selector: LineSelector = field(default_factory=AnyLine)

    def __post_init__(self) -> None:
        if not self.tiers:
            raise InvalidPromotionError(f"{self.id}: needs at least one tier")

    def tier_for(self, subtotal: Money) -> SpendTier | None:
        qualifying = [t for t in self.tiers if t.minimum <= subtotal]
        return max(qualifying, key=lambda t: t.minimum.minor) if qualifying else None

    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        tier = self.tier_for(cart.subtotal)
        if tier is None:
            return [cart.zero for _ in base]
        return [
            apply_rate(amount, tier.rate) if self.selector.matches(line) else cart.zero
            for line, amount in zip(cart.lines, base)
        ]


@dataclass(frozen=True, kw_only=True)
class BuyXGetY(Promotion):
    """Buy X, get Y free, pooled across every matching line, cheapest units free.

    Pooling across lines is the detail that separates a real implementation from a toy one: three
    croissants and three muffins under buy-2-get-1 is six eligible units, so two are free — and
    they are the two cheapest, which is what the customer expects and what the law generally
    requires.
    """

    buy_quantity: int
    free_quantity: int
    selector: LineSelector = field(default_factory=AnyLine)

    def __post_init__(self) -> None:
        if self.buy_quantity <= 0 or self.free_quantity <= 0:
            raise InvalidPromotionError(f"{self.id}: buy and free quantities must be positive")

    def compute(self, cart: Cart, base: Sequence[Money]) -> list[Money]:
        units: list[tuple[int, int]] = []  # (unit price minor, line index)
        for index, line in enumerate(cart.lines):
            if self.selector.matches(line) and base[index].is_positive:
                units.extend((line.unit_price.minor, index) for _ in range(line.quantity))
        group = self.buy_quantity + self.free_quantity
        free_units = (len(units) // group) * self.free_quantity
        per_line = [0] * len(cart.lines)
        for price, index in sorted(units)[:free_units]:
            per_line[index] += price
        return [Money(m, cart.currency) for m in per_line]


# The cap
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DiscountCap:
    """The blast radius of a misconfigured promotion stack.

    Every engine needs one: without it a stacked 40% plus a 30 off coupon plus a tier discount can
    take an order to zero, and the first anyone hears about it is on social media.
    """

    max_ratio: Decimal | None = None
    max_amount: Money | None = None

    def allowance(self, subtotal: Money) -> Money:
        ceiling = subtotal
        if self.max_ratio is not None:
            ceiling = min(ceiling, apply_rate(subtotal, self.max_ratio), key=lambda m: m.minor)
        if self.max_amount is not None:
            ceiling = min(ceiling, self.max_amount, key=lambda m: m.minor)
        return ceiling


UNCAPPED = DiscountCap()


# Offers, awards and skips
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Offer:
    """A candidate: what this promotion would be worth against the undiscounted cart."""

    promotion: Promotion
    amount: Money


@dataclass(frozen=True, slots=True)
class Award:
    """What a promotion actually took, and from which lines."""

    promotion_id: str
    label: str
    amount: Money
    per_line: tuple[Money, ...]


@dataclass(frozen=True, slots=True)
class Skipped:
    """A promotion that did not apply, and why. This is the support ticket answer."""

    promotion_id: str
    label: str
    reason: str


# Stacking policy — the "may these combine" seam
# -----------------------------------------------------------------------------


class StackingPolicy(ABC):
    """Given ranked candidate offers, choose the subset that will actually be applied."""

    @abstractmethod
    def select(self, offers: Sequence[Offer]) -> tuple[list[Offer], list[Skipped]]: ...


class CumulativeStacking(StackingPolicy):
    """Apply everything that is allowed to coexist, in priority order.

    Two guards: a promotion marked EXCLUSIVE applies alone, and at most one promotion per `group`
    survives, which is how "one coupon per order" is expressed without hard-coding coupons.
    """

    def select(self, offers: Sequence[Offer]) -> tuple[list[Offer], list[Skipped]]:
        chosen: list[Offer] = []
        skipped: list[Skipped] = []
        used_groups: dict[str, str] = {}
        exclusive: Promotion | None = None
        for offer in offers:
            promo = offer.promotion
            if exclusive is not None:
                reason = f"{exclusive.label!r} is exclusive and applied first"
            elif promo.stacking is Stacking.EXCLUSIVE and chosen:
                reason = f"exclusive, but {chosen[0].promotion.label!r} already applied"
            elif promo.group is not None and promo.group in used_groups:
                reason = f"group {promo.group!r} already used by {used_groups[promo.group]!r}"
            else:
                chosen.append(offer)
                if promo.group is not None:
                    used_groups[promo.group] = promo.label
                if promo.stacking is Stacking.EXCLUSIVE:
                    exclusive = promo
                continue
            skipped.append(Skipped(promo.id, promo.label, reason))
        return chosen, skipped


class BestOfferOnly(StackingPolicy):
    """No stacking: the single most valuable offer wins, ties broken by evaluation order.

    This is the conservative default for margin-sensitive catalogues, and it is why offers are
    ranked against a common base — comparing a 10% off against a 5 off coupon only means something
    if both were measured against the same cart.
    """

    def select(self, offers: Sequence[Offer]) -> tuple[list[Offer], list[Skipped]]:
        if not offers:
            return [], []
        best = offers[0]
        for offer in offers[1:]:
            if best.amount < offer.amount:
                best = offer
        skipped = [
            Skipped(o.promotion.id, o.promotion.label, f"{best.promotion.label!r} was worth more")
            for o in offers
            if o is not best
        ]
        return [best], skipped


# The quote
# -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineQuote:
    """One line's final shape. `discount` is this line's share of every award."""

    line: CartLine
    gross: Money
    discount: Money

    @property
    def net(self) -> Money:
        return self.gross - self.discount

    def unit_refunds(self) -> list[Money]:
        """Split the line's net across its units, largest remainder, so no cent is invented."""
        return apportion(self.net, [1] * self.line.quantity)


@dataclass(frozen=True, slots=True)
class Quote:
    """The priced cart: totals, the award trail, and the skip trail."""

    cart: Cart
    lines: tuple[LineQuote, ...]
    awards: tuple[Award, ...]
    skipped: tuple[Skipped, ...]
    allowance: Money

    @property
    def subtotal(self) -> Money:
        return sum_money((line.gross for line in self.lines), self.cart.zero)

    @property
    def discount_total(self) -> Money:
        return sum_money((line.discount for line in self.lines), self.cart.zero)

    @property
    def total(self) -> Money:
        return self.subtotal - self.discount_total

    def line_for(self, sku: str) -> LineQuote:
        for line in self.lines:
            if line.line.sku == sku:
                return line
        raise RefundError(f"{sku} is not in quote for cart {self.cart.id}")

    def refund_for(self, sku: str, units: int) -> Money:
        """What to return when `units` of `sku` come back.

        Refunding the gross unit price would give away the discount; refunding
        net/quantity as a float would lose or invent cents. The apportioned split does neither,
        and refunding every unit of every line returns exactly what was charged.
        """
        quoted = self.line_for(sku)
        if not 0 <= units <= quoted.line.quantity:
            raise RefundError(f"{sku}: cannot refund {units} of {quoted.line.quantity}")
        return sum_money(quoted.unit_refunds()[:units], self.cart.zero)


# The engine
# -----------------------------------------------------------------------------


class DiscountEngine:
    """Registry of promotions plus the fixed evaluation pipeline.

    1. snapshot   - take the active promotion set under the lock, sorted by (-priority, id)
    2. eligibility- window, coupon presented, non-zero value against the gross cart
    3. selection  - the StackingPolicy picks which candidate offers may coexist
    4. application- survivors run again against the *remaining* line balances, so a second
                    percentage discounts the already-discounted price, and each award is clamped
                    per line and against the cap's remaining headroom
    5. quote      - per-line discounts, the award trail, and the skip trail

    Steps 2 and 4 both call `Promotion.compute`. That is deliberate: ranking needs a common base,
    application needs the running one.
    """

    def __init__(
        self,
        stacking: StackingPolicy | None = None,
        cap: DiscountCap = UNCAPPED,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._stacking = stacking or CumulativeStacking()
        self._cap = cap
        self._clock = clock
        self._promotions: dict[str, Promotion] = {}
        # Merchandisers add and retire promotions from an admin thread while checkout threads
        # price carts. The lock guards only the registry dict; `quote` takes a snapshot under it
        # and then works on immutable data, so pricing never holds the lock.
        self._lock = threading.RLock()

    def register(self, promotion: Promotion) -> DiscountEngine:
        with self._lock:
            if promotion.id in self._promotions:
                raise DuplicatePromotionError(promotion.id)
            self._promotions[promotion.id] = promotion
            return self

    def retire(self, promotion_id: str) -> None:
        with self._lock:
            self._promotions.pop(promotion_id, None)

    @property
    def promotions(self) -> list[Promotion]:
        """The active set in evaluation order. A snapshot, so callers cannot mutate the registry.

        Total order: priority first, id as the tie-break. Never dict insertion order — that is how
        two replicas with the same catalogue produce two different prices.
        """
        with self._lock:
            promotions = list(self._promotions.values())
        return sorted(promotions, key=lambda p: (-p.priority, p.id))

    def _eligibility(self, promo: Promotion, cart: Cart, now: float) -> str | None:
        if not promo.is_active(now):
            return "outside its active window"
        if promo.coupon_code is not None and promo.coupon_code not in cart.coupon_codes:
            return f"coupon {promo.coupon_code!r} not presented"
        return None

    @staticmethod
    def _clamped(raw: Sequence[Money], base: Sequence[Money]) -> list[Money]:
        return [amount.clamped_to(cap) for amount, cap in zip(raw, base)]

    def quote(self, cart: Cart) -> Quote:
        now = self._clock()
        zero = cart.zero
        gross = [line.gross for line in cart.lines]
        skipped: list[Skipped] = []
        candidates: list[Offer] = []

        for promo in self.promotions:
            reason = self._eligibility(promo, cart, now)
            if reason is not None:
                skipped.append(Skipped(promo.id, promo.label, reason))
                continue
            provisional = self._clamped(promo.compute(cart, gross), gross)
            worth = sum_money(provisional, zero)
            if not worth.is_positive:
                skipped.append(Skipped(promo.id, promo.label, "no qualifying items"))
                continue
            candidates.append(Offer(promo, worth))

        chosen, dropped = self._stacking.select(candidates)
        skipped.extend(dropped)

        allowance = self._cap.allowance(cart.subtotal)
        remaining = list(gross)
        taken = zero
        awards: list[Award] = []
        for offer in chosen:
            promo = offer.promotion
            headroom = allowance - taken
            per_line = self._clamped(promo.compute(cart, remaining), remaining)
            amount = sum_money(per_line, zero)
            if headroom < amount:
                # The cap binds. Scale this award down over its own line weights so the
                # apportionment stays proportional to what the rule was trying to take.
                per_line = apportion(headroom, [m.minor for m in per_line])
                amount = headroom
            if not amount.is_positive:
                skipped.append(Skipped(promo.id, promo.label, "discount cap already reached"))
                continue
            remaining = [r - d for r, d in zip(remaining, per_line)]
            taken = taken + amount
            awards.append(Award(promo.id, promo.label, amount, tuple(per_line)))

        per_line_totals = [zero for _ in cart.lines]
        for award in awards:
            per_line_totals = [t + share for t, share in zip(per_line_totals, award.per_line)]
        lines = tuple(
            LineQuote(line, g, d) for line, g, d in zip(cart.lines, gross, per_line_totals)
        )
        return Quote(cart, lines, tuple(awards), tuple(skipped), allowance)


# Demo
# -----------------------------------------------------------------------------


class FakeClock:
    """Promotion windows are the reason `now` is injected: no sleeping, exact boundaries."""

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _print_quote(quote: Quote) -> None:
    for line in quote.lines:
        cut = f"-{line.discount}" if line.discount.is_positive else ""
        print(f"    {line.line.name:<22} x{line.line.quantity:<3} {line.gross:>12} "
              f"{cut:>13}  net {line.net:>12}")
    for award in quote.awards:
        print(f"    [applied] {award.label:<34} {award.amount:>12}")
    for skip in quote.skipped:
        print(f"    [skipped] {skip.label:<34} {skip.reason}")
    print(f"    {'subtotal':<27} {quote.subtotal:>12}")
    print(f"    {'total':<27} {quote.total:>12}")


def _sample_cart(**overrides: object) -> Cart:
    lines = (
        CartLine("ESP-01", "Espresso beans 1kg", 2, Money(18_50), frozenset({"coffee"})),
        CartLine("MUG-07", "Ceramic mug", 4, Money(9_00), frozenset({"merch"})),
        CartLine("CRO-02", "Croissant", 6, Money(3_20), frozenset({"bakery"})),
    )
    base: dict[str, object] = {"id": "cart-1", "lines": lines}
    base.update(overrides)
    return Cart(**base)  # type: ignore[arg-type]


def demo() -> None:
    clock = FakeClock()
    cart = _sample_cart(coupon_codes=frozenset({"SAVE5"}))
    print(f"cart {cart.id}: subtotal {cart.subtotal} across {len(cart.lines)} lines")

    # --- 1. an empty engine charges list price ----------------------------------
    bare = DiscountEngine(clock=clock)
    assert bare.quote(cart).total == cart.subtotal
    print(f"no promotions: total {bare.quote(cart).total} (subtotal unchanged)")

    # --- 2. three rules stacking cumulatively -----------------------------------
    engine = DiscountEngine(CumulativeStacking(), DiscountCap(max_ratio=Decimal("0.40")), clock)
    engine.register(PercentageOff(
        id="coffee15", label="15% off coffee", priority=80,
        rate=Decimal("0.15"), selector=TaggedLines("coffee"),
    ))
    engine.register(TieredSpendDiscount(
        id="spend", label="spend and save", priority=60,
        tiers=(SpendTier(Money(50_00), Decimal("0.05")), SpendTier(Money(80_00), Decimal("0.10"))),
    ))
    engine.register(BuyXGetY(
        id="bakery3for2", label="bakery buy 2 get 1", priority=90,
        buy_quantity=2, free_quantity=1, selector=TaggedLines("bakery"),
    ))
    engine.register(AmountOff(
        id="save5", label="SAVE5 coupon", priority=10, group="coupon",
        amount=Money(5_00), coupon_code="SAVE5",
    ))
    quote = engine.quote(cart)
    print("\ncumulative stacking:")
    _print_quote(quote)
    assert quote.discount_total == sum_money((a.amount for a in quote.awards), cart.zero)
    assert quote.total == quote.subtotal - quote.discount_total
    assert [a.promotion_id for a in quote.awards] == ["bakery3for2", "coffee15", "spend", "save5"]

    # --- 3. buy X get Y frees the cheapest units, pooled -------------------------
    croissants = quote.line_for("CRO-02")
    bogo = next(a for a in quote.awards if a.promotion_id == "bakery3for2")
    assert bogo.amount == Money(6_40), bogo.amount  # two of six croissants, at 3.20
    print(f"\nbuy-2-get-1 over {croissants.line.quantity} croissants freed 2 units: {bogo.amount}")

    # --- 4. a coupon nobody typed in is skipped ---------------------------------
    no_code = engine.quote(_sample_cart(id="cart-2"))
    reasons = {s.promotion_id: s.reason for s in no_code.skipped}
    assert "save5" in reasons and "not presented" in reasons["save5"], reasons
    print(f"without the code: {reasons['save5']}, total {no_code.total} vs {quote.total}")

    # --- 5. tier thresholds read the subtotal, not the running balance ----------
    tiny = Cart("cart-3", (CartLine("MUG-07", "Ceramic mug", 1, Money(9_00), frozenset()),))
    tier_reasons = {s.promotion_id for s in engine.quote(tiny).skipped}
    assert "spend" in tier_reasons, "a 9.00 cart qualifies for no tier"
    print(f"a {tiny.subtotal} cart qualifies for no spend tier")

    # --- 6. determinism: registration order must not move the price -------------
    shuffled = DiscountEngine(CumulativeStacking(), DiscountCap(max_ratio=Decimal("0.40")), clock)
    for promo in reversed(engine.promotions):
        shuffled.register(promo)
    assert shuffled.quote(cart).total == quote.total, "evaluation order must be total"
    assert engine.quote(cart).total == quote.total, "quoting twice must agree"
    print(f"registering the same four rules backwards still prices at {shuffled.quote(cart).total}")

    # --- 7. exclusivity: a clearance rule applies alone --------------------------
    engine.register(PercentageOff(
        id="clearance", label="clearance 25% off everything", priority=100,
        rate=Decimal("0.25"), stacking=Stacking.EXCLUSIVE,
    ))
    exclusive = engine.quote(cart)
    assert [a.promotion_id for a in exclusive.awards] == ["clearance"], exclusive.awards
    suppressed = [s.reason for s in exclusive.skipped if s.promotion_id == "coffee15"]
    print(f"\nexclusive rule wins: only {exclusive.awards[0].label!r} applied; "
          f"coffee15 {suppressed[0]}")
    engine.retire("clearance")

    # --- 8. the same cart under a no-stacking policy -----------------------------
    best_only = DiscountEngine(BestOfferOnly(), clock=clock)
    for promo in engine.promotions:
        best_only.register(promo)
    single = best_only.quote(cart)
    assert len(single.awards) == 1, single.awards
    assert quote.total < single.total, "stacking must never cost the customer more"
    print(f"best-offer-only picks {single.awards[0].label!r} for {single.awards[0].amount}; "
          f"total {single.total} vs {quote.total} cumulative")

    # --- 9. the cap binds and the last award is scaled down ----------------------
    capped = DiscountEngine(CumulativeStacking(), DiscountCap(max_ratio=Decimal("0.10")), clock)
    for promo in engine.promotions:
        capped.register(promo)
    limited = capped.quote(cart)
    assert limited.discount_total == limited.allowance, (limited.discount_total, limited.allowance)
    assert limited.discount_total <= apply_rate(cart.subtotal, Decimal("0.10"))
    print(f"\ncap at 10%: discount held to {limited.discount_total} of a {cart.subtotal} cart "
          f"({len(limited.awards)} awards, {len(limited.skipped)} skipped)")

    # --- 10. refunds: the discount follows the unit back ------------------------
    unit = quote.refund_for("CRO-02", 1)
    everything = sum_money(
        (quote.refund_for(l.line.sku, l.line.quantity) for l in quote.lines), cart.zero
    )
    assert unit < croissants.line.unit_price, "a refund must not return the undiscounted price"
    assert everything == quote.total, (everything, quote.total)
    print(f"\nrefund 1 croissant: {unit} (list price {croissants.line.unit_price}); "
          f"refunding the whole order returns exactly {everything}")
    try:
        quote.refund_for("CRO-02", 99)
        raise AssertionError("over-refund should have raised")
    except RefundError as exc:
        print(f"over-refund refused: {exc}")

    # --- 11. promotion windows close --------------------------------------------
    flash = DiscountEngine(clock=clock)
    flash.register(PercentageOff(
        id="flash", label="flash hour", rate=Decimal("0.50"),
        active_from=clock.now, active_until=clock.now + 3600.0,
    ))
    assert flash.quote(cart).discount_total.is_positive
    clock.advance(3600.0)
    expired = flash.quote(cart)
    assert expired.discount_total == cart.zero and expired.skipped[0].reason.endswith("window")
    print(f"one second past the window: {expired.skipped[0].reason}, total {expired.total}")
    clock.advance(-3600.0)

    # --- 12. pricing while merchandising mutates the catalogue ------------------
    # A quote may see the catalogue with or without the churning promotion, but never half of it.
    flash_promo = PercentageOff(id="tmp", label="temporary", rate=Decimal("0.05"))
    engine.register(flash_promo)
    with_tmp = engine.quote(cart).total
    engine.retire("tmp")
    without_tmp = engine.quote(cart).total
    totals: list[Money] = []
    collect = threading.Lock()

    def price_repeatedly() -> None:
        local = [engine.quote(cart).total for _ in range(25)]
        with collect:
            totals.extend(local)

    def churn() -> None:
        for _ in range(25):
            engine.register(flash_promo)
            engine.retire("tmp")

    threads = [threading.Thread(target=price_repeatedly) for _ in range(6)]
    threads.append(threading.Thread(target=churn))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(totals) == 150 and set(totals) <= {with_tmp, without_tmp}, sorted(map(str, totals))
    print(f"\n150 concurrent quotes during catalogue churn saw only whole catalogues: "
          f"every total was {without_tmp} or {with_tmp}")

    print("all discount engine invariants hold")


if __name__ == "__main__":
    demo()
