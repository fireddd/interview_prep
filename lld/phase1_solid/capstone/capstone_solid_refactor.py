"""
Phase 1 Capstone: Refactoring a God Object with SOLID
=====================================================
Takes one deliberately overgrown class -- a checkout pipeline that prices,
discounts, taxes, charges, persists, notifies, AND formats a receipt -- and
refactors it into a clean design that applies all five SOLID principles. The
BEFORE is kept tiny (just enough to smell); the AFTER is the real system, and
main() runs the AFTER end to end.

The payoff is measurable, and main() asserts it:
  - LSP: every PaymentMethod is substitutable -- the same loop charges each one.
  - OCP: a brand-new PaymentMethod and a new DiscountPolicy are added AFTER the
    core is written, injected in, and work without editing a single core class.

Covers (Days 7-11):
  - SRP  (Day 7)  -- one class, one reason to change: pricing / tax / discount /
                     persistence / notification / formatting are separate.
  - OCP  (Day 8)  -- discounts & payments are strategies; add new ones without
                     touching CheckoutService.
  - LSP  (Day 9)  -- PaymentMethod subclasses honor the same contract; no
                     subtype throws "not supported" or demands a type check.
  - ISP  (Day 10) -- small typing.Protocol roles (Chargeable, Notifier) instead
                     of one fat interface.
  - DIP  (Day 11) -- CheckoutService depends on abstractions and receives them
                     through its constructor (dependency injection).

Usage:
    python3 capstone_solid_refactor.py

Dependencies: Python stdlib only (abc, dataclasses, typing, decimal).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Protocol, runtime_checkable


# ===========================================================================
# BEFORE  -- a god object (kept small on purpose; DO NOT ship this)
# ===========================================================================
#
# class CheckoutGod:
#     def checkout(self, items, customer, payment_type, discount_code):
#         subtotal = sum(i["price"] * i["qty"] for i in items)      # pricing
#         if discount_code == "PCT10":  subtotal *= Decimal("0.90") # discount
#         elif discount_code == "FLAT5": subtotal -= 5              #   (OCP:
#         # ...every new code edits this if/elif ladder...          #    closed?)
#         total = subtotal * Decimal("1.08")                        # tax hardcoded
#         if payment_type == "card":    ok = self._charge_card(total)   # payment
#         elif payment_type == "cash":  ok = True                       #  (OCP again)
#         elif payment_type == "wallet": ok = self._charge_wallet(total)
#         self._db.save(...)                                        # persistence
#         self._smtp.send(customer["email"], ...)                   # notification
#         return f"RECEIPT total={total}"                           # formatting
#
# Six responsibilities, two if/elif ladders that must be edited for every new
# discount or payment type, hardcoded collaborators (can't test without a real
# DB/SMTP). Every principle below is a lever that fixes one of these smells.


# ===========================================================================
# AFTER -- the refactored design
# ===========================================================================

def _money(value) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LineItem:
    name: str
    unit_price: Decimal
    qty: int

    def subtotal(self) -> Decimal:
        return _money(self.unit_price * self.qty)


@dataclass(frozen=True)
class Customer:
    name: str
    email: str


@dataclass
class Receipt:
    customer: Customer
    items: list[LineItem]
    discount: Decimal
    tax: Decimal
    total: Decimal
    payment: str


# --- SRP: pricing is its own responsibility ---------------------------------
class Pricer:
    """One job: turn line items into a subtotal."""

    def subtotal(self, items: list[LineItem]) -> Decimal:
        return _money(sum((i.subtotal() for i in items), Decimal("0")))


# --- SRP + OCP: discounts as interchangeable strategies ---------------------
class DiscountPolicy(ABC):
    """OCP seam: a new discount is a NEW subclass, not an edit to a ladder."""

    @abstractmethod
    def discount_for(self, subtotal: Decimal) -> Decimal:
        """Return the amount to subtract (>= 0)."""
        raise NotImplementedError


class NoDiscount(DiscountPolicy):
    def discount_for(self, subtotal: Decimal) -> Decimal:
        return Decimal("0.00")


class PercentageDiscount(DiscountPolicy):
    def __init__(self, percent: Decimal):
        self._percent = Decimal(percent)

    def discount_for(self, subtotal: Decimal) -> Decimal:
        return _money(subtotal * self._percent / Decimal("100"))


class FlatDiscount(DiscountPolicy):
    def __init__(self, amount: Decimal):
        self._amount = _money(amount)

    def discount_for(self, subtotal: Decimal) -> Decimal:
        return min(self._amount, subtotal)


# --- SRP: tax is its own responsibility -------------------------------------
class TaxPolicy(ABC):
    @abstractmethod
    def tax_for(self, taxable: Decimal) -> Decimal:
        raise NotImplementedError


class FlatRateTax(TaxPolicy):
    def __init__(self, rate: Decimal):
        self._rate = Decimal(rate)

    def tax_for(self, taxable: Decimal) -> Decimal:
        return _money(taxable * self._rate)


# --- ISP: small role interfaces (typing.Protocol) ---------------------------
# A collaborator is defined by the ONE role it plays, not a fat interface.
@runtime_checkable
class Chargeable(Protocol):
    def charge(self, amount: Decimal) -> bool: ...


@runtime_checkable
class Notifier(Protocol):
    def notify(self, customer: Customer, receipt: Receipt) -> None: ...


@runtime_checkable
class OrderStore(Protocol):
    def save(self, receipt: Receipt) -> None: ...


# --- LSP + OCP: a payment-method hierarchy where all subtypes substitute -----
class PaymentMethod(ABC):
    """LSP contract: charge(amount) attempts payment and returns True/False.
    Every subtype MUST honor it -- no subtype throws "unsupported" or forces
    the caller to check its concrete type. That is what makes them swappable.
    """

    name: str = "payment"

    @abstractmethod
    def charge(self, amount: Decimal) -> bool:
        raise NotImplementedError


class CashPayment(PaymentMethod):
    name = "cash"

    def charge(self, amount: Decimal) -> bool:
        return amount >= 0


class CardPayment(PaymentMethod):
    name = "card"

    def __init__(self, balance: Decimal):
        self._balance = _money(balance)

    def charge(self, amount: Decimal) -> bool:
        if amount <= self._balance:
            self._balance -= amount
            return True
        return False


class WalletPayment(PaymentMethod):
    name = "wallet"

    def __init__(self, balance: Decimal):
        self._balance = _money(balance)

    def charge(self, amount: Decimal) -> bool:
        if amount <= self._balance:
            self._balance -= amount
            return True
        return False


# --- SRP: persistence and notification, each isolated -----------------------
class InMemoryOrderStore:
    """Satisfies the OrderStore protocol without inheriting from it (ISP:
    duck-typed structural conformance)."""

    def __init__(self):
        self.saved: list[Receipt] = []

    def save(self, receipt: Receipt) -> None:
        self.saved.append(receipt)


class ConsoleNotifier:
    """Satisfies the Notifier protocol."""

    def __init__(self):
        self.sent: list[str] = []

    def notify(self, customer: Customer, receipt: Receipt) -> None:
        msg = f"to {customer.email}: order confirmed, total {receipt.total}"
        self.sent.append(msg)


# --- SRP: formatting the receipt --------------------------------------------
class ReceiptFormatter:
    def format(self, receipt: Receipt) -> str:
        lines = [f"Receipt for {receipt.customer.name}"]
        for item in receipt.items:
            lines.append(f"  {item.qty} x {item.name} @ {item.unit_price} = {item.subtotal()}")
        lines.append(f"  discount: -{receipt.discount}")
        lines.append(f"  tax:      +{receipt.tax}")
        lines.append(f"  TOTAL:     {receipt.total}  ({receipt.payment})")
        return "\n".join(lines)


# --- DIP: the coordinator depends on ABSTRACTIONS, injected in --------------
class CheckoutService:
    """High-level policy. Depends only on abstractions (Pricer, TaxPolicy,
    OrderStore, Notifier) -- all provided through the constructor. It never
    constructs a concrete DB, SMTP client, or payment type itself, so it is
    trivially testable and open to new collaborators.
    """

    def __init__(
        self,
        pricer: Pricer,
        tax: TaxPolicy,
        store: OrderStore,
        notifier: Notifier,
    ):
        self._pricer = pricer
        self._tax = tax
        self._store = store
        self._notifier = notifier

    def checkout(
        self,
        customer: Customer,
        items: list[LineItem],
        payment: PaymentMethod,
        discount: DiscountPolicy | None = None,
    ) -> Receipt:
        discount = discount or NoDiscount()
        subtotal = self._pricer.subtotal(items)
        disc = discount.discount_for(subtotal)
        taxable = subtotal - disc
        tax = self._tax.tax_for(taxable)
        total = _money(taxable + tax)

        if not payment.charge(total):
            raise ValueError(f"{payment.name} payment declined for {total}")

        receipt = Receipt(customer, items, disc, tax, total, payment.name)
        self._store.save(receipt)          # DIP: abstraction, not a concrete DB
        self._notifier.notify(customer, receipt)
        return receipt


# ===========================================================================
# main -- runs the AFTER design and proves LSP + OCP with assertions
# ===========================================================================

def main() -> None:
    print("=" * 62)
    print("  PHASE 1 CAPSTONE: SOLID REFACTOR OF A CHECKOUT PIPELINE")
    print("=" * 62)

    # DIP in action: assemble the graph from the outside and inject it.
    store = InMemoryOrderStore()
    notifier = ConsoleNotifier()
    service = CheckoutService(
        pricer=Pricer(),
        tax=FlatRateTax(Decimal("0.08")),
        store=store,
        notifier=notifier,
    )
    formatter = ReceiptFormatter()

    customer = Customer("Alice", "alice@example.com")
    cart = [
        LineItem("Keyboard", _money("49.99"), 1),
        LineItem("Cable", _money("9.99"), 3),
    ]

    print("\n[1] A normal checkout (card + 10% discount)")
    print("-" * 62)
    receipt = service.checkout(
        customer, cart, CardPayment(balance=Decimal("500")),
        discount=PercentageDiscount(Decimal("10")),
    )
    print(formatter.format(receipt))
    print(f"\n  persisted orders: {len(store.saved)}")
    print(f"  notification:     {notifier.sent[-1]}")

    # ---- LSP: every payment method is substitutable ----
    print("\n[2] LSP -- one loop drives every PaymentMethod, no type checks")
    print("-" * 62)
    methods: list[PaymentMethod] = [
        CashPayment(),
        CardPayment(balance=Decimal("100")),
        WalletPayment(balance=Decimal("100")),
    ]
    for method in methods:
        # Same call site for every subtype. If any subtype threw "unsupported"
        # or needed an isinstance() branch, this would be an LSP violation.
        r = service.checkout(customer, [LineItem("Widget", _money("10"), 1)], method)
        assert isinstance(r, Receipt) and r.payment == method.name
        print(f"  {method.name:<6} charged -> total {r.total}")
    print("  LSP holds: identical usage across all PaymentMethod subtypes.")

    # ---- OCP: add a NEW payment method and a NEW discount, no core edits ----
    print("\n[3] OCP -- extend with new types defined AFTER the core")
    print("-" * 62)

    class GiftCardPayment(PaymentMethod):   # brand-new subtype, zero core edits
        name = "giftcard"

        def __init__(self, balance: Decimal):
            self._balance = _money(balance)

        def charge(self, amount: Decimal) -> bool:
            if amount <= self._balance:
                self._balance -= amount
                return True
            return False

    class BogoDiscount(DiscountPolicy):     # brand-new discount policy
        """'Half off' -- a policy the original if/elif ladder never imagined."""

        def discount_for(self, subtotal: Decimal) -> Decimal:
            return _money(subtotal / 2)

    r = service.checkout(
        customer, cart, GiftCardPayment(balance=Decimal("500")),
        discount=BogoDiscount(),
    )
    print(f"  new GiftCardPayment + BogoDiscount -> total {r.total} ({r.payment})")
    assert r.payment == "giftcard"
    # Prove the new payment type structurally satisfies the Chargeable role too.
    assert isinstance(GiftCardPayment(Decimal("1")), Chargeable)
    print("  OCP holds: added a payment type AND a discount without touching")
    print("  CheckoutService, Pricer, TaxPolicy, or any existing class.")

    # ---- ISP: collaborators conform structurally to small roles ----
    print("\n[4] ISP -- collaborators satisfy narrow Protocol roles")
    print("-" * 62)
    assert isinstance(store, OrderStore)
    assert isinstance(notifier, Notifier)
    print(f"  InMemoryOrderStore is an OrderStore? {isinstance(store, OrderStore)}")
    print(f"  ConsoleNotifier is a Notifier?      {isinstance(notifier, Notifier)}")
    print("  Each depends only on the one method it actually needs.")

    print("\n" + "=" * 62)
    print("  KEY TAKEAWAYS")
    print("=" * 62)
    print("  SRP: six responsibilities became six small, single-purpose classes.")
    print("  OCP: discounts & payments are strategies -- extend, don't modify.")
    print("  LSP: all PaymentMethod subtypes share one honest contract.")
    print("  ISP: narrow Protocols (Chargeable/Notifier/OrderStore) beat one fat one.")
    print("  DIP: CheckoutService depends on abstractions injected from outside.")
    print("\n  All assertions passed.")


if __name__ == "__main__":
    main()
