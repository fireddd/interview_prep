"""
Machine Coding Exercise — Day 62: Discount / Coupon / Offer Engine
Time limit: 90 minutes

=============================================================================
PROBLEM
=============================================================================
Build the checkout pricing engine used by e-commerce / food-delivery apps
(Flipkart, Meesho, Swiggy, Zomato). Given a cart and the user, apply the
eligible offers and return the final payable amount plus a breakdown.

REQUIREMENTS
  1. Support multiple offer TYPES behind one interface:
       - Flat amount off.
       - Percentage off with a max cap.
       - Free delivery above a cart threshold.
     (The reference adds buy-X-get-Y and first-order too; these three are the
      minimum you must implement to pass the tests.)
  2. Each offer has ELIGIBILITY rules: minimum cart value and a validity
     window at least. An offer applies only if ALL its rules pass.
  3. STACKABLE offers combine by priority; percentage offers discount the
     running total left after earlier offers. A discount can never push the
     payable below zero.
  4. Adding a new offer TYPE must not require editing the engine (OCP).

CONSTRAINTS
  - In-memory, stdlib only. No DB / UI / network / threads. No input().
  - Integer rupees for money (no floats).

EXTENSION (attempt if time remains)
  - Add a coupon-code-gated offer: a CouponCodeRule so an offer only applies
    when the user typed the matching code. Prove it via a test.

RUBRIC
  - Working demo (tests pass)................... 30%
  - Class design & SRP......................... 20%
  - Extensibility & OCP (new type/rule)........ 20%
  - Correctness & edge cases................... 20%
  - Cleanliness................................ 10%

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1: Which pattern lets you add a new offer type without touching the engine?
    A) Observer  B) Strategy  C) Singleton  D) Facade

Q2: Which pattern best models a list of eligibility checks that ALL must pass?
    A) Chain of Responsibility / rules pipeline  B) Visitor
    C) Memento  D) Flyweight

Q3: A percentage offer of 10% cap Rs.150 on a Rs.5000 cart discounts how much?
    A) 500  B) 150  C) 350  D) 0

Q4: Why thread a "running total" through the offers instead of always using
    the cart subtotal?
    A) To make it thread-safe
    B) So stacked percentage offers apply to the amount left after earlier ones
    C) To avoid recomputing the subtotal
    D) It has no effect

Q5: An offer marked stackable=False should...
    A) never apply
    B) apply only alone, not combined with other offers
    C) apply last
    D) apply twice

Answers: Q1-B, Q2-A, Q3-B, Q4-B, Q5-B
=============================================================================
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto


# ---------------------------------------------------------------------------
# Given scaffolding (do not change) — enums + value objects.
# ---------------------------------------------------------------------------

class Category(Enum):
    GROCERY = auto()
    ELECTRONICS = auto()
    FOOD = auto()


@dataclass(frozen=True)
class LineItem:
    name: str
    category: Category
    unit_price: int
    quantity: int

    @property
    def line_total(self) -> int:
        return self.unit_price * self.quantity


@dataclass
class User:
    user_id: str
    order_count: int = 0


class Cart:
    def __init__(self, items: list[LineItem], delivery_fee: int = 0):
        self._items = list(items)
        self.delivery_fee = delivery_fee

    @property
    def items(self) -> list[LineItem]:
        return list(self._items)

    @property
    def subtotal(self) -> int:
        return sum(i.line_total for i in self._items)

    def is_empty(self) -> bool:
        return not self._items


@dataclass
class AppliedOffer:
    code: str
    description: str
    discount: int


@dataclass
class OfferContext:
    cart: Cart
    user: User
    now: datetime
    running_total: int
    delivery_fee: int
    applied: list[AppliedOffer] = field(default_factory=list)

    def add(self, code: str, description: str, discount: int) -> None:
        # TODO(you): clamp discount to [0, running_total], subtract it from
        # running_total, and append an AppliedOffer (skip if it is 0).
        raise NotImplementedError


@dataclass
class CheckoutResult:
    subtotal: int
    delivery_fee: int
    total_discount: int
    payable: int
    breakdown: list[AppliedOffer]


# ---------------------------------------------------------------------------
# TODO(you): implement the rules, offers, and engine below.
# ---------------------------------------------------------------------------

class EligibilityRule(ABC):
    @abstractmethod
    def is_satisfied(self, ctx: OfferContext, code: str) -> bool: ...


class MinCartValueRule(EligibilityRule):
    def __init__(self, minimum: int):
        self._minimum = minimum

    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        # TODO(you): cart subtotal must be >= minimum.
        raise NotImplementedError


class ValidityWindowRule(EligibilityRule):
    def __init__(self, starts_at: datetime, ends_at: datetime):
        self._starts_at = starts_at
        self._ends_at = ends_at

    def is_satisfied(self, ctx: OfferContext, code: str) -> bool:
        # TODO(you): ctx.now must be within [starts_at, ends_at].
        raise NotImplementedError


class Offer(ABC):
    def __init__(self, code, description, rules, priority=100, stackable=True):
        self.code = code
        self.description = description
        self.rules = rules
        self.priority = priority
        self.stackable = stackable

    def is_eligible(self, ctx: OfferContext, entered_code: str) -> bool:
        # TODO(you): eligible iff every rule is satisfied.
        raise NotImplementedError

    @abstractmethod
    def apply(self, ctx: OfferContext) -> None: ...


class FlatOffer(Offer):
    def __init__(self, code, description, amount, **kw):
        super().__init__(code, description, **kw)
        self._amount = amount

    def apply(self, ctx: OfferContext) -> None:
        # TODO(you): knock `amount` off via ctx.add.
        raise NotImplementedError


class PercentageOffer(Offer):
    def __init__(self, code, description, percent, max_cap, **kw):
        super().__init__(code, description, **kw)
        self._percent = percent
        self._max_cap = max_cap

    def apply(self, ctx: OfferContext) -> None:
        # TODO(you): percent% of running_total, capped at max_cap.
        raise NotImplementedError


class FreeDeliveryOffer(Offer):
    def apply(self, ctx: OfferContext) -> None:
        # TODO(you): waive the delivery fee.
        raise NotImplementedError


class OfferEngine:
    def __init__(self, offers: list[Offer]):
        self._offers = list(offers)

    def register(self, offer: Offer) -> None:
        self._offers.append(offer)

    def checkout(self, cart, user, entered_code="", now=None) -> CheckoutResult:
        # TODO(you):
        #   1. Build an OfferContext with running_total = subtotal + delivery.
        #   2. Empty cart -> zero discount, payable = delivery_fee.
        #   3. Filter eligible offers; among stackable ones sort by priority
        #      and apply all. (Bonus: an exclusive offer applies alone.)
        #   4. Return a CheckoutResult with the breakdown.
        raise NotImplementedError


# ===========================================================================
# REFERENCE SOLUTION (don't peek until done)
# ===========================================================================

class _CtxMixin:
    """Kept separate so the reference doesn't collide with your stubs above."""


def _ref_add(ctx: OfferContext, code, description, discount) -> None:
    discount = max(0, min(discount, ctx.running_total))
    if discount == 0:
        return
    ctx.running_total -= discount
    ctx.applied.append(AppliedOffer(code, description, discount))


class RefMinCartValueRule(EligibilityRule):
    def __init__(self, minimum: int):
        self._minimum = minimum

    def is_satisfied(self, ctx, code):
        return ctx.cart.subtotal >= self._minimum


class RefValidityWindowRule(EligibilityRule):
    def __init__(self, starts_at, ends_at):
        self._starts_at = starts_at
        self._ends_at = ends_at

    def is_satisfied(self, ctx, code):
        return self._starts_at <= ctx.now <= self._ends_at


class RefCouponCodeRule(EligibilityRule):
    def __init__(self, required_code):
        self._required_code = required_code

    def is_satisfied(self, ctx, code):
        return code == self._required_code


class RefOffer(ABC):
    def __init__(self, code, description, rules, priority=100, stackable=True):
        self.code = code
        self.description = description
        self.rules = rules
        self.priority = priority
        self.stackable = stackable

    def is_eligible(self, ctx, entered_code):
        return all(r.is_satisfied(ctx, entered_code) for r in self.rules)

    @abstractmethod
    def apply(self, ctx): ...


class RefFlatOffer(RefOffer):
    def __init__(self, code, description, amount, **kw):
        super().__init__(code, description, **kw)
        self._amount = amount

    def apply(self, ctx):
        _ref_add(ctx, self.code, self.description, self._amount)


class RefPercentageOffer(RefOffer):
    def __init__(self, code, description, percent, max_cap, **kw):
        super().__init__(code, description, **kw)
        self._percent = percent
        self._max_cap = max_cap

    def apply(self, ctx):
        raw = ctx.running_total * self._percent // 100
        _ref_add(ctx, self.code, self.description, min(raw, self._max_cap))


class RefFreeDeliveryOffer(RefOffer):
    def apply(self, ctx):
        _ref_add(ctx, self.code, self.description, ctx.delivery_fee)


class RefOfferEngine:
    def __init__(self, offers):
        self._offers = list(offers)

    def register(self, offer):
        self._offers.append(offer)

    def checkout(self, cart, user, entered_code="", now=None):
        now = now or datetime.now()
        ctx = OfferContext(
            cart=cart, user=user, now=now,
            running_total=cart.subtotal + cart.delivery_fee,
            delivery_fee=cart.delivery_fee,
        )
        if cart.is_empty():
            return CheckoutResult(0, cart.delivery_fee, 0, cart.delivery_fee, [])

        eligible = [o for o in self._offers if o.is_eligible(ctx, entered_code)]
        ordered = sorted(eligible, key=lambda o: o.priority)
        exclusive = [o for o in ordered if not o.stackable]
        chosen = [exclusive[0]] if exclusive else ordered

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


# ===========================================================================
# TESTS — exercise the REFERENCE solution so this file runs green as shipped.
# Point these at YOUR classes (drop the Ref prefix) to grade your work.
# ===========================================================================

def tests() -> None:
    now = datetime(2026, 7, 3, 12, 0, 0)
    window = (now - timedelta(days=1), now + timedelta(days=1))
    expired = (now - timedelta(days=10), now - timedelta(days=5))

    flat = RefFlatOffer(
        "FLAT100", "Rs.100 off above Rs.500", amount=100, priority=10,
        rules=[RefMinCartValueRule(500), RefValidityWindowRule(*window)],
    )
    pct = RefPercentageOffer(
        "SAVE10", "10% off up to Rs.150", percent=10, max_cap=150, priority=20,
        rules=[RefMinCartValueRule(300), RefValidityWindowRule(*window)],
    )
    free_del = RefFreeDeliveryOffer(
        "FREEDEL", "Free delivery above Rs.400", priority=30,
        rules=[RefMinCartValueRule(400)],
    )
    stale = RefPercentageOffer(
        "OLD5", "expired", percent=5, max_cap=100, priority=50,
        rules=[RefValidityWindowRule(*expired)],
    )
    engine = RefOfferEngine([flat, pct, free_del, stale])

    user = User("u1", order_count=5)
    cart = Cart(
        [LineItem("Headphones", Category.ELECTRONICS, 600, 1),
         LineItem("Cable", Category.ELECTRONICS, 100, 2)],
        delivery_fee=50,
    )
    # subtotal 800, +50 => 850; -100 flat => 750; 10% of 750 = 75 => 675;
    # free delivery -50 => 625. Expired offer excluded.
    r = engine.checkout(cart, user, now=now)
    assert {a.code for a in r.breakdown} == {"FLAT100", "SAVE10", "FREEDEL"}, r.breakdown
    assert r.total_discount == 225, r.total_discount
    assert r.payable == 625, r.payable

    # Percentage cap bites on a big cart.
    big = Cart([LineItem("TV", Category.ELECTRONICS, 5000, 1)])
    rb = engine.checkout(big, user, now=now)
    save = next(a for a in rb.breakdown if a.code == "SAVE10")
    assert save.discount == 150, save.discount

    # Empty cart and sub-threshold cart apply nothing.
    empty = engine.checkout(Cart([], delivery_fee=30), user, now=now)
    assert empty.total_discount == 0 and empty.payable == 30, empty
    tiny = engine.checkout(Cart([LineItem("Pen", Category.GROCERY, 50, 1)]),
                           user, now=now)
    assert tiny.total_discount == 0 and tiny.payable == 50, tiny

    # Discount never drives payable negative.
    huge = RefFlatOffer("MEGA", "Rs.9999 off", amount=9999, priority=1,
                        rules=[RefMinCartValueRule(0)])
    e2 = RefOfferEngine([huge])
    r2 = e2.checkout(Cart([LineItem("Soap", Category.GROCERY, 40, 1)]),
                     user, now=now)
    assert r2.payable == 0, r2.payable

    # EXTENSION: coupon-code-gated offer, no engine change.
    coded = RefFlatOffer("SECRET50", "Rs.50 off with SUMMER", amount=50,
                         priority=15,
                         rules=[RefCouponCodeRule("SUMMER"),
                                RefMinCartValueRule(200)])
    engine.register(coded)
    without = engine.checkout(cart, user, now=now)
    with_code = engine.checkout(cart, user, entered_code="SUMMER", now=now)
    assert "SECRET50" not in {a.code for a in without.breakdown}
    assert "SECRET50" in {a.code for a in with_code.breakdown}
    # The extra Rs.50 flat shrinks the base SAVE10 discounts, so SAVE10 falls
    # from 75 to 70: net discount rises by 45, not 50. Payable must drop.
    assert with_code.total_discount == 270, with_code.total_discount
    assert with_code.payable < without.payable


if __name__ == "__main__":
    tests()
    print("All tests passed.")
