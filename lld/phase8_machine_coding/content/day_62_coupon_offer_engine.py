"""
=============================================================================
Day 62 — Machine Coding Round: Discount / Coupon / Offer Engine
=============================================================================

This is the "in-a-timer" machine-coding round used by Flipkart, Meesho,
Swiggy and Zomato. You get ~90 minutes, one file, in-memory only. The grader
runs your demo and then asks you to bolt on a new offer TYPE live to see if
your abstractions actually hold (OCP). Optimise for a clean, extensible core,
not for feature count.

-----------------------------------------------------------------------------
PROBLEM STATEMENT
-----------------------------------------------------------------------------
Build the pricing engine that sits between the cart and checkout. Given a
cart (line items with category, unit price, quantity) and the user placing the
order, compute the final payable amount after applying the applicable offers.
An "offer" is a rule that reduces the payable amount (or gives free items /
free delivery). Many offers can exist at once; the engine decides which ones
are ELIGIBLE, which ones may STACK, and in what ORDER they apply.

-----------------------------------------------------------------------------
FUNCTIONAL REQUIREMENTS
-----------------------------------------------------------------------------
1. Support multiple offer TYPES behind one interface:
     - FLAT amount off (e.g. Rs.100 off).
     - PERCENTAGE off with a max cap (e.g. 10% off up to Rs.150).
     - BUY-X-GET-Y-FREE on a category (cheapest qualifying units become free).
     - FREE DELIVERY above a cart threshold.
     - FIRST-ORDER / new-user offer.
2. Each offer carries ELIGIBILITY rules: minimum cart value, applicable
   categories, allowed user segment (NEW / REGULAR / PLUS), and a validity
   window [starts_at, ends_at]. An offer applies only if ALL its rules pass.
3. STACKING: some offers are stackable, some are exclusive. The engine must
   apply a valid combination and never let two exclusive offers combine.
4. Apply offers in a defined PRECEDENCE (priority) and compute the running
   total correctly (a percentage offer applies to the total left after earlier
   discounts).
5. Adding a brand-new offer type must require NO change to the engine (OCP).
6. Deterministic, explainable output: return a breakdown of what was applied.

-----------------------------------------------------------------------------
CONSTRAINTS
-----------------------------------------------------------------------------
- Pure in-memory. stdlib only. No DB, no UI, no network, no threads.
- No input(); the demo is fully scripted and unattended.
- Money is handled in integer paise-free rupees here for clarity; in a real
  round say aloud that you'd use integer minor-units / Decimal, never float.

-----------------------------------------------------------------------------
CLARIFYING QUESTIONS (ask these in the first 5 minutes)
-----------------------------------------------------------------------------
- Can multiple offers stack, or is it strictly one best offer per order?
- If stacking, is there a global cap on total discount?
- Percentage-off: does the cap apply per-offer or across the order?
- Buy-X-get-Y: are the free units the cheapest or the most expensive?
- Is delivery fee discountable, and does it count toward the min-cart check?
- Do we auto-apply the best offer, or does the user pick / enter a code?
- What is the tie-break when two combos yield the same total?

-----------------------------------------------------------------------------
OUT OF SCOPE (say so explicitly)
-----------------------------------------------------------------------------
- Persistence, payment capture, refunds, taxes/GST, currency conversion.
- Per-user redemption limits and fraud checks (mention, don't build).
- Concurrency / distributed coupon-budget accounting.

-----------------------------------------------------------------------------
LIVE EXTENSIONS the interviewer commonly adds mid-round
-----------------------------------------------------------------------------
- "Add a coupon-code-gated offer" -> new Offer subclass + a CouponCodeRule in
  the eligibility pipeline. The engine does NOT change (Strategy + rules
  pipeline = OCP). This file demonstrates exactly this at the end of main().
- "Add a global cap of Rs.500 total discount" -> a post-processing clamp in
  the engine's aggregation step, one place.
- "Only the single best offer, not a stack" -> swap the CombinationSelector
  strategy; the offers themselves are untouched.

-----------------------------------------------------------------------------
EVALUATION RUBRIC (how this round is scored)
-----------------------------------------------------------------------------
- Working demo (happy path + edge cases run green).......... 30%
- Class design & SRP (offers, rules, engine separated)..... 20%
- Extensibility & OCP (new type/rule w/o engine edits)..... 20%
- Correctness & edge cases (caps, empty cart, expiry)...... 20%
- Cleanliness (naming, no dead code, readable)............. 10%

-----------------------------------------------------------------------------
DESIGN (entities + patterns + why)
-----------------------------------------------------------------------------
Entities:
  Category(Enum), UserSegment(Enum)
  LineItem              — category, unit_price, quantity (value object)
  Cart                  — items + delivery_fee; computes subtotal
  User                  — segment + order_count (drives new-user rules)
  OfferContext          — the mutable running result passed down the pipeline
  AppliedOffer          — record of one offer's effect (for the breakdown)

Patterns:
  Strategy              — each offer TYPE is an Offer subclass with apply().
                          Adding a type = adding a class. Engine never edits.
  Chain of Responsibility / rules pipeline
                        — EligibilityRule objects (MinCartValue, Category,
                          Segment, Validity, CouponCode). An offer is eligible
                          iff every rule in its list passes. New rule = new
                          class dropped into an offer's rule list.
  Strategy (again)      — CombinationSelector decides stack-vs-best. Swapping
                          "best single" for "greedy stack" is a one-line change.
  Facade                — OfferEngine.checkout() is the single entry point.

Why: the two axes of change (new offer type, new eligibility rule) are each
isolated behind an interface, so the engine's control flow is closed for
modification but open for extension.

-----------------------------------------------------------------------------
TIME BUDGET (90 minutes)
-----------------------------------------------------------------------------
  00-08  Clarify + agree scope + sketch entities on the board.
  08-20  Cart / LineItem / User / enums + Cart.subtotal.
  20-35  Offer ABC + EligibilityRule ABC + 2 rules; wire eligibility.
  35-60  Implement the 5 offer types (apply logic + caps + free items).
  60-72  OfferEngine: sort by priority, run selector, aggregate breakdown.
  72-85  main(): happy path + edge cases with asserts.
  85-90  Live extension (coupon-code offer) + KEY TAKEAWAYS talk-through.
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto


# ---------------------------------------------------------------------------
# Enums + value objects
# ---------------------------------------------------------------------------

class Category(Enum):
    GROCERY = auto()
    ELECTRONICS = auto()
    FASHION = auto()
    FOOD = auto()


class UserSegment(Enum):
    NEW = auto()
    REGULAR = auto()
    PLUS = auto()          # loyalty / subscription tier


@dataclass(frozen=True)
class LineItem:
    """One line in the cart. Immutable value object."""
    name: str
    category: Category
    unit_price: int        # rupees; integer to avoid float money bugs
    quantity: int

    @property
    def line_total(self) -> int:
        return self.unit_price * self.quantity


@dataclass
class User:
    user_id: str
    segment: UserSegment
    order_count: int = 0   # 0 => genuinely new user

    @property
    def is_first_order(self) -> bool:
        return self.order_count == 0


class Cart:
    """Holds line items and the delivery fee; knows how to total itself."""

    def __init__(self, items: list[LineItem], delivery_fee: int = 0):
        self._items = list(items)
        self.delivery_fee = delivery_fee

    @property
    def items(self) -> list[LineItem]:
        return list(self._items)

    @property
    def subtotal(self) -> int:
        return sum(i.line_total for i in self._items)

    def category_units(self, category: Category) -> list[int]:
        """Flatten a category's items into a list of per-unit prices.

        Used by buy-X-get-Y to pick the cheapest units to make free.
        """
        prices: list[int] = []
        for item in self._items:
            if item.category is category:
                prices.extend([item.unit_price] * item.quantity)
        return prices

    def is_empty(self) -> bool:
        return not self._items


# ---------------------------------------------------------------------------
# Offer context + applied-offer record (the pipeline's shared state)
# ---------------------------------------------------------------------------

@dataclass
class AppliedOffer:
    """A record of one offer's effect, for the final breakdown."""
    code: str
    description: str
    discount: int          # amount knocked off the payable (>= 0)


@dataclass
class OfferContext:
    """Mutable state threaded through offer application.

    `running_total` starts at cart subtotal + delivery and shrinks as offers
    apply. `applied` accumulates the audit trail. Percentage offers read
    `running_total` so they discount what's left after earlier offers.
    """
    cart: Cart
    user: User
    now: datetime
    running_total: int
    delivery_fee: int
    applied: list[AppliedOffer] = field(default_factory=list)

    def add(self, code: str, description: str, discount: int) -> None:
        discount = max(0, min(discount, self.running_total))
        if discount == 0:
            return
        self.running_total -= discount
        self.applied.append(AppliedOffer(code, description, discount))


# ---------------------------------------------------------------------------
# Eligibility rules — Chain-of-Responsibility style pipeline.
# An offer is eligible iff EVERY rule in its list passes for the context.
# Adding a new rule = adding a class; no engine or offer-base edit.
# ---------------------------------------------------------------------------

class EligibilityRule(ABC):
    @abstractmethod
    def is_satisfied(self, ctx: OfferContext, code: str) -> bool: ...


class MinCartValueRule(EligibilityRule):
    def __init__(self, minimum: int):
        self._minimum = minimum

    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        return ctx.cart.subtotal >= self._minimum


class CategoryRule(EligibilityRule):
    """Cart must contain at least one item in an allowed category."""

    def __init__(self, allowed: set[Category]):
        self._allowed = allowed

    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        return any(i.category in self._allowed for i in ctx.cart.items)


class SegmentRule(EligibilityRule):
    def __init__(self, allowed: set[UserSegment]):
        self._allowed = allowed

    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        return ctx.user.segment in self._allowed


class FirstOrderRule(EligibilityRule):
    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        return ctx.user.is_first_order


class ValidityWindowRule(EligibilityRule):
    def __init__(self, starts_at: datetime, ends_at: datetime):
        self._starts_at = starts_at
        self._ends_at = ends_at

    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        return self._starts_at <= ctx.now <= self._ends_at


class CouponCodeRule(EligibilityRule):
    """Gate an offer behind a typed coupon code (used by the live extension)."""

    def __init__(self, required_code: str):
        self._required_code = required_code

    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        return code == self._required_code


# ---------------------------------------------------------------------------
# Offer types — Strategy pattern. Each type is a subclass implementing apply().
# The engine handles ANY Offer through this interface, so a new type is a new
# class with zero engine changes.
# ---------------------------------------------------------------------------

class Offer(ABC):
    def __init__(
        self,
        code: str,
        description: str,
        rules: list[EligibilityRule],
        priority: int = 100,
        stackable: bool = True,
    ):
        self.code = code
        self.description = description
        self.rules = rules
        self.priority = priority        # lower number = applied earlier
        self.stackable = stackable      # exclusive offers set this False

    def is_eligible(self, ctx: OfferContext, entered_code: str) -> bool:
        return all(r.is_satisfied(ctx, entered_code) for r in self.rules)

    @abstractmethod
    def apply(self, ctx: OfferContext) -> None:
        """Mutate ctx (via ctx.add) with this offer's effect."""


class FlatOffer(Offer):
    def __init__(self, code, description, amount: int, **kw):
        super().__init__(code, description, **kw)
        self._amount = amount

    def apply(self, ctx: OfferContext) -> None:
        ctx.add(self.code, self.description, self._amount)


class PercentageOffer(Offer):
    def __init__(self, code, description, percent: int, max_cap: int, **kw):
        super().__init__(code, description, **kw)
        self._percent = percent
        self._max_cap = max_cap

    def apply(self, ctx: OfferContext) -> None:
        raw = ctx.running_total * self._percent // 100
        ctx.add(self.code, self.description, min(raw, self._max_cap))


class BuyXGetYFreeOffer(Offer):
    """Buy `buy_qty` from a category, get `free_qty` cheapest units free."""

    def __init__(self, code, description, category: Category,
                 buy_qty: int, free_qty: int, **kw):
        super().__init__(code, description, **kw)
        self._category = category
        self._buy_qty = buy_qty
        self._free_qty = free_qty

    def apply(self, ctx: OfferContext) -> None:
        prices = sorted(ctx.cart.category_units(self._category))
        group = self._buy_qty + self._free_qty
        num_groups = len(prices) // group
        free_units = num_groups * self._free_qty
        discount = sum(prices[:free_units])   # cheapest units are free
        ctx.add(self.code, self.description, discount)


class FreeDeliveryOffer(Offer):
    """Waive the delivery fee (the fee is folded into running_total)."""

    def apply(self, ctx: OfferContext) -> None:
        ctx.add(self.code, self.description, ctx.delivery_fee)


class FirstOrderOffer(Offer):
    """New-user welcome: percentage off with a cap. Reuses percentage math but
    is a distinct type so its intent and eligibility read clearly."""

    def __init__(self, code, description, percent: int, max_cap: int, **kw):
        super().__init__(code, description, **kw)
        self._percent = percent
        self._max_cap = max_cap

    def apply(self, ctx: OfferContext) -> None:
        raw = ctx.running_total * self._percent // 100
        ctx.add(self.code, self.description, min(raw, self._max_cap))


# ---------------------------------------------------------------------------
# Combination selector — Strategy for stack-vs-best.
# ---------------------------------------------------------------------------

class CombinationSelector(ABC):
    @abstractmethod
    def select(self, eligible: list[Offer]) -> list[Offer]:
        """Choose which eligible offers actually apply, in application order."""


class GreedyStackSelector(CombinationSelector):
    """Apply every stackable offer by priority. At most one exclusive offer
    (the highest-priority one) is allowed, and only if nothing stackable
    precedes it in a conflicting way — here: exclusive kills all others."""

    def select(self, eligible: list[Offer]) -> list[Offer]:
        ordered = sorted(eligible, key=lambda o: o.priority)
        exclusive = [o for o in ordered if not o.stackable]
        if exclusive:
            # An exclusive offer cannot combine; take the best (lowest priority)
            # exclusive one alone.
            return [exclusive[0]]
        return ordered


class BestSingleSelector(CombinationSelector):
    """Pick the ONE offer that yields the largest discount (no stacking)."""

    def __init__(self, engine: "OfferEngine"):
        self._engine = engine

    def select(self, eligible: list[Offer]) -> list[Offer]:
        best: Offer | None = None
        best_discount = -1
        for offer in eligible:
            discount = self._engine.dry_run_discount(offer)
            if discount > best_discount:
                best_discount = discount
                best = offer
        return [best] if best else []


# ---------------------------------------------------------------------------
# The engine (Facade). Closed for modification: it only ever talks to the
# Offer / EligibilityRule / CombinationSelector interfaces.
# ---------------------------------------------------------------------------

@dataclass
class CheckoutResult:
    subtotal: int
    delivery_fee: int
    total_discount: int
    payable: int
    breakdown: list[AppliedOffer]


class OfferEngine:
    def __init__(self, offers: list[Offer],
                 selector: CombinationSelector | None = None):
        self._offers = list(offers)
        # Default: greedy stacking. Swap for BestSingleSelector to switch modes.
        self._selector = selector or GreedyStackSelector()
        self._pending_ctx: OfferContext | None = None

    def register(self, offer: Offer) -> None:
        """Add an offer at runtime — used to demo the live extension."""
        self._offers.append(offer)

    def _make_context(self, cart: Cart, user: User, now: datetime) -> OfferContext:
        return OfferContext(
            cart=cart,
            user=user,
            now=now,
            running_total=cart.subtotal + cart.delivery_fee,
            delivery_fee=cart.delivery_fee,
        )

    def dry_run_discount(self, offer: Offer) -> int:
        """Apply one offer against a fresh copy of the pending context and
        report its discount. Lets BestSingleSelector compare offers without
        mutating real state."""
        assert self._pending_ctx is not None
        base = self._pending_ctx
        probe = OfferContext(
            cart=base.cart, user=base.user, now=base.now,
            running_total=base.running_total, delivery_fee=base.delivery_fee,
        )
        offer.apply(probe)
        return sum(a.discount for a in probe.applied)

    def checkout(self, cart: Cart, user: User,
                 entered_code: str = "", now: datetime | None = None
                 ) -> CheckoutResult:
        now = now or datetime.now()
        ctx = self._make_context(cart, user, now)
        self._pending_ctx = ctx

        if cart.is_empty():
            return CheckoutResult(0, cart.delivery_fee, 0,
                                  cart.delivery_fee, [])

        eligible = [o for o in self._offers if o.is_eligible(ctx, entered_code)]
        chosen = self._selector.select(eligible)

        for offer in chosen:
            offer.apply(ctx)

        total_discount = sum(a.discount for a in ctx.applied)
        return CheckoutResult(
            subtotal=cart.subtotal,
            delivery_fee=cart.delivery_fee,
            total_discount=total_discount,
            payable=ctx.running_total,
            breakdown=list(ctx.applied),
        )


# ---------------------------------------------------------------------------
# Demo driver: happy path + edge cases + live extension. All assert-checked.
# ---------------------------------------------------------------------------

def _print_result(label: str, r: CheckoutResult) -> None:
    print(f"\n{label}")
    print(f"  subtotal={r.subtotal} delivery={r.delivery_fee} "
          f"discount={r.total_discount} payable={r.payable}")
    for a in r.breakdown:
        print(f"    - [{a.code}] {a.description}: -{a.discount}")


def main() -> None:
    print("=" * 70)
    print("Day 62 — Coupon / Offer Engine (Flipkart / Swiggy style)")
    print("=" * 70)

    now = datetime(2026, 7, 3, 12, 0, 0)
    window = (now - timedelta(days=1), now + timedelta(days=1))
    expired = (now - timedelta(days=10), now - timedelta(days=5))

    # --- Offer catalogue -----------------------------------------------------
    flat = FlatOffer(
        "FLAT100", "Rs.100 off above Rs.500", amount=100, priority=10,
        rules=[MinCartValueRule(500), ValidityWindowRule(*window)],
    )
    pct = PercentageOffer(
        "SAVE10", "10% off up to Rs.150", percent=10, max_cap=150, priority=20,
        rules=[MinCartValueRule(300), ValidityWindowRule(*window)],
    )
    bxgy = BuyXGetYFreeOffer(
        "B2G1FOOD", "Buy 2 get 1 free on Food", Category.FOOD,
        buy_qty=2, free_qty=1, priority=5,
        rules=[CategoryRule({Category.FOOD})],
    )
    free_del = FreeDeliveryOffer(
        "FREEDEL", "Free delivery above Rs.400", priority=30,
        rules=[MinCartValueRule(400)],
    )
    first = FirstOrderOffer(
        "WELCOME", "New-user 20% off up to Rs.200", percent=20, max_cap=200,
        priority=1, stackable=False,   # exclusive welcome offer
        rules=[FirstOrderRule(), SegmentRule({UserSegment.NEW})],
    )
    stale = PercentageOffer(
        "OLD5", "expired 5% off", percent=5, max_cap=100, priority=50,
        rules=[ValidityWindowRule(*expired)],
    )

    engine = OfferEngine([flat, pct, bxgy, free_del, first, stale])

    # --- Case 1: happy path, regular user, stacking --------------------------
    regular = User("u1", UserSegment.REGULAR, order_count=5)
    cart1 = Cart(
        [
            LineItem("Headphones", Category.ELECTRONICS, 600, 1),
            LineItem("Cable", Category.ELECTRONICS, 100, 2),
        ],
        delivery_fee=50,
    )
    # subtotal=800, +delivery 50 => running 850
    # bxgy: no food -> not eligible. first: not new. stale: expired.
    # eligible & stackable: flat(-100), pct(10% of 750 = 75), freedel(-50)
    r1 = engine.checkout(cart1, regular, now=now)
    _print_result("Case 1: regular user, stacked offers", r1)
    codes1 = {a.code for a in r1.breakdown}
    assert codes1 == {"FLAT100", "SAVE10", "FREEDEL"}, codes1
    # 850 -100 = 750; 10% of 750 = 75 -> 675; freedel -50 -> 625
    assert r1.total_discount == 225, r1.total_discount
    assert r1.payable == 625, r1.payable

    # --- Case 2: new user hits the EXCLUSIVE welcome offer -------------------
    newbie = User("u2", UserSegment.NEW, order_count=0)
    cart2 = Cart(
        [LineItem("Kurta", Category.FASHION, 500, 1)],
        delivery_fee=40,
    )
    # WELCOME is exclusive -> it alone applies even though FLAT/pct qualify.
    r2 = engine.checkout(cart2, newbie, now=now)
    _print_result("Case 2: new user, exclusive welcome offer", r2)
    assert [a.code for a in r2.breakdown] == ["WELCOME"], r2.breakdown
    # running 540; 20% of 540 = 108, capped at 200 -> 108
    assert r2.total_discount == 108, r2.total_discount
    assert r2.payable == 432, r2.payable

    # --- Case 3: buy-2-get-1-free picks the CHEAPEST unit free ---------------
    cart3 = Cart(
        [
            LineItem("Burger", Category.FOOD, 200, 1),
            LineItem("Fries", Category.FOOD, 100, 1),
            LineItem("Coke", Category.FOOD, 60, 1),
        ],
        delivery_fee=0,
    )
    # 3 food units -> 1 group -> cheapest (60) is free.
    r3 = engine.checkout(cart3, regular, now=now)
    _print_result("Case 3: buy-2-get-1-free (cheapest unit free)", r3)
    b2g1 = next(a for a in r3.breakdown if a.code == "B2G1FOOD")
    assert b2g1.discount == 60, b2g1.discount

    # --- Case 4: edge cases --------------------------------------------------
    empty = engine.checkout(Cart([], delivery_fee=30), regular, now=now)
    assert empty.total_discount == 0 and empty.payable == 30, empty
    # Below every threshold -> no offer applies.
    tiny = engine.checkout(
        Cart([LineItem("Pen", Category.GROCERY, 50, 1)]), regular, now=now)
    assert tiny.total_discount == 0 and tiny.payable == 50, tiny
    print("\nCase 4: empty cart and sub-threshold cart apply nothing. OK")

    # --- Case 5: percentage cap actually bites -------------------------------
    big = Cart([LineItem("TV", Category.ELECTRONICS, 5000, 1)], delivery_fee=0)
    r5 = engine.checkout(big, regular, now=now)
    save = next(a for a in r5.breakdown if a.code == "SAVE10")
    # 10% of (5000 after -100 flat) = 490, capped at 150.
    assert save.discount == 150, save.discount
    print(f"\nCase 5: 10% on a big cart is capped at 150 (got {save.discount}). OK")

    # --- LIVE EXTENSION: interviewer says "add a coupon-code-gated offer" ----
    # No engine change. New offer instance + CouponCodeRule in its pipeline.
    coded = FlatOffer(
        "SECRET50", "Rs.50 off with code SUMMER", amount=50, priority=15,
        rules=[CouponCodeRule("SUMMER"), MinCartValueRule(200)],
    )
    engine.register(coded)

    # Without the code -> not eligible.
    no_code = engine.checkout(cart1, regular, now=now)
    assert "SECRET50" not in {a.code for a in no_code.breakdown}
    # With the code -> stacks in. Note the subtle interaction: the extra Rs.50
    # flat lowers the base SAVE10's percentage applies to, so SAVE10 drops from
    # 75 to 70. Net total discount rises by 45 (50 - 5), NOT a naive 50 — this
    # is exactly why ctx.running_total is threaded through the offers.
    with_code = engine.checkout(cart1, regular, entered_code="SUMMER", now=now)
    _print_result("Live extension: coupon-code offer applied", with_code)
    assert "SECRET50" in {a.code for a in with_code.breakdown}
    assert with_code.total_discount == 270, with_code.total_discount
    assert with_code.payable < no_code.payable

    # --- Swap the selector strategy: best-single instead of stacking ---------
    best_engine = OfferEngine([flat, pct, bxgy, free_del, first, stale])
    best_engine._selector = BestSingleSelector(best_engine)
    r_best = best_engine.checkout(cart1, regular, now=now)
    _print_result("Selector swap: best single offer only", r_best)
    assert len(r_best.breakdown) == 1, r_best.breakdown
    # FLAT100 gives the biggest single discount here.
    assert r_best.breakdown[0].code == "FLAT100", r_best.breakdown

    print("\n" + "=" * 70)
    print("All coupon-engine assertions passed.")
    print("=" * 70)


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# 1. Two axes of change, two abstractions: a new OFFER TYPE is a new Offer
#    subclass (Strategy); a new ELIGIBILITY condition is a new EligibilityRule
#    (Chain of Responsibility). The engine imports neither concrete class, so
#    it is closed for modification (OCP) — proven live by SECRET50 + CouponCodeRule.
# 2. OfferContext carries the running total so percentage offers correctly
#    discount "what's left", and ctx.add() clamps discounts to [0, running]
#    so no offer can ever drive the payable negative.
# 3. Stack-vs-best is itself a Strategy (CombinationSelector). The offers don't
#    know which mode is active; swapping GreedyStack for BestSingle changes
#    behaviour without touching a single offer.
# 4. Exclusive offers (stackable=False) model "this coupon can't combine" — a
#    real rule in Swiggy/Flipkart — without special-casing it in every offer.
# 5. Money is integer rupees here; in the room, say you'd use minor-units or
#    Decimal in production. Floats for money is an instant red flag.

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru: Strategy pattern — multiple offer TYPES behind one
#   interface — the core of this design —
#   https://refactoring.guru/design-patterns/strategy
# - Refactoring.Guru: Chain of Responsibility — stacking/short-circuiting
#   offers as a pipeline of handlers —
#   https://refactoring.guru/design-patterns/chain-of-responsibility
# =============================================================================
