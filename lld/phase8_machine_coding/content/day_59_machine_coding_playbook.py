"""
=============================================================================
DAY 59: THE MACHINE-CODING ROUND PLAYBOOK
=============================================================================

How to crack the machine-coding round at Indian product firms:
Flipkart, Meesho, Swiggy, Zomato, PhonePe, Paytm, Razorpay, CRED, Groww,
Zerodha, Ola, Uber India, Rapido, Zepto.

This is a teaching lesson, not a problem. Run it to see the recommended
submission shape in action.

=============================================================================
WHAT THE ROUND *IS*
=============================================================================

The machine-coding round (a.k.a. "low-level design coding" or "practical
DSA/OOP") is a 90-120 minute live build. You are given ONE problem
statement (Parking Lot, Splitwise, Coupon Engine, Wallet, KV Store, ...)
and asked to produce WORKING, EXTENSIBLE, object-oriented code.

The unwritten contract:
  - IN-MEMORY only. No database, no ORM, no persistence layer.
  - No UI, no web framework, no REST server. A main()/driver is enough.
  - No `input()` at eval time -- you hard-code a demo scenario that runs.
  - Single language of your choice (Python/Java/C++ most common here).
  - You may look up syntax, but not the solution.
  - Often ends with a LIVE EXTENSION ("now add percentage coupons",
    "now make it thread-safe", "now add a second payment method") or a
    FOLLOW-UP DISCUSSION where the interviewer probes your design choices.

The single most important fact: a PARTIALLY-complete program that RUNS and
demonstrates the happy path beats a "complete" design that does not run.
Interviewers run your code (or watch you run it). Compilation/runtime
failure at the end is the most common way strong candidates fail.

=============================================================================
THE EVALUATION RUBRIC (what these firms actually score)
=============================================================================

Roughly in priority order -- earlier items are gating:

  1. WORKING DEMO FIRST
       Does it run? Does main() exercise the core flow end-to-end and
       print/assert sensible output? This is table stakes; many candidates
       lose the round purely here.

  2. CLASS DESIGN & SRP (Single Responsibility)
       Are responsibilities split into cohesive classes? One class = one
       reason to change. Entities (Order, Wallet), services (OrderService),
       and strategies (Coupon) are separated -- not one 400-line God class.

  3. EXTENSIBILITY / OCP (Open-Closed)
       Can a new coupon type / payment method / vehicle type be added
       WITHOUT editing existing classes? Look for interfaces (ABCs) and
       Strategy/Factory seams at exactly the axes the problem will extend.

  4. CORRECTNESS & EDGE CASES
       Out-of-stock, insufficient balance, expired/ineligible coupon,
       duplicate request (idempotency), invalid state transition, empty
       cart, concurrent double-spend. Handle a few explicitly; name the
       rest out loud.

  5. CODE CLEANLINESS
       Naming, small methods, enums instead of magic strings/ints, no dead
       code, consistent style, meaningful asserts. Readable > clever.

  6. APPROPRIATE PATTERNS -- AND *NOT* OVER-ENGINEERING
       Use a pattern only where an extension axis justifies it. A Strategy
       for coupons: yes. An AbstractCouponFactoryBuilderVisitor for a
       90-minute build: no. Over-engineering reads as poor judgement and
       burns the clock. "Just enough design" is itself a scored signal.

What they are NOT grading: micro-optimizations, exotic data structures,
100% test coverage, production concerns (real DB, auth, deployment).

=============================================================================
TIME-BUDGET TEMPLATE (90 minutes)
=============================================================================

  10 min  Requirements & clarify   Pin scope. Ask the 4-5 questions that
                                    change the design. Write down entities,
                                    the ONE core flow, and the likely
                                    extension axis.
  15 min  Core design              Sketch enums, interfaces/ABCs, the
                                    Strategy/State/Observer seams, and the
                                    Service facade. On paper or as stubs.
  45 min  Implement                Happy path FIRST, end to end. Make it
                                    runnable within the first ~20 min of
                                    this block, then flesh out edge cases.
  10 min  Demo / driver            main() that builds a scenario and
                                    asserts outcomes. This is your proof.
  10 min  Extension / buffer       Absorb the live extension, or harden
                                    edge cases, or clean up. Never zero.

For 120 min, scale the implement/extension blocks; the ORDER never changes.

=============================================================================
THE STANDARD APPROACH (memorize this loop)
=============================================================================

  1. CLARIFY      -> lock scope; surface the extension axis early.
  2. ENTITIES &   -> name the nouns (Order, Wallet, Coupon) and the
     INTERFACES      seams (CouponStrategy ABC, PaymentMethod ABC).
  3. HAPPY PATH   -> implement the one golden flow, no edge cases yet.
     FIRST
  4. MAKE IT      -> write main() and run it as EARLY as possible. A
     RUNNABLE        running skeleton de-risks everything after.
     EARLY
  5. THEN EXTEND  -> add edge cases, then the second strategy/method,
                     then the interviewer's live extension.

Clarifying questions that usually matter (pick the load-bearing ones):
  - Scope: which flows are in vs out for today?
  - Multiplicity: single user or many? single warehouse or many?
  - Extension axis: "will there be more coupon types / payment methods?"
  - Concurrency: single-threaded fine, or must it be thread-safe?
  - Money: integers (paise/cents) to avoid float error? (usually yes)
  - Idempotency: can the same request arrive twice?

=============================================================================
COMMON MISTAKES (each one directly maps to a lost rubric point)
=============================================================================

  - NO WORKING main()          -> nothing to run; auto-fail on rubric #1.
  - PREMATURE ABSTRACTION       -> factories/visitors nobody needs; clock
                                   gone, judgement questioned.
  - IGNORING EDGE CASES         -> out-of-stock / insufficient-balance /
                                   double-apply not handled or even named.
  - GOD CLASSES                 -> one class does cart + pricing + payment +
                                   notify; violates SRP, impossible to extend.
  - NO ENUMS / INTERFACES       -> magic strings ("percent"), if/elif chains
                                   on type -> no OCP seam.
  - HARD-CODING                 -> rates/limits/rules baked into logic
                                   instead of data/strategy; can't extend.
  - NO DEMO LEFT                -> ran out of time before writing the driver;
                                   design unproven, reads as incomplete.
  - RE-READING THE PROBLEM      -> not clarifying up front, then rebuilding
                                   halfway through.

=============================================================================
THE REFERENCE SKELETON
=============================================================================

Below is the SHAPE of a good machine-coding submission on a deliberately
tiny problem: apply the best available coupon to a cart and pay from a
wallet. It is intentionally small so the STRUCTURE is visible:

    Enums          -> CouponType (no magic strings)
    Interface/ABC  -> Coupon (abstractmethod discount())
    Strategy seam  -> FlatCoupon / PercentCoupon implement Coupon; adding a
                      third coupon type needs NO edit to existing classes.
    Service facade -> CheckoutService orchestrates: pick best coupon, pay.
    main() driver  -> builds a scenario and ASSERTS outcomes.

This same skeleton scales to Wallet, Order+Inventory, KV Store, etc.
Read it as a template, not as a feature-complete system.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto


# --- Enums: no magic strings anywhere in the logic ---------------------------

class CouponType(Enum):
    FLAT = auto()
    PERCENT = auto()


# --- Entity: money in integer paise to avoid float error ---------------------

@dataclass
class Cart:
    """A tiny cart. In a real build this owns line items + stock reservation."""
    subtotal_paise: int


# --- Interface / ABC: the extension seam -------------------------------------

class Coupon(ABC):
    """Strategy interface. A new coupon type subclasses this -- and NOTHING
    in CheckoutService or the existing coupons needs to change (OCP)."""

    def __init__(self, code: str, coupon_type: CouponType):
        self.code = code
        self.coupon_type = coupon_type

    @abstractmethod
    def discount_paise(self, cart: Cart) -> int:
        """Return the discount this coupon grants for the given cart."""
        raise NotImplementedError


class FlatCoupon(Coupon):
    """FLAT200: take a fixed amount off, capped at the subtotal."""

    def __init__(self, code: str, amount_paise: int):
        super().__init__(code, CouponType.FLAT)
        self._amount_paise = amount_paise

    def discount_paise(self, cart: Cart) -> int:
        return min(self._amount_paise, cart.subtotal_paise)


class PercentCoupon(Coupon):
    """SAVE10: percent off, optionally capped (typical real-world constraint)."""

    def __init__(self, code: str, percent: int, max_discount_paise: int | None = None):
        super().__init__(code, CouponType.PERCENT)
        self._percent = percent
        self._max_discount_paise = max_discount_paise

    def discount_paise(self, cart: Cart) -> int:
        raw = cart.subtotal_paise * self._percent // 100
        if self._max_discount_paise is not None:
            return min(raw, self._max_discount_paise)
        return raw


# --- A second seam: payment. Wallet is one PaymentMethod among many ----------

class InsufficientBalance(Exception):
    pass


@dataclass
class Wallet:
    """Atomic + idempotent debit. Real builds guard this with a lock."""
    balance_paise: int
    _applied: set[str] = field(default_factory=set)

    def debit(self, amount_paise: int, request_id: str) -> None:
        if request_id in self._applied:      # idempotency: replay is a no-op
            return
        if amount_paise > self.balance_paise:
            raise InsufficientBalance(
                f"need {amount_paise}, have {self.balance_paise}"
            )
        self.balance_paise -= amount_paise
        self._applied.add(request_id)


# --- Service facade: orchestrates the flow, owns no low-level rules ----------

@dataclass
class Receipt:
    code_used: str
    discount_paise: int
    charged_paise: int


class CheckoutService:
    """Facade. Picks the best coupon (a small optimization the interviewer
    loves) and charges the wallet. It depends on the Coupon *interface*, not
    on any concrete coupon -- so new coupon types drop in for free."""

    def __init__(self, wallet: Wallet):
        self._wallet = wallet

    def best_coupon(self, cart: Cart, coupons: list[Coupon]) -> Coupon | None:
        if not coupons:
            return None
        return max(coupons, key=lambda c: c.discount_paise(cart))

    def checkout(self, cart: Cart, coupons: list[Coupon], request_id: str) -> Receipt:
        coupon = self.best_coupon(cart, coupons)
        discount = coupon.discount_paise(cart) if coupon else 0
        payable = cart.subtotal_paise - discount
        self._wallet.debit(payable, request_id)     # may raise InsufficientBalance
        return Receipt(
            code_used=coupon.code if coupon else "NONE",
            discount_paise=discount,
            charged_paise=payable,
        )


# --- main(): the driver. Runs the skeleton, asserts every outcome. -----------

def main() -> None:
    print("=" * 70)
    print("  DAY 59 -- MACHINE-CODING SKELETON DEMO (mini coupon + wallet)")
    print("=" * 70)

    cart = Cart(subtotal_paise=100_000)          # Rs 1000.00
    wallet = Wallet(balance_paise=150_000)        # Rs 1500.00
    service = CheckoutService(wallet)

    coupons = [
        FlatCoupon("FLAT200", amount_paise=20_000),                       # Rs 200 off
        PercentCoupon("SAVE10", percent=10, max_discount_paise=15_000),    # 10% capped Rs 150
    ]

    # Scenario 1: best coupon is chosen automatically (FLAT200 = 200 > 100).
    receipt = service.checkout(cart, coupons, request_id="order-1")
    print(f"\n[1] best coupon    : {receipt.code_used}")
    print(f"    discount        : Rs {receipt.discount_paise / 100:.2f}")
    print(f"    charged         : Rs {receipt.charged_paise / 100:.2f}")
    print(f"    wallet left     : Rs {wallet.balance_paise / 100:.2f}")
    assert receipt.code_used == "FLAT200"          # 200 beats capped 100
    assert receipt.discount_paise == 20_000
    assert receipt.charged_paise == 80_000
    assert wallet.balance_paise == 70_000

    # Scenario 2: idempotency -- replaying the SAME request_id must not
    # double-charge. This is the #1 real-world edge case at payment firms.
    receipt_again = service.checkout(cart, coupons, request_id="order-1")
    print(f"\n[2] replay order-1 : wallet still Rs {wallet.balance_paise / 100:.2f}")
    assert wallet.balance_paise == 70_000          # unchanged -> idempotent
    assert receipt_again.charged_paise == 80_000

    # Scenario 3: extension axis proven -- a THIRD coupon type added with
    # zero edits to CheckoutService or the other coupons (OCP in action).
    class FreeDeliveryCoupon(Coupon):
        def __init__(self, code: str, delivery_fee_paise: int):
            super().__init__(code, CouponType.FLAT)
            self._fee = delivery_fee_paise

        def discount_paise(self, cart: Cart) -> int:
            return self._fee

    big_cart = Cart(subtotal_paise=100_000)
    new_coupons = coupons + [FreeDeliveryCoupon("FREEDEL", delivery_fee_paise=30_000)]
    receipt3 = service.checkout(big_cart, new_coupons, request_id="order-2")
    print(f"\n[3] added new coupon type with no service edits -> best now "
          f"{receipt3.code_used} (Rs {receipt3.discount_paise / 100:.2f} off)")
    assert receipt3.code_used == "FREEDEL"

    # Scenario 4: an explicit edge case -- insufficient balance is rejected,
    # not silently swallowed.
    poor_wallet = Wallet(balance_paise=1_000)
    poor_service = CheckoutService(poor_wallet)
    rejected = False
    try:
        poor_service.checkout(cart, coupons, request_id="order-3")
    except InsufficientBalance as exc:
        rejected = True
        print(f"\n[4] insufficient balance correctly rejected: {exc}")
    assert rejected

    print("\nAll skeleton assertions passed. This is the SHAPE to reproduce.")


"""
=============================================================================
KEY TAKEAWAYS
=============================================================================

  1. RUN EARLY, RUN OFTEN. A running happy-path skeleton beats a complete
     design that does not execute. Write main() first-ish, not last.

  2. FOLLOW THE LOOP: clarify -> entities & interfaces -> happy path ->
     runnable -> extend. Same order every time, for every problem.

  3. BUDGET THE CLOCK: 10 clarify / 15 design / 45 implement / 10 demo /
     10 extension. Never let the demo block hit zero.

  4. PUT SEAMS WHERE IT WILL EXTEND: Strategy for pluggable rules (coupons,
     pricing, payment), State for lifecycles (order status), Observer for
     fan-out (notifications). One ABC per real extension axis.

  5. DON'T OVER-ENGINEER: a pattern with no extension behind it is a
     liability. "Just enough design" is itself scored.

  6. NAME YOUR EDGE CASES: out-of-stock, insufficient balance, expired /
     ineligible coupon, duplicate (idempotent) request, invalid state
     transition. Handle a few in code; say the rest out loud.

  7. MONEY IN INTEGERS (paise/cents). Enums over magic strings. Small
     cohesive classes over God classes. Meaningful asserts in the driver.

Next: D60 Digital Wallet & UPI, D61 E-commerce Order & Inventory, D62 Coupon
Engine, ... culminating in the quick-commerce checkout capstone that composes
all of these seams into one 90-minute build.
=============================================================================
"""

if __name__ == "__main__":
    main()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru: What's a design pattern? — the vocabulary of reusable
#   design solutions interviewers expect —
#   https://refactoring.guru/design-patterns/what-is-pattern
# - Refactoring.Guru: Design pattern catalog — the full pattern menu to pick
#   the RIGHT seam under time pressure —
#   https://refactoring.guru/design-patterns/catalog
# =============================================================================
